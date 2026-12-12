from datetime import datetime

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import SessionDep
from app.coding import merge_spans, subtract_span
from app.models import Case, CaseReference, Code, CodedReference, Document

router = APIRouter(tags=["coding"])

SNIPPET_CHARS = 300


class _Span(BaseModel):
    start: int = Field(ge=0)
    end: int = Field(gt=0)

    @model_validator(mode="after")
    def _ordered(self):
        if self.end <= self.start:
            raise ValueError("end must be greater than start")
        return self


DEFAULT_CODER = "human"


class Range(_Span):
    code_id: int
    coder: str = Field(default=DEFAULT_CODER, min_length=1, max_length=32)

    @model_validator(mode="after")
    def _clean_coder(self):
        self.coder = self.coder.strip() or DEFAULT_CODER
        return self


class CaseRange(_Span):
    case_id: int


class ReferenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code_id: int
    document_id: int
    start: int
    end: int
    created_by: str


class CaseReferenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    case_id: int
    document_id: int
    start: int
    end: int


class CaseReferenceDetail(CaseReferenceOut):
    document_name: str
    text: str
    created_at: datetime


def _document(session: Session, document_id: int) -> Document:
    document = session.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return document


def _check_target(session: Session, document: Document, model, target_id: int, end: int) -> None:
    target = session.get(model, target_id)
    if target is None or target.project_id != document.project_id:
        label = "Code" if model is Code else "Case"
        raise HTTPException(status_code=422, detail=f"{label} not found in this project")
    if end > len(document.content):
        raise HTTPException(status_code=422, detail="Range is outside the document text")


def _refs(
    session: Session,
    model,
    document_id: int,
    key: str | None = None,
    key_id=None,
    coder: str | None = None,
):
    query = select(model).where(model.document_id == document_id)
    if key is not None:
        query = query.where(getattr(model, key) == key_id)
    if coder is not None:
        query = query.where(model.created_by == coder)
    return list(session.scalars(query.order_by(model.start)))


def _code(
    session: Session,
    model,
    key: str,
    document_id: int,
    key_id: int,
    start: int,
    end: int,
    coder: str | None = None,
):
    """Add a span at a code or case, merging with the same coder's overlapping spans."""
    existing = _refs(session, model, document_id, key, key_id, coder)
    spans = merge_spans([(r.start, r.end) for r in existing] + [(start, end)])
    if spans != [(r.start, r.end) for r in existing]:
        extra = {"created_by": coder} if coder is not None else {}
        for ref in existing:
            session.delete(ref)
        for s, e in spans:
            session.add(model(**{key: key_id}, document_id=document_id, start=s, end=e, **extra))
        session.commit()


def _uncode(
    session: Session,
    model,
    key: str,
    document_id: int,
    key_id: int,
    start: int,
    end: int,
    coder: str | None = None,
):
    """Remove a span from a code or case (one coder's coding), trimming or splitting."""
    for ref in _refs(session, model, document_id, key, key_id, coder):
        pieces = subtract_span((ref.start, ref.end), (start, end))
        if pieces == [(ref.start, ref.end)]:
            continue
        extra = {"created_by": ref.created_by} if model is CodedReference else {}
        session.delete(ref)
        for s, e in pieces:
            session.add(model(**{key: key_id}, document_id=document_id, start=s, end=e, **extra))
    session.commit()


# ---------- coding at codes ----------


@router.get("/documents/{document_id}/references", response_model=list[ReferenceOut])
def list_document_references(document_id: int, session: SessionDep) -> list[CodedReference]:
    _document(session, document_id)
    return _refs(session, CodedReference, document_id)


@router.post(
    "/documents/{document_id}/code",
    response_model=list[ReferenceOut],
    status_code=status.HTTP_201_CREATED,
)
def code_range(document_id: int, body: Range, session: SessionDep) -> list[CodedReference]:
    """Code a range at a code as a coder. That coder's overlapping coding there is merged."""
    document = _document(session, document_id)
    _check_target(session, document, Code, body.code_id, body.end)
    _code(
        session,
        CodedReference,
        "code_id",
        document_id,
        body.code_id,
        body.start,
        body.end,
        body.coder,
    )
    return _refs(session, CodedReference, document_id)


@router.post("/documents/{document_id}/uncode", response_model=list[ReferenceOut])
def uncode_range(document_id: int, body: Range, session: SessionDep) -> list[CodedReference]:
    """Remove one coder's coding at a code from a range, trimming or splitting references."""
    document = _document(session, document_id)
    _check_target(session, document, Code, body.code_id, body.end)
    _uncode(
        session,
        CodedReference,
        "code_id",
        document_id,
        body.code_id,
        body.start,
        body.end,
        body.coder,
    )
    return _refs(session, CodedReference, document_id)


@router.delete("/references/{reference_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_reference(reference_id: int, session: SessionDep) -> None:
    ref = session.get(CodedReference, reference_id)
    if ref is None:
        raise HTTPException(status_code=404, detail="Reference not found")
    session.delete(ref)
    session.commit()


# ---------- coding at cases ----------


@router.get("/documents/{document_id}/case-references", response_model=list[CaseReferenceOut])
def list_document_case_references(document_id: int, session: SessionDep) -> list[CaseReference]:
    _document(session, document_id)
    return _refs(session, CaseReference, document_id)


@router.post(
    "/documents/{document_id}/case-code",
    response_model=list[CaseReferenceOut],
    status_code=status.HTTP_201_CREATED,
)
def case_code_range(document_id: int, body: CaseRange, session: SessionDep):
    """Code part of a file at a case, e.g. one participant's turns in a focus group."""
    document = _document(session, document_id)
    _check_target(session, document, Case, body.case_id, body.end)
    _code(session, CaseReference, "case_id", document_id, body.case_id, body.start, body.end)
    return _refs(session, CaseReference, document_id)


@router.post("/documents/{document_id}/case-uncode", response_model=list[CaseReferenceOut])
def case_uncode_range(document_id: int, body: CaseRange, session: SessionDep):
    document = _document(session, document_id)
    _check_target(session, document, Case, body.case_id, body.end)
    _uncode(session, CaseReference, "case_id", document_id, body.case_id, body.start, body.end)
    return _refs(session, CaseReference, document_id)


@router.get("/cases/{case_id}/references", response_model=list[CaseReferenceDetail])
def list_case_references(case_id: int, session: SessionDep) -> list[CaseReferenceDetail]:
    """Passages coded at a case (not including whole files linked to it)."""
    if session.get(Case, case_id) is None:
        raise HTTPException(status_code=404, detail="Case not found")
    rows = session.execute(
        select(CaseReference, Document)
        .join(Document, CaseReference.document_id == Document.id)
        .where(CaseReference.case_id == case_id)
        .order_by(Document.name, CaseReference.start)
    )
    out = []
    for ref, doc in rows:
        text = doc.content[ref.start : ref.end]
        if len(text) > SNIPPET_CHARS:
            text = text[:SNIPPET_CHARS] + "…"
        out.append(
            CaseReferenceDetail(
                id=ref.id,
                case_id=ref.case_id,
                document_id=doc.id,
                start=ref.start,
                end=ref.end,
                document_name=doc.name,
                text=text,
                created_at=ref.created_at,
            )
        )
    return out
