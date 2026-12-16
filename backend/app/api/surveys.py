"""Survey import: preview a spreadsheet of responses, then import it."""

import json
import uuid
from pathlib import Path

from fastapi import APIRouter, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select

from app.api.cases import (
    ClassificationOut,
    _add_attribute,
    _classification_out,
    _project_or_404,
)
from app.api.deps import SessionDep, SettingsDep
from app.attributes import AttributeError_, infer_type, normalize_value, read_table
from app.models import AttributeValue, Case, CaseReference, Classification, Document
from app.surveys import _text, answers_document, check_roles, suggest_columns

router = APIRouter(tags=["surveys"])


class ColumnOut(BaseModel):
    index: int
    name: str
    role: str
    type: str
    filled: int
    samples: list[str]


class PreviewOut(BaseModel):
    rows: int
    columns: list[ColumnOut]


async def _read(file: UploadFile, settings) -> tuple[list[str], list[list[object]]]:
    limit = settings.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status_code=413, detail=f"File is over {settings.max_upload_mb} MB.")
    try:
        return read_table(file.filename or "", data)
    except AttributeError_ as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.post("/projects/{project_id}/surveys/preview", response_model=PreviewOut)
async def preview_survey(
    project_id: int, file: UploadFile, session: SessionDep, settings: SettingsDep
) -> PreviewOut:
    """Read a CSV or Excel file of responses and suggest a role for each column."""
    _project_or_404(session, project_id)
    header, rows = await _read(file, settings)
    return PreviewOut(
        rows=len(rows),
        columns=[ColumnOut(**vars(c)) for c in suggest_columns(header, rows)],
    )


class SurveyConfig(BaseModel):
    classification: str = Field(default="Survey respondent", min_length=1, max_length=200)
    case_prefix: str = Field(default="", max_length=50)
    # column index (as in the preview) -> "id" | "attribute" | "open" | "ignore"
    roles: dict[int, str]


class SurveyDocument(BaseModel):
    id: int
    name: str
    answers: int


class SurveyImportOut(BaseModel):
    classification: ClassificationOut
    cases_created: int
    cases_updated: int
    documents: list[SurveyDocument]
    errors: list[str]


@router.post("/projects/{project_id}/surveys/import", response_model=SurveyImportOut)
async def import_survey(
    project_id: int,
    file: UploadFile,
    session: SessionDep,
    settings: SettingsDep,
    config: str = Form(),
) -> SurveyImportOut:
    """Import survey responses: respondents become cases with attribute values, and
    each open question becomes a file whose answers are coded at the respondents."""
    _project_or_404(session, project_id)
    try:
        cfg = SurveyConfig.model_validate(json.loads(config))
    except (ValueError, ValidationError):
        raise HTTPException(status_code=422, detail="The import settings are not valid.") from None
    header, rows = await _read(file, settings)
    try:
        id_column = check_roles(header, cfg.roles)
    except AttributeError_ as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None

    errors: list[str] = []
    names: list[str] = []
    seen: set[str] = set()
    for line, row in enumerate(rows, start=2):
        raw = _text(row[id_column])
        name = (cfg.case_prefix + raw).strip()[:200] if raw else ""
        if not raw:
            errors.append(f"Row {line}: no respondent id; row skipped")
        elif name.lower() in seen:
            errors.append(f"Row {line}: respondent {name} appears again; row skipped")
            name = ""
        else:
            seen.add(name.lower())
        names.append(name)

    # Classification and attributes for the closed questions.
    k_name = cfg.classification.strip()
    k = session.scalar(
        select(Classification).where(
            Classification.project_id == project_id,
            func.lower(Classification.name) == k_name.lower(),
        )
    )
    if k is None:
        k = Classification(project_id=project_id, name=k_name)
        session.add(k)
        session.flush()
    by_name = {a.name.lower(): a for a in k.attributes}
    attributes = []
    for index in sorted(i for i, r in cfg.roles.items() if r == "attribute"):
        name = header[index] or f"Column {index + 1}"
        attr = by_name.get(name.lower())
        if attr is None:
            attr = _add_attribute(session, k, name[:200], infer_type([r[index] for r in rows]))
            by_name[name.lower()] = attr
        attributes.append((index, attr))

    # Cases.
    cases = {
        c.name.lower(): c
        for c in session.scalars(select(Case).where(Case.project_id == project_id))
    }
    created = updated = 0
    for line, (name, row) in enumerate(zip(names, rows, strict=True), start=2):
        if not name:
            continue
        case = cases.get(name.lower())
        if case is None:
            case = Case(project_id=project_id, name=name, classification_id=k.id)
            session.add(case)
            cases[name.lower()] = case
            created += 1
        else:
            if case.classification_id != k.id:
                case.values.clear()
                case.classification_id = k.id
            updated += 1
        current = {v.attribute_id: v for v in case.values}
        for index, attr in attributes:
            try:
                value = normalize_value(row[index], attr.type)
            except AttributeError_ as exc:
                errors.append(f"Row {line}, {attr.name}: {exc}")
                continue
            if value == "":
                continue
            if attr.id in current:
                current[attr.id].value = value
            else:
                case.values.append(AttributeValue(attribute_id=attr.id, value=value))
        session.flush()

    # One file per open question, each answer coded at its respondent. Respondents are
    # not linked to the whole file, which would put every answer in their case scope.
    storage = Path(settings.storage_dir) / str(project_id)
    documents: list[SurveyDocument] = []
    for index in sorted(i for i, r in cfg.roles.items() if r == "open"):
        text, answers = answers_document(rows, names, index)
        if not answers:
            errors.append(f"{header[index]}: no answers; no file created")
            continue
        storage.mkdir(parents=True, exist_ok=True)
        path = storage / f"{uuid.uuid4().hex}.txt"
        path.write_text(text, encoding="utf-8")
        document = Document(
            project_id=project_id,
            name=(header[index] or f"Column {index + 1}")[:255],
            kind="txt",
            content=text,
            size_bytes=len(text.encode("utf-8")),
            storage_path=str(path),
        )
        session.add(document)
        session.flush()
        for answer in answers:
            case = cases[answer.case_name.lower()]
            session.add(
                CaseReference(
                    case_id=case.id, document_id=document.id, start=answer.start, end=answer.end
                )
            )
        documents.append(SurveyDocument(id=document.id, name=document.name, answers=len(answers)))

    session.commit()
    return SurveyImportOut(
        classification=_classification_out(session, k),
        cases_created=created,
        cases_updated=updated,
        documents=documents,
        errors=errors,
    )
