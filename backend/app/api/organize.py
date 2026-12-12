"""Search, sets and see-also links."""

from typing import Literal

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import SessionDep
from app.models import (
    Annotation,
    Case,
    Code,
    Document,
    ItemSet,
    Memo,
    Project,
    SeeAlsoLink,
    SetMember,
)
from app.search import context, find_all

router = APIRouter(tags=["organize"])

ItemType = Literal["document", "code", "case"]
_MODELS = {"document": Document, "code": Code, "case": Case}
MAX_HITS_PER_DOCUMENT = 50


def _project_or_404(session: Session, project_id: int) -> None:
    if session.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found")


def _get_or_404(session: Session, model, id_: int, label: str):
    obj = session.get(model, id_)
    if obj is None:
        raise HTTPException(status_code=404, detail=f"{label} not found")
    return obj


# ---------- search ----------


class TextHit(BaseModel):
    start: int
    end: int
    before: str
    match: str
    after: str


class DocumentResult(BaseModel):
    id: int
    name: str
    hit_count: int
    hits: list[TextHit]


class ItemResult(BaseModel):
    type: Literal["code", "case", "memo", "annotation"]
    id: int
    name: str
    snippet: str
    document_id: int | None = None


class SearchResults(BaseModel):
    query: str
    documents: list[DocumentResult]
    items: list[ItemResult]


def _snippet(text: str, query: str) -> str:
    found = find_all(text, query, 1)
    if not found:
        return text[:120]
    before, match, after = context(text, *found[0])
    return before + match + after


@router.get("/projects/{project_id}/search", response_model=SearchResults)
def search(
    project_id: int, session: SessionDep, q: str = Query(min_length=1, max_length=200)
) -> SearchResults:
    """Find text in files, and names or text in codes, cases, memos and annotations."""
    _project_or_404(session, project_id)
    query = q.strip()
    if not query:
        raise HTTPException(status_code=422, detail="Enter something to search for")
    like = f"%{query.lower()}%"

    documents = []
    # Matched in Python rather than SQL so case folding works for all scripts.
    docs = session.scalars(
        select(Document).where(Document.project_id == project_id).order_by(Document.name)
    )
    for doc in docs:
        spans = find_all(doc.content, query, MAX_HITS_PER_DOCUMENT + 1)
        if not spans:
            continue
        hits = [
            TextHit(
                start=s,
                end=e,
                **dict(zip(("before", "match", "after"), context(doc.content, s, e), strict=True)),
            )
            for s, e in spans[:MAX_HITS_PER_DOCUMENT]
        ]
        count = len(find_all(doc.content, query, 10_000))
        documents.append(DocumentResult(id=doc.id, name=doc.name, hit_count=count, hits=hits))

    items: list[ItemResult] = []
    for code in session.scalars(
        select(Code).where(
            Code.project_id == project_id,
            or_(func.lower(Code.name).like(like), func.lower(Code.description).like(like)),
        )
    ):
        items.append(
            ItemResult(type="code", id=code.id, name=code.name, snippet=code.description[:120])
        )
    for case in session.scalars(
        select(Case).where(
            Case.project_id == project_id,
            or_(func.lower(Case.name).like(like), func.lower(Case.description).like(like)),
        )
    ):
        items.append(
            ItemResult(type="case", id=case.id, name=case.name, snippet=case.description[:120])
        )
    for memo in session.scalars(
        select(Memo).where(
            Memo.project_id == project_id,
            or_(func.lower(Memo.title).like(like), func.lower(Memo.body).like(like)),
        )
    ):
        items.append(
            ItemResult(type="memo", id=memo.id, name=memo.title, snippet=_snippet(memo.body, query))
        )
    for note in session.scalars(
        select(Annotation)
        .join(Document)
        .where(Document.project_id == project_id, func.lower(Annotation.body).like(like))
    ):
        items.append(
            ItemResult(
                type="annotation",
                id=note.id,
                name=f"Annotation in {note.document.name}",
                snippet=_snippet(note.body, query),
                document_id=note.document_id,
            )
        )
    return SearchResults(query=query, documents=documents, items=items)


# ---------- sets ----------


class SetIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""


class SetUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None


class Member(BaseModel):
    type: ItemType
    id: int


class MemberOut(Member):
    name: str


class SetOut(BaseModel):
    id: int
    name: str
    description: str
    members: list[MemberOut]


def _member_item(m: SetMember):
    for type_ in ("document", "code", "case"):
        item = getattr(m, type_)
        if item is not None:
            return type_, item
    raise AssertionError("set member without an item")


def _set_out(s: ItemSet) -> SetOut:
    members = []
    for m in s.members:
        type_, item = _member_item(m)
        members.append(MemberOut(type=type_, id=item.id, name=item.name))
    order = {"document": 0, "case": 1, "code": 2}
    members.sort(key=lambda m: (order[m.type], m.name.lower()))
    return SetOut(id=s.id, name=s.name, description=s.description, members=members)


def _check_set_name(session: Session, project_id: int, name: str, exclude: int | None) -> None:
    found = session.scalar(
        select(ItemSet.id).where(
            ItemSet.project_id == project_id, func.lower(ItemSet.name) == name.lower()
        )
    )
    if found is not None and found != exclude:
        raise HTTPException(status_code=409, detail=f'A set named "{name}" already exists')


@router.get("/projects/{project_id}/sets", response_model=list[SetOut])
def list_sets(project_id: int, session: SessionDep) -> list[SetOut]:
    _project_or_404(session, project_id)
    query = select(ItemSet).where(ItemSet.project_id == project_id).order_by(ItemSet.name)
    return [_set_out(s) for s in session.scalars(query)]


