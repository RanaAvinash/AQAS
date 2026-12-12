from datetime import datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import SessionDep
from app.models import Annotation, Case, Code, Document, Memo, Project

router = APIRouter(tags=["memos"])

LinkType = Literal["document", "code", "case"]
_LINK_MODELS = {"document": Document, "code": Code, "case": Case}
SNIPPET_CHARS = 200


class Link(BaseModel):
    type: LinkType
    id: int


class MemoIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    body: str = ""
    link: Link | None = None


class MemoUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    body: str | None = None


class MemoOut(BaseModel):
    id: int
    title: str
    body: str
    link: Link | None
    link_name: str | None
    created_at: datetime
    updated_at: datetime


class AnnotationIn(BaseModel):
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    body: str = Field(min_length=1)

    @model_validator(mode="after")
    def _ordered(self) -> "AnnotationIn":
        if self.end <= self.start:
            raise ValueError("end must be greater than start")
        return self


class AnnotationUpdate(BaseModel):
    body: str = Field(min_length=1)


class AnnotationOut(BaseModel):
    id: int
    document_id: int
    document_name: str
    start: int
    end: int
    body: str
    text: str
    created_at: datetime


def _memo_out(memo: Memo) -> MemoOut:
    link = name = None
    for type_ in ("document", "code", "case"):
        item = getattr(memo, type_)
        if item is not None:
            link, name = Link(type=type_, id=item.id), item.name
    return MemoOut(
        id=memo.id,
        title=memo.title,
        body=memo.body,
        link=link,
        link_name=name,
        created_at=memo.created_at,
        updated_at=memo.updated_at,
    )


def _annotation_out(a: Annotation) -> AnnotationOut:
    text = a.document.content[a.start : a.end]
    if len(text) > SNIPPET_CHARS:
        text = text[:SNIPPET_CHARS] + "…"
    return AnnotationOut(
        id=a.id,
        document_id=a.document_id,
        document_name=a.document.name,
        start=a.start,
        end=a.end,
        body=a.body,
        text=text,
        created_at=a.created_at,
    )


def _project_or_404(session: Session, project_id: int) -> None:
    if session.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found")


def _get_or_404(session: Session, model, id_: int, label: str):
    obj = session.get(model, id_)
    if obj is None:
        raise HTTPException(status_code=404, detail=f"{label} not found")
    return obj


# ---------- memos ----------


@router.get("/projects/{project_id}/memos", response_model=list[MemoOut])
def list_memos(project_id: int, session: SessionDep) -> list[MemoOut]:
    _project_or_404(session, project_id)
    query = select(Memo).where(Memo.project_id == project_id).order_by(Memo.updated_at.desc())
    return [_memo_out(m) for m in session.scalars(query)]


@router.post(
    "/projects/{project_id}/memos", response_model=MemoOut, status_code=status.HTTP_201_CREATED
)
def create_memo(project_id: int, body: MemoIn, session: SessionDep) -> MemoOut:
    _project_or_404(session, project_id)
    memo = Memo(project_id=project_id, title=body.title.strip(), body=body.body)
    if body.link is not None:
        item = session.get(_LINK_MODELS[body.link.type], body.link.id)
        if item is None or item.project_id != project_id:
            raise HTTPException(status_code=422, detail=f"{body.link.type} not found in project")
        if item.memo is not None:
            raise HTTPException(
                status_code=409,
                detail=f'"{item.name}" already has a linked memo',
                headers={"X-Memo-Id": str(item.memo.id)},
            )
        setattr(memo, body.link.type, item)
    session.add(memo)
    session.commit()
    return _memo_out(memo)


@router.get("/memos/{memo_id}", response_model=MemoOut)
def get_memo(memo_id: int, session: SessionDep) -> MemoOut:
    return _memo_out(_get_or_404(session, Memo, memo_id, "Memo"))


@router.get("/projects/{project_id}/linked-memo", response_model=MemoOut | None)
def find_linked_memo(project_id: int, type: LinkType, id: int, session: SessionDep):
    """The memo linked to a file, code or case, or null if it has none."""
    item = session.get(_LINK_MODELS[type], id)
    if item is None or item.project_id != project_id:
        raise HTTPException(status_code=404, detail=f"{type} not found in project")
    return _memo_out(item.memo) if item.memo is not None else None


@router.patch("/memos/{memo_id}", response_model=MemoOut)
def update_memo(memo_id: int, body: MemoUpdate, session: SessionDep) -> MemoOut:
    memo = _get_or_404(session, Memo, memo_id, "Memo")
    if body.title is not None:
        memo.title = body.title.strip()
    if body.body is not None:
        memo.body = body.body
    session.commit()
    return _memo_out(memo)


@router.delete("/memos/{memo_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_memo(memo_id: int, session: SessionDep) -> None:
    session.delete(_get_or_404(session, Memo, memo_id, "Memo"))
    session.commit()


# ---------- annotations ----------


@router.get("/documents/{document_id}/annotations", response_model=list[AnnotationOut])
def list_document_annotations(document_id: int, session: SessionDep) -> list[AnnotationOut]:
    doc = _get_or_404(session, Document, document_id, "Document")
    return [_annotation_out(a) for a in sorted(doc.annotations, key=lambda a: a.start)]


@router.get("/projects/{project_id}/annotations", response_model=list[AnnotationOut])
def list_project_annotations(project_id: int, session: SessionDep) -> list[AnnotationOut]:
    _project_or_404(session, project_id)
    query = (
        select(Annotation)
        .join(Document)
        .where(Document.project_id == project_id)
        .order_by(Document.name, Annotation.start)
    )
    return [_annotation_out(a) for a in session.scalars(query)]


@router.post(
    "/documents/{document_id}/annotations",
    response_model=AnnotationOut,
    status_code=status.HTTP_201_CREATED,
)
def create_annotation(document_id: int, body: AnnotationIn, session: SessionDep) -> AnnotationOut:
    doc = _get_or_404(session, Document, document_id, "Document")
    if body.end > len(doc.content):
        raise HTTPException(status_code=422, detail="Range is outside the document text")
    annotation = Annotation(document=doc, start=body.start, end=body.end, body=body.body.strip())
    session.add(annotation)
    session.commit()
    return _annotation_out(annotation)


@router.patch("/annotations/{annotation_id}", response_model=AnnotationOut)
def update_annotation(
    annotation_id: int, body: AnnotationUpdate, session: SessionDep
) -> AnnotationOut:
    annotation = _get_or_404(session, Annotation, annotation_id, "Annotation")
    annotation.body = body.body.strip()
    session.commit()
    return _annotation_out(annotation)


@router.delete("/annotations/{annotation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_annotation(annotation_id: int, session: SessionDep) -> None:
    session.delete(_get_or_404(session, Annotation, annotation_id, "Annotation"))
    session.commit()
