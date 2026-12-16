"""Audio and video: playback, transcripts and local transcription."""

import logging
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import SessionDep
from app.models import (
    Annotation,
    CaseReference,
    CodedReference,
    CodeSuggestion,
    Document,
    SeeAlsoLink,
    TranscriptSegment,
)
from app.transcripts import Segment, TranscriptError, build_text, media_type, parse_transcript

router = APIRouter(tags=["media"])
log = logging.getLogger(__name__)

MAX_TRANSCRIPT_MB = 20
# Errors from these come from fetching the model, not from transcribing.
_NETWORK_MODULES = {"huggingface_hub", "requests", "urllib3", "httpx", "httpcore"}


def _media_or_404(session: Session, document_id: int) -> Document:
    document = session.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    if document.kind not in ("audio", "video"):
        raise HTTPException(status_code=422, detail="This file is not audio or video")
    return document


@router.get("/documents/{document_id}/media")
def get_media(document_id: int, session: SessionDep) -> FileResponse:
    """The original recording, with range support so players can seek."""
    document = _media_or_404(session, document_id)
    path = Path(document.storage_path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="The recording file is missing")
    return FileResponse(path, media_type=media_type(document.name))


class SegmentOut(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    start_ms: int
    end_ms: int
    start: int
    end: int
    speaker: str


class TranscriptOut(BaseModel):
    status: str
    error: str
    content: str
    segments: list[SegmentOut]


def _transcript_out(document: Document) -> TranscriptOut:
    return TranscriptOut(
        status=document.transcript_status,
        error=document.transcript_error,
        content=document.content,
        segments=[SegmentOut.model_validate(s) for s in document.segments],
    )


@router.get("/documents/{document_id}/transcript", response_model=TranscriptOut)
def get_transcript(document_id: int, session: SessionDep) -> TranscriptOut:
    return _transcript_out(_media_or_404(session, document_id))


def _check_replaceable(session: Session, document: Document) -> None:
    """A transcript can be replaced only while nothing is anchored to its text."""
    anchored = [
        session.scalar(select(m.id).where(m.document_id == document.id).limit(1))
        for m in (CodedReference, CaseReference, Annotation, SeeAlsoLink)
    ]
    incoming = session.scalar(
        select(SeeAlsoLink.id).where(SeeAlsoLink.target_document_id == document.id).limit(1)
    )
    if any(a is not None for a in anchored) or incoming is not None:
        raise HTTPException(
            status_code=409,
            detail="This transcript already has coding, case passages, annotations or links. "
            "Remove them before replacing the transcript.",
        )


def _store(session: Session, document: Document, segments: list[Segment]) -> None:
    text, placed = build_text(segments)
    document.content = text
    document.segments.clear()
    for position, s in enumerate(placed):
        document.segments.append(
            TranscriptSegment(
                position=position,
                start_ms=s.start_ms,
                end_ms=s.end_ms,
                start=s.start,
                end=s.end,
                speaker=s.speaker,
            )
        )
    # AI suggestions point into the old text.
    for suggestion in session.scalars(
        select(CodeSuggestion).where(CodeSuggestion.document_id == document.id)
    ):
        session.delete(suggestion)
    if document.summary is not None:
        session.delete(document.summary)


@router.post("/documents/{document_id}/transcript", response_model=TranscriptOut)
async def import_transcript(
    document_id: int, file: UploadFile, session: SessionDep
) -> TranscriptOut:
    """Use an SRT, WebVTT or timestamped text file as the recording's transcript."""
    document = _media_or_404(session, document_id)
    if document.transcript_status == "running":
        raise HTTPException(status_code=409, detail="Transcription is still running")
    _check_replaceable(session, document)
    limit = MAX_TRANSCRIPT_MB * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status_code=413, detail=f"File is over {MAX_TRANSCRIPT_MB} MB.")
    try:
        segments = parse_transcript(file.filename or "", data)
    except TranscriptError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    _store(session, document, segments)
    document.transcript_status, document.transcript_error = "done", ""
    session.commit()
    session.refresh(document)
    return _transcript_out(document)


def _is_download_error(exc: Exception) -> bool:
    roots = {cls.__module__.split(".")[0] for cls in type(exc).__mro__}
    return any(root.rstrip("0123456789") in _NETWORK_MODULES for root in roots)


def _run_transcription(request_app, document_id: int) -> None:
    factory = request_app.state.db.session_factory
    with factory() as session:
        document = session.get(Document, document_id)
        if document is None:
            return
        transcriber = request_app.state.transcriber_factory(request_app.state.settings)
        try:
            segments = list(transcriber.transcribe(document.storage_path))
            if not any(s.text.strip() for s in segments):
                raise RuntimeError("No speech was found in the recording.")
        except Exception as exc:  # noqa: BLE001 - reported to the user, not re-raised
            log.exception("Transcription failed for document %s", document_id)
            session.rollback()
            document = session.get(Document, document_id)
            document.transcript_status = "failed"
            message = str(exc)[:400] or exc.__class__.__name__
            if _is_download_error(exc):
                message = (
                    f"Could not download the Whisper model ({message}). The first "
                    "transcription needs internet access to fetch it; after that it runs offline."
                )
            document.transcript_error = message
            session.commit()
            return
        _store(session, document, segments)
        document.transcript_status, document.transcript_error = "done", ""
        session.commit()


@router.post("/documents/{document_id}/transcribe", response_model=TranscriptOut, status_code=202)
def transcribe(
    document_id: int, request: Request, background: BackgroundTasks, session: SessionDep
) -> TranscriptOut:
    """Transcribe the recording on this computer with Whisper, in the background.

    Poll GET /transcript until the status is "done" or "failed".
    """
    document = _media_or_404(session, document_id)
    if request.app.state.transcriber_factory(request.app.state.settings) is None:
        raise HTTPException(
            status_code=503,
            detail=(
                "Local transcription is not installed. "
                "Run the installer again with --with-transcription."
            ),
        )
    if document.transcript_status == "running":
        raise HTTPException(status_code=409, detail="Transcription is already running")
    _check_replaceable(session, document)
    document.transcript_status, document.transcript_error = "running", ""
    session.commit()
    background.add_task(_run_transcription, request.app, document.id)
    return _transcript_out(document)