@router.post(
    "/projects/{project_id}/sets", response_model=SetOut, status_code=status.HTTP_201_CREATED
)
def create_set(project_id: int, body: SetIn, session: SessionDep) -> SetOut:
    _project_or_404(session, project_id)
    name = body.name.strip()
    _check_set_name(session, project_id, name, None)
    s = ItemSet(project_id=project_id, name=name, description=body.description)
    session.add(s)
    session.commit()
    return _set_out(s)


@router.patch("/sets/{set_id}", response_model=SetOut)
def update_set(set_id: int, body: SetUpdate, session: SessionDep) -> SetOut:
    s = _get_or_404(session, ItemSet, set_id, "Set")
    if body.name is not None:
        name = body.name.strip()
        _check_set_name(session, s.project_id, name, s.id)
        s.name = name
    if body.description is not None:
        s.description = body.description
    session.commit()
    return _set_out(s)


@router.delete("/sets/{set_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_set(set_id: int, session: SessionDep) -> None:
    """Delete a set. Its members stay in the project."""
    session.delete(_get_or_404(session, ItemSet, set_id, "Set"))
    session.commit()


@router.post("/sets/{set_id}/members", response_model=SetOut)
def add_members(set_id: int, members: list[Member], session: SessionDep) -> SetOut:
    """Add items to a set. Items already in it are ignored."""
    s = _get_or_404(session, ItemSet, set_id, "Set")
    existing = {_member_item(m)[0] + str(_member_item(m)[1].id) for m in s.members}
    for member in members:
        item = session.get(_MODELS[member.type], member.id)
        if item is None or item.project_id != s.project_id:
            raise HTTPException(status_code=422, detail=f"{member.type} not found in project")
        key = member.type + str(member.id)
        if key not in existing:
            s.members.append(SetMember(**{member.type: item}))
            existing.add(key)
    session.commit()
    return _set_out(s)


@router.post("/sets/{set_id}/members/remove", response_model=SetOut)
def remove_members(set_id: int, members: list[Member], session: SessionDep) -> SetOut:
    s = _get_or_404(session, ItemSet, set_id, "Set")
    drop = {(m.type, m.id) for m in members}
    for m in list(s.members):
        type_, item = _member_item(m)
        if (type_, item.id) in drop:
            s.members.remove(m)
    session.commit()
    return _set_out(s)


# ---------- see-also links ----------


class LinkIn(BaseModel):
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    target_document_id: int
    target_start: int | None = Field(default=None, ge=0)
    target_end: int | None = Field(default=None, gt=0)
    note: str = ""

    @model_validator(mode="after")
    def _ranges(self) -> "LinkIn":
        if self.end <= self.start:
            raise ValueError("end must be greater than start")
        if (self.target_start is None) != (self.target_end is None):
            raise ValueError("give both target_start and target_end, or neither")
        if self.target_start is not None and self.target_end <= self.target_start:
            raise ValueError("target_end must be greater than target_start")
        return self


class LinkOut(BaseModel):
    id: int
    document_id: int
    start: int
    end: int
    target_document_id: int
    target_document_name: str
    target_start: int | None
    target_end: int | None
    target_text: str | None
    note: str
    # "outgoing" links start in this file; "incoming" links point at it.
    direction: Literal["outgoing", "incoming"]
    source_document_name: str


def _link_out(link: SeeAlsoLink, direction: str) -> LinkOut:
    target_text = None
    if link.target_start is not None:
        target_text = link.target.content[link.target_start : link.target_end][:200]
    return LinkOut(
        id=link.id,
        document_id=link.document_id,
        start=link.start,
        end=link.end,
        target_document_id=link.target_document_id,
        target_document_name=link.target.name,
        target_start=link.target_start,
        target_end=link.target_end,
        target_text=target_text,
        note=link.note,
        direction=direction,
        source_document_name=link.document.name,
    )


@router.get("/documents/{document_id}/links", response_model=list[LinkOut])
def list_links(document_id: int, session: SessionDep) -> list[LinkOut]:
    doc = _get_or_404(session, Document, document_id, "Document")
    out = [_link_out(link, "outgoing") for link in sorted(doc.links, key=lambda x: x.start)]
    out += [
        _link_out(link, "incoming") for link in doc.incoming_links if link.document_id != doc.id
    ]
    return out


@router.post(
    "/documents/{document_id}/links", response_model=LinkOut, status_code=status.HTTP_201_CREATED
)
def create_link(document_id: int, body: LinkIn, session: SessionDep) -> LinkOut:
    doc = _get_or_404(session, Document, document_id, "Document")
    target = session.get(Document, body.target_document_id)
    if target is None or target.project_id != doc.project_id:
        raise HTTPException(status_code=422, detail="Target file not found in this project")
    if body.end > len(doc.content) or (body.target_end or 0) > len(target.content):
        raise HTTPException(status_code=422, detail="Range is outside the document text")
    link = SeeAlsoLink(
        document=doc,
        start=body.start,
        end=body.end,
        target=target,
        target_start=body.target_start,
        target_end=body.target_end,
        note=body.note.strip(),
    )
    session.add(link)
    session.commit()
    return _link_out(link, "outgoing")


@router.delete("/links/{link_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_link(link_id: int, session: SessionDep) -> None:
    session.delete(_get_or_404(session, SeeAlsoLink, link_id, "Link"))
    session.commit()
