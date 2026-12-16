"""Serve the built web app from the backend, so one process runs all of AQAS."""

import sys
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse


def default_web_dir() -> Path:
    """frontend/dist in a source checkout, or web/ inside a packaged (PyInstaller) app."""
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        return Path(bundle) / "web"
    # backend/app/web.py -> repo root
    return Path(__file__).resolve().parents[2] / "frontend" / "dist"


def mount_web_app(app: FastAPI, web_dir: Path) -> bool:
    """Serve files from web_dir, and index.html for every other non-API path.

    Returns False (and serves nothing) when the web app has not been built.
    Must be called after the API routers are included.
    """
    root = web_dir.resolve()
    index = root / "index.html"
    if not index.is_file():
        return False

    @app.get("/{path:path}", include_in_schema=False)
    def web_app(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        if path:
            candidate = (root / path).resolve()
            if candidate.is_file() and candidate.is_relative_to(root):
                return FileResponse(candidate)
        # The web app handles its own routes; always give it a fresh index.html.
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return True
