from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app import ai as ai_service
from app.api import (
    ai,
    cases,
    codes,
    documents,
    exchange,
    health,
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


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    db = Database(settings.database_url)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db.migrate()
        yield
        db.engine.dispose()

    app = FastAPI(title="AQAS API", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.db = db
    app.state.ai_factory = ai_service.default_factory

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
    return app


app = create_app()
