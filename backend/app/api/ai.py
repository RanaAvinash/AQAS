"""AI-assisted analysis: file summaries and suggested coding for people to review."""

import re
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai import SENTIMENT_ROOT, AIError, AIService, CodebookEntry
from app.api.codes import _next_color
from app.api.deps import SessionDep
from app.api.references import ReferenceOut, _code, _refs
from app.models import Code, CodedReference, CodeSuggestion, Document, DocumentSummary

router = APIRouter(tags=["ai"])

AI_CODER = "ai"


def get_ai(request: Request) -> AIService:
    settings = request.app.state.settings
    if not settings.ai_available:
        raise HTTPException(
            status_code=503,
            detail="AI features are off. Set AQAS_AI_ENABLED=true and AQAS_ANTHROPIC_API_KEY.",
        )
    return request.app.state.ai_factory(settings)


AIDep = Annotated[AIService, Depends(get_ai)]


def _document(session: Session, document_id: int) -> Document:
    document = session.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return document


def _run(call):
    try:
        return call()
    except AIError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None


# ---------- summaries ----------


class SummaryOut(BaseModel):
    summary: str
    key_points: list[str]
    model: str
    created_at: datetime


def _summary_out(s: DocumentSummary) -> SummaryOut:
    return SummaryOut(
        summary=s.summary,
        key_points=[p for p in s.key_points.split("\n") if p],
        model=s.model,
        created_at=s.created_at,
    )


@router.get("/documents/{document_id}/ai/summary", response_model=SummaryOut | None)
def get_summary(document_id: int, session: SessionDep) -> SummaryOut | None:
    document = _document(session, document_id)
    return _summary_out(document.summary) if document.summary else None


@router.post("/documents/{document_id}/ai/summary", response_model=SummaryOut)
def summarize(document_id: int, session: SessionDep, ai: AIDep) -> SummaryOut:
    """Ask Claude for a summary of the file, replacing any earlier one."""
    document = _document(session, document_id)
    result = _run(lambda: ai.summarize(document.name, document.content))
    if document.summary is None:
        document.summary = DocumentSummary(summary="", model=ai.model)
    document.summary.summary = result.summary.strip()
    document.summary.key_points = "\n".join(
        p.strip().replace("\n", " ") for p in result.key_points if p.strip()
    )
    document.summary.model = ai.model
    document.summary.created_at = datetime.now(UTC)
    session.commit()
    session.refresh(document)
    return _summary_out(document.summary)


# ---------- suggested coding ----------


class SuggestIn(BaseModel):
    allow_new_codes: bool = True


class SuggestionOut(BaseModel):
    id: int
    document_id: int
    code_id: int | None
    code_name: str
    is_new_code: bool
    kind: str
    start: int
    end: int
    text: str
    rationale: str
    status: str
    model: str


def _suggestion_out(s: CodeSuggestion) -> SuggestionOut:
    return SuggestionOut(
        id=s.id,
        document_id=s.document_id,
        code_id=s.code_id,
        code_name=s.code.name if s.code else (s.new_code_name or ""),
        is_new_code=s.code_id is None,
        kind=s.kind,
        start=s.start,
        end=s.end,
        text=s.document.content[s.start : s.end],
        rationale=s.rationale,
        status=s.status,
        model=s.model,
    )


def locate(text: str, quote: str, after: int = 0) -> tuple[int, int] | None:
    """Find a quoted passage in the text: exactly, else ignoring case and spacing."""
    quote = quote.strip()
    if not quote:
        return None
    index = text.find(quote, after)
    if index < 0 and after:
        index = text.find(quote)
    if index >= 0:
        return index, index + len(quote)
    words = [re.escape(w) for w in quote.split()]
    match = re.compile(r"\s+".join(words), re.IGNORECASE).search(text)
    return (match.start(), match.end()) if match else None


def _pending(session: Session, document_id: int, kind: str | None = None) -> list[CodeSuggestion]:
    query = select(CodeSuggestion).where(
        CodeSuggestion.document_id == document_id, CodeSuggestion.status == "pending"
    )
    if kind is not None:
        query = query.where(CodeSuggestion.kind == kind)
    return list(session.scalars(query.order_by(CodeSuggestion.start, CodeSuggestion.id)))


