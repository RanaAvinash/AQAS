"""Word frequency and coding queries."""

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import SessionDep
from app.coding import Span, merge_spans
from app.models import Attribute, Case, Code, CodedReference, Document, ItemSet, Project
from app.queries import (
    STOP_WORDS,
    agreement,
    agreement_from_counts,
    covered,
    difference,
    intersect,
    union,
    word_frequency,
)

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

    covered = _case_spans(cases, docs)
    return [(doc, covered[doc.id]) for doc in docs if doc.id in covered]


def _case_spans(cases: list[Case], docs: list[Document]) -> dict[int, list[Span]]:
    """Text covered by any of ``cases`` in ``docs``: whole linked files plus coded passages."""
    whole = {d.id for c in cases for d in c.documents}
    parts: dict[int, list[Span]] = {}
    for case in cases:
        for ref in case.references:
            parts.setdefault(ref.document_id, []).append((ref.start, ref.end))
    out = {}
    for doc in docs:
        spans = [(0, len(doc.content))] if doc.id in whole else union(parts.get(doc.id, []))
        if spans:
            out[doc.id] = spans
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


# ---------- matrix coding query ----------


class MatrixIn(Scope):
    rows: list[int] = Field(min_length=1, max_length=200)
    column_kind: Literal["codes", "cases", "attribute"]
    column_ids: list[int] = []
    column_attribute_id: int | None = None
    include_subcodes: bool = True

    @model_validator(mode="after")
    def _columns(self):
        if self.column_kind == "attribute":
            if self.column_attribute_id is None:
                raise ValueError("Choose the attribute whose values make the columns")
        elif not self.column_ids:
            raise ValueError("Choose at least one column")
        if len(self.column_ids) > 200:
            raise ValueError("Choose at most 200 columns")
        return self


class MatrixColumn(BaseModel):
    """A column header. ``id`` is a code or case id; ``value`` an attribute value."""

    label: str
    id: int | None = None
    value: str | None = None


class MatrixRow(BaseModel):
    id: int
    label: str


class MatrixCell(BaseModel):
    references: int
    documents: int
    characters: int


class MatrixOut(BaseModel):
    rows: list[MatrixRow]
    columns: list[MatrixColumn]
    cells: list[list[MatrixCell]]


@router.post("/projects/{project_id}/queries/matrix", response_model=MatrixOut)
def matrix_query(project_id: int, body: MatrixIn, session: SessionDep) -> MatrixOut:
    """Cross-tabulate codes against codes, cases or attribute values.

    Each cell is the text coded at the row's code that also falls in the column.
    """
    _project_or_404(session, project_id)
    scoped = _scoped_text(session, project_id, body)
    docs = [doc for doc, _ in scoped]
    code_names = {
        c.id: c.name for c in session.scalars(select(Code).where(Code.project_id == project_id))
    }

    def code_spans(code_id: int) -> dict[int, list[Span]]:
        ids = _code_ids(session, project_id, [code_id], include_subcodes=body.include_subcodes)
        return _coded_spans(session, ids)

    rows = [(MatrixRow(id=i, label=code_names.get(i, "")), code_spans(i)) for i in body.rows]

    columns: list[tuple[MatrixColumn, dict[int, list[Span]]]] = []
    if body.column_kind == "codes":
        columns = [
            (MatrixColumn(id=i, label=code_names.get(i, "")), code_spans(i))
            for i in body.column_ids
        ]
    else:
        all_cases = list(
            session.scalars(
                select(Case)
                .where(Case.project_id == project_id)
                .options(selectinload(Case.documents), selectinload(Case.references))
                .order_by(Case.name)
            )
        )
        if body.column_kind == "cases":
            by_id = {c.id: c for c in all_cases}
            if any(i not in by_id for i in body.column_ids):
                raise HTTPException(status_code=422, detail="Case not found in this project")
            for i in body.column_ids:
                case = by_id[i]
                columns.append((MatrixColumn(id=i, label=case.name), _case_spans([case], docs)))
        else:
            attribute = session.get(Attribute, body.column_attribute_id)
            if attribute is None or attribute.classification.project_id != project_id:
                raise HTTPException(status_code=422, detail="Attribute not found in this project")
            groups: dict[str, tuple[str, set[int]]] = {}
            for v in attribute.values:
                key = v.value.strip().casefold()
                label, ids = groups.setdefault(key, (v.value.strip(), set()))
                ids.add(v.case_id)
            for key in sorted(groups, key=_natural):
                label, ids = groups[key]
                cases = [c for c in all_cases if c.id in ids]
                columns.append((MatrixColumn(label=label, value=label), _case_spans(cases, docs)))

    cells = []
    for _, row_spans in rows:
        line = []
        for _, col_spans in columns:
            references = documents = characters = 0
            for doc, scope_spans in scoped:
                found = intersect(
                    intersect(scope_spans, row_spans.get(doc.id, [])), col_spans.get(doc.id, [])
                )
                if found:
                    references += len(found)
                    documents += 1
                    characters += sum(e - s for s, e in found)
            line.append(
                MatrixCell(references=references, documents=documents, characters=characters)
            )
        cells.append(line)
    return MatrixOut(rows=[r for r, _ in rows], columns=[c for c, _ in columns], cells=cells)


