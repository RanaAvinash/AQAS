from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__, transcripts, web
from app import ai as ai_service
from app.api import (
    ai,
    cases,
    codes,
    documents,
    exchange,
    health,
    media,
    memos,
    organize,
    projects,
    queries,
    references,
    reports,
    surveys,
)
from app.config import Settings, get_settings
from app.db import Database
from app.models import Document


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    db = Database(settings.database_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db.migrate()
        # A transcription that was running when the server stopped will never finish.
        with db.session_factory() as session:
            session.query(Document).filter(Document.transcript_status == "running").update(
                {"transcript_status": "failed", "transcript_error": "Interrupted by a restart."}
            )
            session.commit()
        yield
        db.engine.dispose()

    app = FastAPI(title="AQAS API", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.db = db
    app.state.ai_factory = ai_service.default_factory
    app.state.transcriber_factory = transcripts.default_transcriber

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health.router, prefix="/api")
    app.include_router(ai.router, prefix="/api")
    app.include_router(projects.router, prefix="/api")
    app.include_router(documents.router, prefix="/api")
    app.include_router(codes.router, prefix="/api")
    app.include_router(references.router, prefix="/api")
    app.include_router(cases.router, prefix="/api")
    app.include_router(memos.router, prefix="/api")
    app.include_router(organize.router, prefix="/api")
    app.include_router(queries.router, prefix="/api")
    app.include_router(reports.router, prefix="/api")
    app.include_router(exchange.router, prefix="/api")
    app.include_router(surveys.router, prefix="/api")
    app.include_router(media.router, prefix="/api")
    # Last, so the web app's catch-all route never shadows the API.
    app.state.web_app_served = web.mount_web_app(app, settings.web_dir or web.default_web_dir())
    return app


app = create_app()
