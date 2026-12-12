import re
from datetime import datetime

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import SessionDep
from app.coding import merge_spans
from app.models import Code, CodedReference, Document, Project

router = APIRouter(tags=["codes"])

_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
SNIPPET_CHARS = 300
# New codes cycle through these so neighbouring codes are easy to tell apart.
PALETTE = [
    "#4f7cac",
    "#c0504d",
    "#9bbb59",
    "#8064a2",
    "#f79646",
    "#4bacc6",
    "#d4a017",
    "#7f6084",
    "#2e8b57",
    "#b65f8a",
]


def _check_color(value: str | None) -> str | None:
    if value is not None and not _COLOR.match(value):
        raise ValueError("Colour must be a hex value like #4f7cac")
    return value


class CodeCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    parent_id: int | None = None
    description: str = ""
    color: str | None = None

    _color = field_validator("color")(_check_color)


class CodeUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    color: str | None = None
    # Use move_to_root to move a code to the top level; parent_id=None means "unchanged".
    parent_id: int | None = None
    move_to_root: bool = False

    _color = field_validator("color")(_check_color)


class CodeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    parent_id: int | None
    name: str
    description: str
    color: str
    reference_count: int = 0
    document_count: int = 0


class CodeReferenceOut(BaseModel):
    id: int
    document_id: int
    document_name: str
    start: int
    end: int
    text: str
    created_by: str
    created_at: datetime


def _project_or_404(session: Session, project_id: int) -> Project:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _code_or_404(session: Session, code_id: int) -> Code:
    code = session.get(Code, code_id)
    if code is None:
        raise HTTPException(status_code=404, detail="Code not found")
    return code


def _check_parent(session: Session, code: Code | None, project_id: int, parent_id: int) -> None:
    parent = session.get(Code, parent_id)
    if parent is None or parent.project_id != project_id:
        raise HTTPException(status_code=422, detail="Parent code not found in this project")
    node: Code | None = parent
    while node is not None and code is not None:
        if node.id == code.id:
            raise HTTPException(status_code=422, detail="A code cannot be moved inside itself")
        node = node.parent


def _check_unique_name(
    session: Session, project_id: int, parent_id: int | None, name: str, exclude: int | None
) -> None:
    query = select(Code.id).where(
        Code.project_id == project_id,
        Code.parent_id.is_(parent_id) if parent_id is None else Code.parent_id == parent_id,
        func.lower(Code.name) == name.lower(),
    )
    existing = session.scalar(query)
    if existing is not None and existing != exclude:
        raise HTTPException(status_code=409, detail=f'A code named "{name}" already exists here')


def _with_counts(session: Session, codes: list[Code]) -> list[CodeOut]:
    ids = [c.id for c in codes]
    counts = {
        code_id: (refs, docs)
        for code_id, refs, docs in session.execute(
            select(
                CodedReference.code_id,
                func.count(CodedReference.id),
                func.count(func.distinct(CodedReference.document_id)),
            )
            .where(CodedReference.code_id.in_(ids))
            .group_by(CodedReference.code_id)
        )
    }
    out = []
    for code in codes:
        refs, docs = counts.get(code.id, (0, 0))
        out.append(
            CodeOut.model_validate(code).model_copy(
                update={"reference_count": refs, "document_count": docs}
            )
        )
    return out


def _next_color(session: Session, project_id: int) -> str:
    count = session.scalar(select(func.count(Code.id)).where(Code.project_id == project_id))
    return PALETTE[(count or 0) % len(PALETTE)]


@router.get("/projects/{project_id}/codes", response_model=list[CodeOut])
def list_codes(project_id: int, session: SessionDep) -> list[CodeOut]:
    """All codes in the project as a flat list; build the tree from ``parent_id``."""
    _project_or_404(session, project_id)
    codes = list(
        session.scalars(select(Code).where(Code.project_id == project_id).order_by(Code.name))
    )
    return _with_counts(session, codes)


