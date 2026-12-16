"""Project exchange with other QDA software: REFI-QDA .qdpx export and import."""

from pathlib import Path

from fastapi import APIRouter, HTTPException, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel

from app import qdpx, reports
from app.api.codes import PALETTE
from app.api.deps import SessionDep, SettingsDep
from app.api.projects import ProjectOut
from app.models import Project

router = APIRouter(tags=["exchange"])


@router.get("/projects/{project_id}/export/qdpx")
def export_project(project_id: int, session: SessionDep) -> Response:
    """Download the project as a REFI-QDA .qdpx file for other QDA software."""
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    data = qdpx.export_qdpx(session, project)
    name = f"{reports.safe_filename(project.name)}.qdpx"
    return Response(
        content=data,
        media_type=qdpx.MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


class ImportOut(BaseModel):
    project: ProjectOut
    counts: dict[str, int]
    warnings: list[str]


@router.post("/import/qdpx", response_model=ImportOut, status_code=status.HTTP_201_CREATED)
async def import_project(file: UploadFile, session: SessionDep, settings: SettingsDep) -> ImportOut:
    """Create a new project from a REFI-QDA .qdpx (or .qde) file."""
    limit = settings.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status_code=413, detail=f"File is over {settings.max_upload_mb} MB.")
    try:
        report = qdpx.import_qdpx(session, data, Path(settings.storage_dir), PALETTE)
    except qdpx.QdpxError as exc:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return ImportOut(
        project=ProjectOut.model_validate(report.project),
        counts=report.counts,
        warnings=report.warnings,
    )
