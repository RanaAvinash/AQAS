from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from app.api.deps import SessionDep
from app.coding import merge_spans, subtract_span
from app.models import Code, CodedReference, Document

router = APIRouter(tags=["coding"])


class Range(BaseModel):
    code_id: int
    start: int = Field(ge=0)
    end: int = Field(gt=0)

    @model_validator(mode="after")
    def _ordered(self) -> "Range":
        if self.end <= self.start:
            raise ValueError("end must be greater than start")
        return self


class ReferenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code_id: int
    document_id: int
    start: int
    end: int
    created_by: str


def _load(session, document_id: int, body: Range) -> tuple[Document, Code]:
    document = session.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    code = session.get(Code, body.code_id)
    if code is None or code.project_id != document.project_id:
        raise HTTPException(status_code=422, detail="Code not found in this project")
    if body.end > len(document.content):
        raise HTTPException(status_code=422, detail="Range is outside the document text")
    return document, code


def _refs(session, document_id: int, code_id: int | None = None) -> list[CodedReference]:
    query = select(CodedReference).where(CodedReference.document_id == document_id)
    if code_id is not None:
        query = query.where(CodedReference.code_id == code_id)
    return list(session.scalars(query.order_by(CodedReference.start)))


@router.get("/documents/{document_id}/references", response_model=list[ReferenceOut])
def list_document_references(document_id: int, session: SessionDep) -> list[CodedReference]:
    if session.get(Document, document_id) is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return _refs(session, document_id)


@router.post(
    "/documents/{document_id}/code",
    response_model=list[ReferenceOut],
    status_code=status.HTTP_201_CREATED,
)
def code_range(document_id: int, body: Range, session: SessionDep) -> list[CodedReference]:
    """Code a range at a code. Overlapping or touching coding at that code is merged."""
    _load(session, document_id, body)
    existing = _refs(session, document_id, body.code_id)
    spans = merge_spans([(r.start, r.end) for r in existing] + [(body.start, body.end)])
    if spans != [(r.start, r.end) for r in existing]:
        for ref in existing:
            session.delete(ref)
        for start, end in spans:
            session.add(
                CodedReference(code_id=body.code_id, document_id=document_id, start=start, end=end)
            )
        session.commit()
    return _refs(session, document_id)


@router.post("/documents/{document_id}/uncode", response_model=list[ReferenceOut])
def uncode_range(document_id: int, body: Range, session: SessionDep) -> list[CodedReference]:
    """Remove coding at a code from a range, trimming or splitting references."""
    _load(session, document_id, body)
    for ref in _refs(session, document_id, body.code_id):
        pieces = subtract_span((ref.start, ref.end), (body.start, body.end))
        if pieces == [(ref.start, ref.end)]:
            continue
        session.delete(ref)
        for start, end in pieces:
            session.add(
                CodedReference(
                    code_id=ref.code_id,
                    document_id=document_id,
                    start=start,
                    end=end,
                    created_by=ref.created_by,
                )
            )
    session.commit()
    return _refs(session, document_id)


@router.delete("/references/{reference_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_reference(reference_id: int, session: SessionDep) -> None:
    ref = session.get(CodedReference, reference_id)
    if ref is None:
        raise HTTPException(status_code=404, detail="Reference not found")
    session.delete(ref)
    session.commit()