def _natural(text: str) -> tuple:
    """Sort key that puts numbers in numeric order: 2 before 10."""
    try:
        return (0, float(text), "")
    except ValueError:
        return (1, 0.0, text)


# ---------- coders and coding comparison ----------


class CoderOut(BaseModel):
    name: str
    reference_count: int


@router.get("/projects/{project_id}/coders", response_model=list[CoderOut])
def list_coders(project_id: int, session: SessionDep) -> list[CoderOut]:
    """Everyone who has coded in this project, with how many references each made."""
    _project_or_404(session, project_id)
    rows = session.execute(
        select(CodedReference.created_by, func.count())
        .join(Code)
        .where(Code.project_id == project_id)
        .group_by(CodedReference.created_by)
        .order_by(CodedReference.created_by)
    )
    return [CoderOut(name=name, reference_count=n) for name, n in rows]


class ComparisonIn(Scope):
    coder_a: str = Field(min_length=1, max_length=32)
    coder_b: str = Field(min_length=1, max_length=32)
    code_ids: list[int] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _two_coders(self):
        if self.coder_a == self.coder_b:
            raise ValueError("Choose two different coders")
        return self


class Agreement(BaseModel):
    both: int
    a_only: int
    b_only: int
    neither: int
    agreement: float
    kappa: float


class ComparisonRow(Agreement):
    code_id: int
    code_name: str
    document_id: int | None
    document_name: str | None


class ComparisonOut(BaseModel):
    coder_a: str
    coder_b: str
    rows: list[ComparisonRow]


@router.post("/projects/{project_id}/queries/coding-comparison", response_model=ComparisonOut)
def coding_comparison(project_id: int, body: ComparisonIn, session: SessionDep) -> ComparisonOut:
    """Compare two coders' coding, character by character, for each code and file.

    Each code gets one row per file plus a summary row (document_id null) that
    pools characters across all files in scope.
    """
    _project_or_404(session, project_id)
    codes = {c.id: c for c in session.scalars(select(Code).where(Code.project_id == project_id))}
    if any(i not in codes for i in body.code_ids):
        raise HTTPException(status_code=422, detail="Code not found in this project")
    scoped = _scoped_text(session, project_id, body)

    refs: dict[tuple[int, int, str], list[Span]] = {}
    for ref in session.scalars(
        select(CodedReference).where(
            CodedReference.code_id.in_(body.code_ids),
            CodedReference.created_by.in_([body.coder_a, body.coder_b]),
        )
    ):
        refs.setdefault((ref.code_id, ref.document_id, ref.created_by), []).append(
            (ref.start, ref.end)
        )

    rows: list[ComparisonRow] = []
    for code_id in body.code_ids:
        code = codes[code_id]
        per_doc = []
        for doc, scope_spans in scoped:
            a = intersect(refs.get((code_id, doc.id, body.coder_a), []), scope_spans)
            b = intersect(refs.get((code_id, doc.id, body.coder_b), []), scope_spans)
            # Compare only the in-scope text: shift spans onto a joined, gap-free axis.
            length = covered(scope_spans)
            result = agreement(_compact(a, scope_spans), _compact(b, scope_spans), length)
            per_doc.append(
                ComparisonRow(
                    code_id=code_id,
                    code_name=code.name,
                    document_id=doc.id,
                    document_name=doc.name,
                    **result,
                )
            )
        rows.append(_pooled(code_id, code.name, per_doc))
        rows.extend(per_doc)
    return ComparisonOut(coder_a=body.coder_a, coder_b=body.coder_b, rows=rows)


