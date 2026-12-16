"""AI-assisted analysis: file summaries and suggested coding for people to review."""

import re
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai import SENTIMENT_ROOT, AIError, AIService, CodebookEntry, ReviewCode
from app.api.codes import CodeOut, CodeUpdate, _next_color, merge_code, update_code
from app.api.deps import SessionDep
from app.api.references import ReferenceOut, _code, _refs
from app.models import (
    AIEvent,
    Code,
    CodedReference,
    CodeSuggestion,
    Document,
    DocumentSummary,
    Project,
)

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


def _log(
    session: Session,
    project_id: int,
    action: str,
    detail: str = "",
    model: str = "",
    document_name: str = "",
) -> None:
    """Add an entry to the project's AI audit log (committed with the caller's changes)."""
    session.add(
        AIEvent(
            project_id=project_id,
            action=action,
            detail=detail,
            model=model,
            document_name=document_name,
            created_at=datetime.now(UTC),
        )
    )


def _excerpt(text: str, limit: int = 120) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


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
    _log(session, document.project_id, "summary", "Summarised the file", ai.model, document.name)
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
    session.flush()
    count = len(_pending(session, document_id, "codes"))
    rule = "new codes allowed" if body.allow_new_codes else "existing codes only"
    _log(
        session,
        document.project_id,
        "suggest_coding",
        f"{count} suggestions ({rule})",
        ai.model,
        document.name,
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
    session.flush()
    count = len(_pending(session, document_id, "sentiment"))
    _log(
        session,
        document.project_id,
        "sentiment",
        f"{count} sentiment suggestions",
        ai.model,
        document.name,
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
    _log(
        session,
        document.project_id,
        "accept",
        f"{code.name}: “{_excerpt(document.content[suggestion.start : suggestion.end])}”",
        suggestion.model,
        document.name,
    )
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
    document = suggestion.document
    name = suggestion.code.name if suggestion.code else suggestion.new_code_name
    _log(
        session,
        document.project_id,
        "reject",
        f"{name}: “{_excerpt(document.content[suggestion.start : suggestion.end])}”",
        suggestion.model,
        document.name,
    )
    session.commit()
    session.refresh(suggestion)
    return _suggestion_out(suggestion)


# ---------- codebook review ----------


class ProposalOut(BaseModel):
    action: Literal["describe", "rename", "merge"]
    code_id: int
    code_name: str
    target_code_id: int | None = None
    target_code_name: str | None = None
    new_name: str | None = None
    description: str | None = None
    rationale: str = ""


def _path(code: Code) -> str:
    parts, node = [], code
    while node is not None:
        parts.append(node.name)
        node = node.parent
    return " / ".join(reversed(parts))


def _project_or_404(session: Session, project_id: int) -> Project:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _under_sentiment(code: Code) -> bool:
    node = code
    while node.parent is not None:
        node = node.parent
    return node.name.casefold() == SENTIMENT_ROOT.casefold()


def _is_ancestor(code: Code, other: Code) -> bool:
    node = other
    while node is not None:
        if node.id == code.id:
            return True
        node = node.parent
    return False


@router.post("/projects/{project_id}/ai/codebook-review", response_model=list[ProposalOut])
def review_codebook(project_id: int, session: SessionDep, ai: AIDep) -> list[ProposalOut]:
    """Ask Claude to propose code descriptions, clearer names and merges.

    Proposals are not stored or applied: the researcher applies the ones they want.
    The codebook sent includes up to three short example passages per code.
    """
    _project_or_404(session, project_id)
    codes = list(
        session.scalars(select(Code).where(Code.project_id == project_id).order_by(Code.id))
    )
    if not codes:
        return []
    review = []
    for code in codes:
        if _under_sentiment(code):
            continue
        refs = sorted(code.references, key=lambda r: (r.document_id, r.start))
        examples = [_excerpt(r.document.content[r.start : r.end], 200) for r in refs[:3]]
        review.append(ReviewCode(code.id, _path(code), code.description, len(refs), examples))
    raw = _run(lambda: ai.review_codebook(review)) if review else []

    by_id = {c.id: c for c in codes if not _under_sentiment(c)}
    out: list[ProposalOut] = []
    seen = set()
    for p in raw:
        code = by_id.get(p.code_id)
        if code is None:
            continue
        item = ProposalOut(
            action=p.action, code_id=code.id, code_name=code.name, rationale=p.rationale.strip()
        )
        if p.action == "describe":
            if not p.description.strip():
                continue
            item.description = p.description.strip()
        elif p.action == "rename":
            name = p.new_name.strip()[:200]
            if not name or name == code.name:
                continue
            item.new_name = name
        else:
            target = by_id.get(p.target_code_id)
            if target is None or _is_ancestor(code, target):
                continue
            item.target_code_id, item.target_code_name = target.id, target.name
        key = (item.action, item.code_id, item.target_code_id)
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    _log(session, project_id, "codebook_review", f"{len(out)} proposals", ai.model)
    session.commit()
    return out


class ApplyIn(BaseModel):
    action: Literal["describe", "rename", "merge"]
    code_id: int
    target_code_id: int | None = None
    new_name: str | None = None
    description: str | None = None


@router.post("/projects/{project_id}/ai/codebook-review/apply", response_model=CodeOut)
def apply_proposal(project_id: int, body: ApplyIn, session: SessionDep) -> CodeOut:
    """Apply one codebook proposal the researcher accepted, and log it."""
    code = session.get(Code, body.code_id)
    if code is None or code.project_id != project_id:
        raise HTTPException(status_code=404, detail="Code not found")
    name = code.name
    if body.action == "describe":
        if body.description is None:
            raise HTTPException(status_code=422, detail="description is required")
        result = update_code(code.id, CodeUpdate(description=body.description), session)
        detail = f"Described {name}: {_excerpt(body.description)}"
    elif body.action == "rename":
        if not body.new_name:
            raise HTTPException(status_code=422, detail="new_name is required")
        result = update_code(code.id, CodeUpdate(name=body.new_name), session)
        detail = f"Renamed {name} to {result.name}"
    else:
        if body.target_code_id is None:
            raise HTTPException(status_code=422, detail="target_code_id is required")
        result = merge_code(code.id, body.target_code_id, session)
        detail = f"Merged {name} into {result.name}"
    _log(session, project_id, "codebook_change", detail)
    session.commit()
    return result


# ---------- audit log ----------


class AIEventOut(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    action: str
    document_name: str
    detail: str
    model: str
    created_at: datetime


@router.get("/projects/{project_id}/ai/audit", response_model=list[AIEventOut])
def audit_log(project_id: int, session: SessionDep, limit: int = 200) -> list[AIEventOut]:
    """The project's AI audit log, newest first."""
    _project_or_404(session, project_id)
    events = session.scalars(
        select(AIEvent)
        .where(AIEvent.project_id == project_id)
        .order_by(AIEvent.id.desc())
        .limit(max(1, min(limit, 1000)))
    )
    return [AIEventOut.model_validate(e) for e in events]
