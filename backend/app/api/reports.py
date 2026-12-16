"""Downloadable reports: codebook, coding report and cases."""

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response

from app import reports
from app.api.deps import SessionDep
from app.models import Project

router = APIRouter(tags=["reports"])

Format = Literal["csv", "docx"]


def _project(session, project_id: int) -> Project:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _download(data: bytes, project: Project, stem: str, fmt: str) -> Response:
    name = f"{reports.safe_filename(project.name)}-{stem}.{fmt}"
    media = reports.CSV_TYPE if fmt == "csv" else reports.DOCX_TYPE
    return Response(
        content=data,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/projects/{project_id}/reports/codebook")
def codebook(project_id: int, session: SessionDep, format: Format = "docx") -> Response:
    """Every code with its description, hierarchy and coding counts."""
    project = _project(session, project_id)
    data = (
        reports.codebook_csv(session, project_id)
        if format == "csv"
        else reports.codebook_docx(session, project)
    )
    return _download(data, project, "codebook", format)


@router.get("/projects/{project_id}/reports/coding")
def coding(
    project_id: int,
    session: SessionDep,
    format: Format = "docx",
    code_id: Annotated[list[int] | None, Query()] = None,
) -> Response:
    """Coded passages for some or all codes, grouped by code and file."""
    project = _project(session, project_id)
    data = (
        reports.coding_csv(session, project_id, code_id)
        if format == "csv"
        else reports.coding_docx(session, project, code_id)
    )
    return _download(data, project, "coding", format)


@router.get("/projects/{project_id}/reports/cases")
def cases(project_id: int, session: SessionDep) -> Response:
    """Cases with their classification, attribute values and files, as CSV."""
    project = _project(session, project_id)
    return _download(reports.cases_csv(session, project_id), project, "cases", "csv")


@router.get("/projects/{project_id}/reports/ai-audit")
def ai_audit(project_id: int, session: SessionDep) -> Response:
    """The AI audit log as CSV: what was sent to or done with AI, when and by which model."""
    project = _project(session, project_id)
    return _download(reports.ai_audit_csv(session, project_id), project, "ai-audit", "csv")