@router.post(
    "/projects/{project_id}/codes", response_model=CodeOut, status_code=status.HTTP_201_CREATED
)
def create_code(project_id: int, body: CodeCreate, session: SessionDep) -> CodeOut:
    _project_or_404(session, project_id)
    if body.parent_id is not None:
        _check_parent(session, None, project_id, body.parent_id)
    name = body.name.strip()
    _check_unique_name(session, project_id, body.parent_id, name, exclude=None)
    code = Code(
        project_id=project_id,
        parent_id=body.parent_id,
        name=name,
        description=body.description,
        color=(body.color or _next_color(session, project_id)).lower(),
    )
    session.add(code)
    session.commit()
    return _with_counts(session, [code])[0]


@router.patch("/codes/{code_id}", response_model=CodeOut)
def update_code(code_id: int, body: CodeUpdate, session: SessionDep) -> CodeOut:
    code = _code_or_404(session, code_id)
    parent_id = code.parent_id
    if body.move_to_root:
        parent_id = None
    elif body.parent_id is not None:
        _check_parent(session, code, code.project_id, body.parent_id)
        parent_id = body.parent_id
    name = body.name.strip() if body.name is not None else code.name
    if name != code.name or parent_id != code.parent_id:
        _check_unique_name(session, code.project_id, parent_id, name, exclude=code.id)
    code.name = name
    code.parent_id = parent_id
    if body.description is not None:
        code.description = body.description
    if body.color is not None:
        code.color = body.color.lower()
    session.commit()
    return _with_counts(session, [code])[0]


@router.delete("/codes/{code_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_code(code_id: int, session: SessionDep) -> None:
    """Delete a code, its child codes and all their coding."""
    session.delete(_code_or_404(session, code_id))
    session.commit()


@router.post("/codes/{code_id}/merge-into/{target_id}", response_model=CodeOut)
def merge_code(code_id: int, target_id: int, session: SessionDep) -> CodeOut:
    """Move all coding and child codes from one code into another, then delete it."""
    source = _code_or_404(session, code_id)
    target = _code_or_404(session, target_id)
    if source.id == target.id or source.project_id != target.project_id:
        raise HTTPException(status_code=422, detail="Choose a different code in the same project")
    node: Code | None = target
    while node is not None:
        if node.id == source.id:
            raise HTTPException(status_code=422, detail="Cannot merge a code into its own child")
        node = node.parent

    # Merged per file and coder, so coding comparison between coders still works.
    by_doc: dict[tuple[int, str], list[tuple[int, int]]] = {}
    for ref in list(source.references) + list(target.references):
        by_doc.setdefault((ref.document_id, ref.created_by), []).append((ref.start, ref.end))
    for ref in list(target.references):
        session.delete(ref)
    for child in list(source.children):
        child.parent_id = target.id
    session.flush()
    session.expire(source, ["children"])
    for (document_id, coder), spans in by_doc.items():
        for start, end in merge_spans(spans):
            session.add(
                CodedReference(
                    code_id=target.id,
                    document_id=document_id,
                    start=start,
                    end=end,
                    created_by=coder,
                )
            )
    session.delete(source)
    session.commit()
    session.refresh(target)
    return _with_counts(session, [target])[0]


@router.get("/codes/{code_id}/references", response_model=list[CodeReferenceOut])
def list_code_references(code_id: int, session: SessionDep) -> list[CodeReferenceOut]:
    """Everything coded at a code, with the coded text, grouped by document."""
    _code_or_404(session, code_id)
    rows = session.execute(
        select(CodedReference, Document)
        .join(Document, CodedReference.document_id == Document.id)
        .where(CodedReference.code_id == code_id)
        .order_by(Document.name, CodedReference.start)
    )
    out = []
    for ref, doc in rows:
        text = doc.content[ref.start : ref.end]
        if len(text) > SNIPPET_CHARS:
            text = text[:SNIPPET_CHARS] + "…"
        out.append(
            CodeReferenceOut(
                id=ref.id,
                document_id=doc.id,
                document_name=doc.name,
                start=ref.start,
                end=ref.end,
                text=text,
                created_by=ref.created_by,
                created_at=ref.created_at,
            )
        )
    return out
