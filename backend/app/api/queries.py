"""Word frequency and coding queries."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import SessionDep
from app.coding import Span
from app.models import Attribute, Case, Code, Document, ItemSet, Project
from app.queries import STOP_WORDS, difference, intersect, union, word_frequency

router = APIRouter(tags=["queries"])

MAX_PASSAGE_CHARS = 2000


class Scope(BaseModel):
    """Which text a query looks at. Empty fields mean no limit."""

    document_ids: list[int] | None = None
    set_id: int | None = None
    case_ids: list[int] | None = None
    attribute_id: int | None = None
    attribute_value: str | None = None

    @model_validator(mode="after")
    def _attribute_pair(self):
        if (self.attribute_id is None) != (self.attribute_value is None):
            raise ValueError("Give both an attribute and a value, or neither")
        return self


def _project_or_404(session: Session, project_id: int) -> None:
    if session.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found")


def _scoped_text(
    session: Session, project_id: int, scope: Scope
) -> list[tuple[Document, list[Span]]]:
    """Documents in scope, each with the spans of its text that are in scope."""
    query = select(Document).where(Document.project_id == project_id).order_by(Document.name)
    if scope.document_ids is not None:
        query = query.where(Document.id.in_(scope.document_ids))
    if scope.set_id is not None:
        item_set = session.get(ItemSet, scope.set_id)
        if item_set is None or item_set.project_id != project_id:
            raise HTTPException(status_code=422, detail="Set not found in this project")
        query = query.where(Document.id.in_([m.document_id for m in item_set.members]))
    docs = list(session.scalars(query))

    cases = _scoped_cases(session, project_id, scope)
    if cases is None:
        return [(doc, [(0, len(doc.content))]) for doc in docs]

    whole = {d.id for c in cases for d in c.documents}
    parts: dict[int, list[Span]] = {}
    for case in cases:
        for ref in case.references:
            parts.setdefault(ref.document_id, []).append((ref.start, ref.end))
    out = []
    for doc in docs:
        spans = [(0, len(doc.content))] if doc.id in whole else union(parts.get(doc.id, []))
        if spans:
            out.append((doc, spans))
    return out


def _scoped_cases(session: Session, project_id: int, scope: Scope) -> list[Case] | None:
    if scope.case_ids is None and scope.attribute_id is None:
        return None
    query = (
        select(Case)
        .where(Case.project_id == project_id)
        .options(selectinload(Case.documents), selectinload(Case.references))
    )
    if scope.case_ids is not None:
        query = query.where(Case.id.in_(scope.case_ids))
    cases = list(session.scalars(query))
    if scope.attribute_id is not None:
        attribute = session.get(Attribute, scope.attribute_id)
        if attribute is None or attribute.classification.project_id != project_id:
            raise HTTPException(status_code=422, detail="Attribute not found in this project")
        wanted = (scope.attribute_value or "").strip().casefold()
        matching = {v.case_id for v in attribute.values if v.value.strip().casefold() == wanted}
        cases = [c for c in cases if c.id in matching]
    return cases


# ---------- word frequency ----------


class WordFrequencyIn(Scope):
    code_id: int | None = None
    min_length: int = Field(default=3, ge=1, le=50)
    limit: int = Field(default=100, ge=1, le=1000)
    exclude_stop_words: bool = True
    extra_stop_words: list[str] = []


class WordCount(BaseModel):
    word: str
    count: int
    percentage: float
    document_count: int


class WordFrequencyOut(BaseModel):
    total_words: int
    document_count: int
    words: list[WordCount]


@router.post("/projects/{project_id}/queries/word-frequency", response_model=WordFrequencyOut)
def word_frequency_query(
    project_id: int, body: WordFrequencyIn, session: SessionDep
) -> WordFrequencyOut:
    """Most frequent words in the files in scope, optionally only text coded at a code."""
    _project_or_404(session, project_id)
    scoped = _scoped_text(session, project_id, body)
    if body.code_id is not None:
        code_ids = _code_ids(session, project_id, [body.code_id], include_subcodes=True)
        coded = _coded_spans(session, code_ids)
        scoped = [(doc, intersect(spans, coded.get(doc.id, []))) for doc, spans in scoped]
        scoped = [(doc, spans) for doc, spans in scoped if spans]

    texts = ["\n".join(doc.content[s:e] for s, e in spans) for doc, spans in scoped]
    stop = list(body.extra_stop_words)
    if body.exclude_stop_words:
        stop.extend(STOP_WORDS)
    total, top = word_frequency(
        texts, min_length=body.min_length, stop_words=stop, limit=body.limit
    )
    return WordFrequencyOut(
        total_words=total,
        document_count=len(scoped),
        words=[
            WordCount(word=w, count=n, percentage=round(100 * n / total, 2), document_count=docs)
            for w, n, docs in top
        ],
    )


# ---------- coding query ----------


class CodingQueryIn(Scope):
    all_of: list[int] = []
    any_of: list[int] = []
    none_of: list[int] = []
    include_subcodes: bool = True

    @model_validator(mode="after")
    def _needs_codes(self):
        if not self.all_of and not self.any_of:
            raise ValueError("Choose at least one code to find")
        return self


class Passage(BaseModel):
    document_id: int
    document_name: str
    start: int
    end: int
    text: str
    truncated: bool


class CodingQueryOut(BaseModel):
    passage_count: int
    document_count: int
    character_count: int
    passages: list[Passage]


def _code_ids(
    session: Session, project_id: int, ids: list[int], *, include_subcodes: bool
) -> set[int]:
    codes = {c.id: c for c in session.scalars(select(Code).where(Code.project_id == project_id))}
    missing = [i for i in ids if i not in codes]
    if missing:
        raise HTTPException(status_code=422, detail="Code not found in this project")
    found = set(ids)
    if include_subcodes:
        children: dict[int, list[int]] = {}
        for code in codes.values():
            if code.parent_id is not None:
                children.setdefault(code.parent_id, []).append(code.id)
        stack = list(ids)
        while stack:
            for child in children.get(stack.pop(), []):
                if child not in found:
                    found.add(child)
                    stack.append(child)
    return found


def _coded_spans(session: Session, code_ids: set[int]) -> dict[int, list[Span]]:
    """Merged coded spans per document for any of ``code_ids``."""
    spans: dict[int, list[Span]] = {}
    for code in session.scalars(
        select(Code).where(Code.id.in_(code_ids)).options(selectinload(Code.references))
    ):
        for ref in code.references:
            spans.setdefault(ref.document_id, []).append((ref.start, ref.end))
    return {doc_id: union(s) for doc_id, s in spans.items()}


@router.post("/projects/{project_id}/queries/coding", response_model=CodingQueryOut)
def coding_query(project_id: int, body: CodingQueryIn, session: SessionDep) -> CodingQueryOut:
    """Text coded at all of some codes, any of others, and none of a third group."""
    _project_or_404(session, project_id)

    def spans_for(code_id: int) -> dict[int, list[Span]]:
        ids = _code_ids(session, project_id, [code_id], include_subcodes=body.include_subcodes)
        return _coded_spans(session, ids)

    all_of = [spans_for(c) for c in body.all_of]
    any_of = [spans_for(c) for c in body.any_of]
    none_of = [spans_for(c) for c in body.none_of]

    passages: list[Passage] = []
    documents = set()
    characters = 0
    for doc, scope_spans in _scoped_text(session, project_id, body):
        result = scope_spans
        for spans in all_of:
            result = intersect(result, spans.get(doc.id, []))
        if any_of:
            result = intersect(result, union(*(s.get(doc.id, []) for s in any_of)))
        if none_of:
            result = difference(result, union(*(s.get(doc.id, []) for s in none_of)))
        for start, end in result:
            text = doc.content[start:end]
            passages.append(
                Passage(
                    document_id=doc.id,
                    document_name=doc.name,
                    start=start,
                    end=end,
                    text=text[:MAX_PASSAGE_CHARS],
                    truncated=len(text) > MAX_PASSAGE_CHARS,
                )
            )
            documents.add(doc.id)
            characters += end - start
    return CodingQueryOut(
        passage_count=len(passages),
        document_count=len(documents),
        character_count=characters,
        passages=passages,
    )