def _coded_spans(session: Session, document_id: int) -> set[tuple[int, int, int]]:
    return {
        (r.code_id, r.start, r.end)
        for r in session.scalars(
            select(CodedReference).where(CodedReference.document_id == document_id)
        )
    }


def _find_code(session: Session, project_id: int, name: str, parent_id: int | None) -> Code | None:
    parent = Code.parent_id.is_(None) if parent_id is None else Code.parent_id == parent_id
    return session.scalar(
        select(Code).where(
            Code.project_id == project_id, parent, func.lower(Code.name) == name.lower()
        )
    )


def _find_or_create_code(
    session: Session, project_id: int, name: str, parent_id: int | None, description: str
) -> Code:
    code = _find_code(session, project_id, name, parent_id)
    if code is None:
        code = Code(
            project_id=project_id,
            parent_id=parent_id,
            name=name,
            description=description,
            color=_next_color(session, project_id),
        )
        session.add(code)
        session.flush()
    return code


@router.get("/documents/{document_id}/ai/suggestions", response_model=list[SuggestionOut])
def list_suggestions(document_id: int, session: SessionDep) -> list[SuggestionOut]:
    _document(session, document_id)
    return [_suggestion_out(s) for s in _pending(session, document_id)]


@router.post("/documents/{document_id}/ai/suggestions", response_model=list[SuggestionOut])
def suggest(
    document_id: int,
    body: SuggestIn,
    session: SessionDep,
    ai: AIDep,
) -> list[SuggestionOut]:
    """Ask Claude to suggest coding for the file. Replaces earlier pending suggestions.

    Quotes that cannot be found in the file, or that are already coded at the same
    code, are dropped.
    """
    document = _document(session, document_id)
    codes = list(
        session.scalars(
            select(Code).where(Code.project_id == document.project_id).order_by(Code.name)
        )
    )
    by_name = {c.name.casefold(): c for c in codes}
    codebook = [CodebookEntry(c.name, c.description) for c in codes]
    raw = _run(
        lambda: ai.suggest_codes(document.name, document.content, codebook, body.allow_new_codes)
    )

    for old in _pending(session, document_id, "codes"):
        session.delete(old)
    coded = _coded_spans(session, document_id)
    seen = set()
    for item in raw:
        code = by_name.get(item.code_name.strip().casefold())
        new_name = None
        if code is None:
            if not body.allow_new_codes or not item.code_name.strip():
                continue
            new_name = item.code_name.strip()[:200]
        span = locate(document.content, item.quote)
        if span is None:
            continue
        key = (code.id if code else new_name.casefold(), *span)
        if key in seen or (code and (code.id, *span) in coded):
            continue
        seen.add(key)
        session.add(
            CodeSuggestion(
                document_id=document_id,
                code_id=code.id if code else None,
                new_code_name=new_name,
                start=span[0],
                end=span[1],
                rationale=item.rationale.strip(),
                model=ai.model,
            )
        )
    session.commit()
    return [_suggestion_out(s) for s in _pending(session, document_id)]


@router.post("/documents/{document_id}/ai/sentiment", response_model=list[SuggestionOut])
def suggest_sentiment(document_id: int, session: SessionDep, ai: AIDep) -> list[SuggestionOut]:
    """Ask Claude to rate the feeling in passages of the file, as sentiment suggestions.

    Each passage is suggested for a code under "Sentiment" (Very negative, Moderately
    negative, Moderately positive, Very positive). Replaces earlier pending sentiment
    suggestions; neutral passages are not coded.
    """
    document = _document(session, document_id)
    raw = _run(lambda: ai.classify_sentiment(document.name, document.content))

    for old in _pending(session, document_id, "sentiment"):
        session.delete(old)
    root = _find_code(session, document.project_id, SENTIMENT_ROOT, None)
    coded = _coded_spans(session, document_id)
    seen = set()
    after = 0
    for item in raw:
        span = locate(document.content, item.quote, after)
        if span is None:
            continue
        after = span[1]
        code = _find_code(session, document.project_id, item.sentiment, root.id) if root else None
        key = (item.sentiment, *span)
        if key in seen or (code and (code.id, *span) in coded):
            continue
        seen.add(key)
        session.add(
            CodeSuggestion(
                document_id=document_id,
                code_id=code.id if code else None,
                new_code_name=None if code else item.sentiment,
                kind="sentiment",
                start=span[0],
                end=span[1],
                rationale=item.rationale.strip(),
                model=ai.model,
            )
        )
    session.commit()
    return [_suggestion_out(s) for s in _pending(session, document_id, "sentiment")]


