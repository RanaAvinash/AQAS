from fastapi import APIRouter, Request
from pydantic import BaseModel

from app import __version__

router = APIRouter(tags=["system"])


class Health(BaseModel):
    status: str
    version: str
    database: bool
    ai_available: bool
    transcription_available: bool


@router.get("/health", response_model=Health)
def health(request: Request) -> Health:
    db_ok = request.app.state.db.is_healthy()
    return Health(
        status="ok" if db_ok else "degraded",
        version=__version__,
        database=db_ok,
        ai_available=request.app.state.settings.ai_available,
        transcription_available=request.app.state.transcriber_factory(request.app.state.settings)
        is not None,
    )
