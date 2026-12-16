import shutil
import uuid
from datetime import datetime
from pathlib import Path, PurePath

from fastapi import APIRouter, HTTPException, UploadFile, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.api.deps import SessionDep, SettingsDep
from app.importers import ImportError_, UnsupportedFileType, extract
from app.models import Document, Project
from app.transcripts import media_kind

router = APIRouter(tags=["documents"])


class DocumentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    name: str
    kind: str
    size_bytes: int
    created_at: datetime


class DocumentOut(DocumentSummary):
    content: str


class ImportFailure(BaseModel):
    name: str
    error: str


class ImportResult(BaseModel):
    imported: list[DocumentSummary]
    failed: list[ImportFailure]


def _project_or_404(session, project_id: int) -> Project:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _document_or_404(session, document_id: int) -> Document:
    document = session.get(Document, document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    return document


@router.get("/projects/{project_id}/documents", response_model=list[DocumentSummary])
def list_documents(project_id: int, session: SessionDep) -> list[Document]:
    _project_or_404(session, project_id)
    query = select(Document).where(Document.project_id == project_id).order_by(Document.name)
    return list(session.scalars(query))


@router.post(
    "/projects/{project_id}/documents",
    response_model=ImportResult,
    status_code=status.HTTP_201_CREATED,
)
async def import_documents(
    project_id: int, files: list[UploadFile], session: SessionDep, settings: SettingsDep
) -> ImportResult:
    """Import one or more files. Each file succeeds or fails on its own."""
    _project_or_404(session, project_id)
    limit = settings.max_upload_mb * 1024 * 1024
    storage = Path(settings.storage_dir) / str(project_id)

    imported: list[Document] = []
    failed: list[ImportFailure] = []
    for upload in files:
        name = PurePath((upload.filename or "untitled").replace("\\", "/")).name or "untitled"
        kind = media_kind(name)
        if kind is not None:
            # Audio and video are streamed to disk; the transcript comes later.
            storage.mkdir(parents=True, exist_ok=True)
            path = storage / f"{uuid.uuid4().hex}{PurePath(name).suffix.lower()}"
            media_limit = settings.max_media_mb * 1024 * 1024
            with path.open("wb") as out:
                shutil.copyfileobj(upload.file, out, 1024 * 1024)
            size = path.stat().st_size
            if size > media_limit:
                path.unlink(missing_ok=True)
                failed.append(
                    ImportFailure(name=name, error=f"File is over {settings.max_media_mb} MB.")
                )
                continue
            document = Document(
                project_id=project_id,
                name=name,
                kind=kind,
                content="",
                size_bytes=size,
                storage_path=str(path),
            )
            session.add(document)
            imported.append(document)
            continue
        data = await upload.read(limit + 1)
        if len(data) > limit:
            failed.append(
                ImportFailure(name=name, error=f"File is over {settings.max_upload_mb} MB.")
            )
            continue
        try:
            extracted = extract(name, data)
        except (UnsupportedFileType, ImportError_) as exc:
            failed.append(ImportFailure(name=name, error=str(exc)))
            continue

        storage.mkdir(parents=True, exist_ok=True)
        path = storage / f"{uuid.uuid4().hex}{PurePath(name).suffix.lower()}"
        path.write_bytes(data)
        document = Document(
            project_id=project_id,
            name=name,
            kind=extracted.kind,
            content=extracted.text,
            size_bytes=len(data),
            storage_path=str(path),
        )
        session.add(document)
        imported.append(document)

    session.commit()
    if not imported and failed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=[f.model_dump() for f in failed],
        )
    return ImportResult(
        imported=[DocumentSummary.model_validate(d) for d in imported], failed=failed
    )


@router.get("/documents/{document_id}", response_model=DocumentOut)
def get_document(document_id: int, session: SessionDep) -> Document:
    return _document_or_404(session, document_id)


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(document_id: int, session: SessionDep) -> None:
    document = _document_or_404(session, document_id)
    path = Path(document.storage_path)
    session.delete(document)
    session.commit()
    path.unlink(missing_ok=True)