class AcceptOut(BaseModel):
    suggestion: SuggestionOut
    references: list[ReferenceOut]


def _pending_or_404(session: Session, suggestion_id: int) -> CodeSuggestion:
    suggestion = session.get(CodeSuggestion, suggestion_id)
    if suggestion is None:
        raise HTTPException(status_code=404, detail="Suggestion not found")
    if suggestion.status != "pending":
        raise HTTPException(status_code=409, detail=f"Suggestion already {suggestion.status}")
    return suggestion


def _accept(session: Session, suggestion: CodeSuggestion) -> None:
    """Code the suggested passage as coder "ai", creating its code first if needed."""
    document = suggestion.document
    code = suggestion.code
    if code is None:
        name = suggestion.new_code_name or "AI suggested code"
        if suggestion.kind == "sentiment":
            root = _find_or_create_code(
                session, document.project_id, SENTIMENT_ROOT, None, "Sentiment rated by AI"
            )
            code = _find_or_create_code(
                session, document.project_id, name, root.id, "Sentiment rated by AI"
            )
        else:
            code = _find_or_create_code(session, document.project_id, name, None, "Suggested by AI")
        # Point every pending suggestion for this new code at the code just made.
        for other in session.scalars(
            select(CodeSuggestion).where(
                CodeSuggestion.status == "pending",
                CodeSuggestion.kind == suggestion.kind,
                CodeSuggestion.code_id.is_(None),
                func.lower(CodeSuggestion.new_code_name) == name.lower(),
            )
        ):
            if other.document.project_id == document.project_id:
                other.code_id = code.id
                other.new_code_name = None
    suggestion.code_id = code.id
    suggestion.new_code_name = None
    suggestion.status = "accepted"
    session.flush()
    _code(
        session,
        CodedReference,
        "code_id",
        document.id,
        code.id,
        suggestion.start,
        suggestion.end,
        AI_CODER,
    )


def _references(session: Session, document_id: int) -> list[ReferenceOut]:
    return [ReferenceOut.model_validate(r) for r in _refs(session, CodedReference, document_id)]


@router.post("/suggestions/{suggestion_id}/accept", response_model=AcceptOut)
def accept(suggestion_id: int, session: SessionDep) -> AcceptOut:
    """Code the passage, recorded as coded by "ai", creating a new code if needed."""
    suggestion = _pending_or_404(session, suggestion_id)
    _accept(session, suggestion)
    session.commit()
    session.refresh(suggestion)
    return AcceptOut(
        suggestion=_suggestion_out(suggestion),
        references=_references(session, suggestion.document_id),
    )


class AcceptAllIn(BaseModel):
    kind: Literal["codes", "sentiment"] | None = None


class AcceptAllOut(BaseModel):
    accepted: int
    references: list[ReferenceOut]


@router.post("/documents/{document_id}/ai/suggestions/accept-all", response_model=AcceptAllOut)
def accept_all(document_id: int, body: AcceptAllIn, session: SessionDep) -> AcceptAllOut:
    """Accept every pending suggestion of the file (optionally only one kind)."""
    _document(session, document_id)
    pending = _pending(session, document_id, body.kind)
    for suggestion in pending:
        _accept(session, suggestion)
    session.commit()
    return AcceptAllOut(accepted=len(pending), references=_references(session, document_id))


@router.post("/suggestions/{suggestion_id}/reject", response_model=SuggestionOut)
def reject(suggestion_id: int, session: SessionDep) -> SuggestionOut:
    suggestion = _pending_or_404(session, suggestion_id)
    suggestion.status = "rejected"
    session.commit()
    session.refresh(suggestion)
    return _suggestion_out(suggestion)
