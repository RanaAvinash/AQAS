from pathlib import PurePath

from fastapi import APIRouter, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import SessionDep
from app.attributes import AttributeError_, infer_type, normalize_value, read_table
from app.models import (
    ATTRIBUTE_TYPES,
    Attribute,
    AttributeValue,
    Case,
    Classification,
    Document,
    Project,
)

router = APIRouter(tags=["cases"])

# ---------- schemas ----------


class AttributeIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    type: str = "text"


class AttributeUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)


class AttributeOut(BaseModel):
    id: int
    name: str
    type: str


class ClassificationIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    attributes: list[AttributeIn] = []


class ClassificationUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class ClassificationOut(BaseModel):
    id: int
    name: str
    attributes: list[AttributeOut]
    case_count: int = 0


class CaseIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    classification_id: int | None = None
    document_ids: list[int] = []


class CaseUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    classification_id: int | None = None
    unclassify: bool = False


class CaseOut(BaseModel):
    id: int
    name: str
    description: str
    classification_id: int | None
    # attribute id (as a string key) -> stored value
    values: dict[str, str]
    document_ids: list[int]
    # Passages coded at this case (see /cases/{id}/references).
    passage_count: int = 0


class FromDocuments(BaseModel):
    document_ids: list[int] = Field(min_length=1)
    classification_id: int | None = None


class ImportSummary(BaseModel):
    classification: ClassificationOut
    cases_created: int
    cases_updated: int
    attributes_created: list[str]
    errors: list[str]


# ---------- helpers ----------


def _project_or_404(session: Session, project_id: int) -> Project:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _get_or_404(session: Session, model, id_: int, label: str):
    obj = session.get(model, id_)
    if obj is None:
        raise HTTPException(status_code=404, detail=f"{label} not found")
    return obj


def _check_type(type_: str) -> None:
    if type_ not in ATTRIBUTE_TYPES:
        raise HTTPException(
            status_code=422, detail=f"Attribute type must be one of: {', '.join(ATTRIBUTE_TYPES)}"
        )


def _conflict(what: str, name: str) -> HTTPException:
    return HTTPException(status_code=409, detail=f'{what} named "{name}" already exists')


def _classification_out(session: Session, c: Classification) -> ClassificationOut:
    count = session.scalar(select(func.count(Case.id)).where(Case.classification_id == c.id))
    return ClassificationOut(
        id=c.id,
        name=c.name,
        attributes=[AttributeOut(id=a.id, name=a.name, type=a.type) for a in c.attributes],
        case_count=count or 0,
    )


def _case_out(case: Case) -> CaseOut:
    return CaseOut(
        id=case.id,
        name=case.name,
        description=case.description,
        classification_id=case.classification_id,
        values={str(v.attribute_id): v.value for v in case.values},
        document_ids=[d.id for d in case.documents],
        passage_count=len(case.references),
    )


def _classification_in_project(session: Session, project_id: int, id_: int) -> Classification:
    c = session.get(Classification, id_)
    if c is None or c.project_id != project_id:
        raise HTTPException(status_code=422, detail="Classification not found in this project")
    return c


def _documents_in_project(session: Session, project_id: int, ids: list[int]) -> list[Document]:
    docs = list(session.scalars(select(Document).where(Document.id.in_(ids))))
    if len(docs) != len(set(ids)) or any(d.project_id != project_id for d in docs):
        raise HTTPException(status_code=422, detail="File not found in this project")
    return docs


def _name_taken(session: Session, model, project_id: int, name: str, exclude: int | None) -> bool:
    found = session.scalar(
        select(model.id).where(
            model.project_id == project_id, func.lower(model.name) == name.lower()
        )
    )
    return found is not None and found != exclude


def _add_attribute(session: Session, c: Classification, name: str, type_: str) -> Attribute:
    _check_type(type_)
    if any(a.name.lower() == name.lower() for a in c.attributes):
        raise _conflict("An attribute", name)
    attr = Attribute(name=name, type=type_, position=len(c.attributes))
    c.attributes.append(attr)
    session.flush()
    return attr


# ---------- classifications and attributes ----------


@router.get("/projects/{project_id}/classifications", response_model=list[ClassificationOut])
def list_classifications(project_id: int, session: SessionDep) -> list[ClassificationOut]:
    _project_or_404(session, project_id)
    query = select(Classification).where(Classification.project_id == project_id)
    return [_classification_out(session, c) for c in session.scalars(query.order_by("name"))]


@router.post(
    "/projects/{project_id}/classifications",
    response_model=ClassificationOut,
    status_code=status.HTTP_201_CREATED,
)
def create_classification(
    project_id: int, body: ClassificationIn, session: SessionDep
) -> ClassificationOut:
    _project_or_404(session, project_id)
    name = body.name.strip()
    if _name_taken(session, Classification, project_id, name, None):
        raise _conflict("A classification", name)
    c = Classification(project_id=project_id, name=name)
    session.add(c)
    session.flush()
    for a in body.attributes:
        _add_attribute(session, c, a.name.strip(), a.type)
    session.commit()
    return _classification_out(session, c)