def _compact(spans: list[Span], scope: list[Span]) -> list[Span]:
    """Map spans inside ``scope`` onto offsets within the concatenated scope text."""
    out = []
    offset = 0
    for scope_start, scope_end in merge_spans(scope):
        for start, end in spans:
            s, e = max(start, scope_start), min(end, scope_end)
            if s < e:
                out.append((s - scope_start + offset, e - scope_start + offset))
        offset += scope_end - scope_start
    return out


def _pooled(code_id: int, name: str, rows: list[ComparisonRow]) -> ComparisonRow:
    """One row for a code that pools character counts across all files."""
    result = agreement_from_counts(
        sum(r.both for r in rows),
        sum(r.a_only for r in rows),
        sum(r.b_only for r in rows),
        sum(r.neither for r in rows),
    )
    return ComparisonRow(
        code_id=code_id, code_name=name, document_id=None, document_name=None, **result
    )


# ---------- summaries for charts ----------


class SummaryIn(Scope):
    include_subcodes: bool = False


class CodeSummary(BaseModel):
    id: int
    parent_id: int | None
    name: str
    color: str
    references: int
    documents: int
    characters: int


@router.post("/projects/{project_id}/queries/code-summary", response_model=list[CodeSummary])
def code_summary(project_id: int, body: SummaryIn, session: SessionDep) -> list[CodeSummary]:
    """How much coding each code has within the scope, in codebook order by name."""
    _project_or_404(session, project_id)
    scoped = _scoped_text(session, project_id, body)
    codes = list(
        session.scalars(select(Code).where(Code.project_id == project_id).order_by(Code.name))
    )
    out = []
    for code in codes:
        ids = _code_ids(session, project_id, [code.id], include_subcodes=body.include_subcodes)
        coded = _coded_spans(session, ids)
        references = documents = characters = 0
        for doc, scope_spans in scoped:
            found = intersect(scope_spans, coded.get(doc.id, []))
            if found:
                references += len(found)
                documents += 1
                characters += covered(found)
        out.append(
            CodeSummary(
                id=code.id,
                parent_id=code.parent_id,
                name=code.name,
                color=code.color,
                references=references,
                documents=documents,
                characters=characters,
            )
        )
    return out


class CoverageIn(Scope):
    code_id: int
    include_subcodes: bool = True


class FileCoverage(BaseModel):
    document_id: int
    document_name: str
    references: int
    characters: int
    length: int
    coverage: float


@router.post("/projects/{project_id}/queries/code-coverage", response_model=list[FileCoverage])
def code_coverage(project_id: int, body: CoverageIn, session: SessionDep) -> list[FileCoverage]:
    """For one code, the share of each in-scope file's text that is coded at it."""
    _project_or_404(session, project_id)
    ids = _code_ids(session, project_id, [body.code_id], include_subcodes=body.include_subcodes)
    coded = _coded_spans(session, ids)
    out = []
    for doc, scope_spans in _scoped_text(session, project_id, body):
        found = intersect(scope_spans, coded.get(doc.id, []))
        length = covered(scope_spans)
        characters = covered(found)
        out.append(
            FileCoverage(
                document_id=doc.id,
                document_name=doc.name,
                references=len(found),
                characters=characters,
                length=length,
                coverage=round(100 * characters / length, 2) if length else 0.0,
            )
        )
    return out