@router.patch("/classifications/{classification_id}", response_model=ClassificationOut)
def rename_classification(
    classification_id: int, body: ClassificationUpdate, session: SessionDep
) -> ClassificationOut:
    c = _get_or_404(session, Classification, classification_id, "Classification")
    name = body.name.strip()
    if _name_taken(session, Classification, c.project_id, name, c.id):
        raise _conflict("A classification", name)
    c.name = name
    session.commit()
    return _classification_out(session, c)


@router.delete("/classifications/{classification_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_classification(classification_id: int, session: SessionDep) -> None:
    """Delete a classification and its attribute values; its cases become unclassified."""
    session.delete(_get_or_404(session, Classification, classification_id, "Classification"))
    session.commit()


@router.post(
    "/classifications/{classification_id}/attributes",
    response_model=AttributeOut,
    status_code=status.HTTP_201_CREATED,
)
def create_attribute(
    classification_id: int, body: AttributeIn, session: SessionDep
) -> AttributeOut:
    c = _get_or_404(session, Classification, classification_id, "Classification")
    attr = _add_attribute(session, c, body.name.strip(), body.type)
    session.commit()
    return AttributeOut(id=attr.id, name=attr.name, type=attr.type)


@router.patch("/attributes/{attribute_id}", response_model=AttributeOut)
def rename_attribute(attribute_id: int, body: AttributeUpdate, session: SessionDep) -> AttributeOut:
    attr = _get_or_404(session, Attribute, attribute_id, "Attribute")
    if body.name is not None:
        name = body.name.strip()
        siblings = attr.classification.attributes
        if any(a.id != attr.id and a.name.lower() == name.lower() for a in siblings):
            raise _conflict("An attribute", name)
        attr.name = name
    session.commit()
    return AttributeOut(id=attr.id, name=attr.name, type=attr.type)


@router.delete("/attributes/{attribute_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_attribute(attribute_id: int, session: SessionDep) -> None:
    session.delete(_get_or_404(session, Attribute, attribute_id, "Attribute"))
    session.commit()


# ---------- cases ----------


def _cases_query(project_id: int):
    return (
        select(Case)
        .where(Case.project_id == project_id)
        .options(
            selectinload(Case.values),
            selectinload(Case.documents),
            selectinload(Case.references),
        )
        .order_by(Case.name)
    )


@router.get("/projects/{project_id}/cases", response_model=list[CaseOut])
def list_cases(project_id: int, session: SessionDep) -> list[CaseOut]:
    _project_or_404(session, project_id)
    return [_case_out(c) for c in session.scalars(_cases_query(project_id))]


@router.post(
    "/projects/{project_id}/cases", response_model=CaseOut, status_code=status.HTTP_201_CREATED
)
def create_case(project_id: int, body: CaseIn, session: SessionDep) -> CaseOut:
    _project_or_404(session, project_id)
    name = body.name.strip()
    if _name_taken(session, Case, project_id, name, None):
        raise _conflict("A case", name)
    if body.classification_id is not None:
        _classification_in_project(session, project_id, body.classification_id)
    case = Case(
        project_id=project_id,
        name=name,
        description=body.description,
        classification_id=body.classification_id,
        documents=_documents_in_project(session, project_id, body.document_ids),
    )
    session.add(case)
    session.commit()
    return _case_out(case)


@router.post(
    "/projects/{project_id}/cases/from-documents",
    response_model=list[CaseOut],
    status_code=status.HTTP_201_CREATED,
)
def cases_from_documents(
    project_id: int, body: FromDocuments, session: SessionDep
) -> list[CaseOut]:
    """Create one case per file, named after the file, skipping files already in a case
    of that name."""
    _project_or_404(session, project_id)
    if body.classification_id is not None:
        _classification_in_project(session, project_id, body.classification_id)
    created = []
    for doc in _documents_in_project(session, project_id, body.document_ids):
        name = PurePath(doc.name).stem or doc.name
        existing = session.scalar(
            select(Case).where(Case.project_id == project_id, func.lower(Case.name) == name.lower())
        )
        if existing is not None:
            if doc not in existing.documents:
                existing.documents.append(doc)
            continue
        case = Case(
            project_id=project_id,
            name=name,
            classification_id=body.classification_id,
            documents=[doc],
        )
        session.add(case)
        created.append(case)
    session.commit()
    return [_case_out(c) for c in created]


@router.patch("/cases/{case_id}", response_model=CaseOut)
def update_case(case_id: int, body: CaseUpdate, session: SessionDep) -> CaseOut:
    case = _get_or_404(session, Case, case_id, "Case")
    if body.name is not None:
        name = body.name.strip()
        if _name_taken(session, Case, case.project_id, name, case.id):
            raise _conflict("A case", name)
        case.name = name
    if body.description is not None:
        case.description = body.description
    new_classification = case.classification_id
    if body.unclassify:
        new_classification = None
    elif body.classification_id is not None:
        _classification_in_project(session, case.project_id, body.classification_id)
        new_classification = body.classification_id
    if new_classification != case.classification_id:
        # Values belong to the old classification's attributes, so they go.
        case.values.clear()
        case.classification_id = new_classification
    session.commit()
    session.refresh(case)
    return _case_out(case)


@router.put("/cases/{case_id}/values", response_model=CaseOut)
def set_values(case_id: int, values: dict[int, str | None], session: SessionDep) -> CaseOut:
    """Set attribute values by attribute id. An empty value clears it."""
    case = _get_or_404(session, Case, case_id, "Case")
    if case.classification is None:
        raise HTTPException(status_code=422, detail="Classify the case before setting values")
    attrs = {a.id: a for a in case.classification.attributes}
    current = {v.attribute_id: v for v in case.values}
    for attr_id, raw in values.items():
        attr = attrs.get(attr_id)
        if attr is None:
            raise HTTPException(
                status_code=422, detail="Attribute not in the case's classification"
            )
        try:
            value = normalize_value(raw, attr.type)
        except AttributeError_ as exc:
            raise HTTPException(status_code=422, detail=f"{attr.name}: {exc}") from None
        if value == "":
            if attr_id in current:
                case.values.remove(current[attr_id])
        elif attr_id in current:
            current[attr_id].value = value
        else:
            case.values.append(AttributeValue(attribute_id=attr_id, value=value))
    session.commit()
    session.refresh(case)
    return _case_out(case)


@router.put("/cases/{case_id}/documents", response_model=CaseOut)
def set_case_documents(case_id: int, document_ids: list[int], session: SessionDep) -> CaseOut:
    case = _get_or_404(session, Case, case_id, "Case")
    case.documents = _documents_in_project(session, case.project_id, document_ids)
    session.commit()
    return _case_out(case)


@router.delete("/cases/{case_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_case(case_id: int, session: SessionDep) -> None:
    """Delete a case. Its files stay in the project."""
    session.delete(_get_or_404(session, Case, case_id, "Case"))
    session.commit()


# ---------- spreadsheet import ----------


@router.post("/projects/{project_id}/cases/import", response_model=ImportSummary)
async def import_cases(
    project_id: int,
    file: UploadFile,
    session: SessionDep,
    classification_name: str = Form(min_length=1, max_length=200),
) -> ImportSummary:
    """Import cases and attribute values from a CSV or XLSX sheet.

    The first column holds case names; every other column is an attribute.
    Missing cases and attributes are created; existing values are overwritten,
    and empty cells leave values unchanged.
    """
    _project_or_404(session, project_id)
    try:
        header, rows = read_table(file.filename or "", await file.read())
    except AttributeError_ as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None

    name = classification_name.strip()
    c = session.scalar(
        select(Classification).where(
            Classification.project_id == project_id,
            func.lower(Classification.name) == name.lower(),
        )
    )
    if c is None:
        c = Classification(project_id=project_id, name=name)
        session.add(c)
        session.flush()

    attributes: list[Attribute | None] = []
    created_attrs: list[str] = []
    by_name = {a.name.lower(): a for a in c.attributes}
    for col, attr_name in enumerate(header[1:], start=1):
        if not attr_name:
            attributes.append(None)
            continue
        attr = by_name.get(attr_name.lower())
        if attr is None:
            attr = _add_attribute(session, c, attr_name, infer_type([r[col] for r in rows]))
            by_name[attr_name.lower()] = attr
            created_attrs.append(attr_name)
        attributes.append(attr)

    errors: list[str] = []
    created = updated = 0
    cases = {
        case.name.lower(): case
        for case in session.scalars(select(Case).where(Case.project_id == project_id))
    }
    for line, row in enumerate(rows, start=2):
        case_name = str(row[0]).strip() if row[0] is not None else ""
        if not case_name:
            errors.append(f"Row {line}: no case name")
            continue
        case = cases.get(case_name.lower())
        if case is None:
            case = Case(project_id=project_id, name=case_name, classification_id=c.id)
            session.add(case)
            cases[case_name.lower()] = case
            created += 1
        else:
            if case.classification_id != c.id:
                case.values.clear()
                case.classification_id = c.id
            updated += 1
        current = {v.attribute_id: v for v in case.values}
        for attr, raw in zip(attributes, row[1:], strict=True):
            if attr is None:
                continue
            try:
                value = normalize_value(raw, attr.type)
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
    session.commit()
    return ImportSummary(
        classification=_classification_out(session, c),
        cases_created=created,
        cases_updated=updated,
        attributes_created=created_attrs,
        errors=errors,
    )
