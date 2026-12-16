"""Build codebook, coding and case reports as CSV or Word documents."""

import csv
import io
import re
from dataclasses import dataclass
from datetime import UTC, datetime

from docx import Document as DocxDocument
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import AIEvent, Case, Classification, Code, CodedReference, Document, Project

DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
CSV_TYPE = "text/csv; charset=utf-8"


@dataclass
class CodeRow:
    code: Code
    depth: int
    path: str
    references: int
    files: int


def safe_filename(name: str) -> str:
    """A file name made from a project name, safe on every operating system."""
    cleaned = re.sub(r"[^\w\- ]+", "", name, flags=re.UNICODE).strip().replace(" ", "-")
    return cleaned[:60] or "project"


def codebook_rows(session: Session, project_id: int) -> list[CodeRow]:
    """Codes depth-first in name order, with paths and coding counts."""
    codes = list(
        session.scalars(
            select(Code)
            .where(Code.project_id == project_id)
            .options(selectinload(Code.references), selectinload(Code.memo))
            .order_by(Code.name)
        )
    )
    children: dict[int | None, list[Code]] = {}
    for code in codes:
        children.setdefault(code.parent_id, []).append(code)
    rows: list[CodeRow] = []

    def walk(parent_id: int | None, depth: int, prefix: str) -> None:
        for code in children.get(parent_id, []):
            path = f"{prefix} / {code.name}" if prefix else code.name
            rows.append(
                CodeRow(
                    code=code,
                    depth=depth,
                    path=path,
                    references=len(code.references),
                    files=len({r.document_id for r in code.references}),
                )
            )
            walk(code.id, depth + 1, path)

    walk(None, 0, "")
    return rows


def _csv(header: list[str], rows: list[list]) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    writer.writerows(rows)
    # A byte order mark lets Excel open UTF-8 text correctly.
    return out.getvalue().encode("utf-8-sig")


def codebook_csv(session: Session, project_id: int) -> bytes:
    return _csv(
        ["Code", "Path", "Level", "Description", "Colour", "Coded passages", "Files", "Memo"],
        [
            [
                r.code.name,
                r.path,
                r.depth + 1,
                r.code.description,
                r.code.color,
                r.references,
                r.files,
                r.code.memo.body if r.code.memo else "",
            ]
            for r in codebook_rows(session, project_id)
        ],
    )


def _new_docx(title: str, project: Project):
    doc = DocxDocument()
    doc.core_properties.title = title
    doc.add_heading(title, level=0)
    meta = doc.add_paragraph()
    run = meta.add_run(
        f"Project: {project.name} · Created {datetime.now(UTC).strftime('%d %B %Y')} with AQAS"
    )
    run.font.size = Pt(9)
    run.font.color.rgb = RGBColor(0x5B, 0x65, 0x73)
    return doc


def _bytes(doc) -> bytes:
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def codebook_docx(session: Session, project: Project) -> bytes:
    rows = codebook_rows(session, project.id)
    doc = _new_docx("Codebook", project)
    file_count = len(
        session.scalars(select(Document.id).where(Document.project_id == project.id)).all()
    )
    doc.add_paragraph(
        f"{len(rows)} codes · {sum(r.references for r in rows)} coded passages · {file_count} files"
    )
    table = doc.add_table(rows=1, cols=4)
    table.style = "Light Grid Accent 1"
    for cell, text in zip(
        table.rows[0].cells, ["Code", "Description", "Passages", "Files"], strict=True
    ):
        cell.text = text
    for r in rows:
        cells = table.add_row().cells
        cells[0].text = "    " * r.depth + r.code.name
        cells[1].text = r.code.description
        cells[2].text = str(r.references)
        cells[3].text = str(r.files)
        for cell in cells[2:]:
            cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
    memos = [r for r in rows if r.code.memo and r.code.memo.body.strip()]
    if memos:
        doc.add_heading("Code memos", level=1)
        for r in memos:
            doc.add_heading(r.path, level=2)
            doc.add_paragraph(r.code.memo.body)
    return _bytes(doc)


@dataclass
class Passage:
    code_row: CodeRow
    document: Document
    reference: CodedReference

    @property
    def text(self) -> str:
        return self.document.content[self.reference.start : self.reference.end]


def coding_passages(
    session: Session, project_id: int, code_ids: list[int] | None
) -> tuple[list[CodeRow], list[Passage]]:
    """Codes to report (codebook order) and their passages, by file name then position."""
    rows = codebook_rows(session, project_id)
    if code_ids is not None:
        wanted = set(code_ids)
        rows = [r for r in rows if r.code.id in wanted]
    docs = {
        d.id: d for d in session.scalars(select(Document).where(Document.project_id == project_id))
    }
    passages = []
    for row in rows:
        refs = sorted(
            row.code.references,
            key=lambda r: (docs[r.document_id].name.casefold(), r.start, r.created_by),
        )
        passages.extend(Passage(row, docs[r.document_id], r) for r in refs)
    return rows, passages


def coding_csv(session: Session, project_id: int, code_ids: list[int] | None) -> bytes:
    _, passages = coding_passages(session, project_id, code_ids)
    return _csv(
        ["Code", "Path", "File", "Coder", "Start", "End", "Text"],
        [
            [
                p.code_row.code.name,
                p.code_row.path,
                p.document.name,
                p.reference.created_by,
                p.reference.start,
                p.reference.end,
                p.text,
            ]
            for p in passages
        ],
    )


def coding_docx(session: Session, project: Project, code_ids: list[int] | None) -> bytes:
    rows, passages = coding_passages(session, project.id, code_ids)
    doc = _new_docx("Coding report", project)
    by_code: dict[int, list[Passage]] = {}
    for p in passages:
        by_code.setdefault(p.code_row.code.id, []).append(p)
    for row in rows:
        doc.add_heading(row.path, level=1)
        if row.code.description:
            doc.add_paragraph(row.code.description).runs[0].italic = True
        items = by_code.get(row.code.id, [])
        if not items:
            doc.add_paragraph("No coded passages.")
            continue
        by_file: dict[str, list[Passage]] = {}
        for p in items:
            by_file.setdefault(p.document.name, []).append(p)
        for name, file_items in by_file.items():
            n = len(file_items)
            doc.add_heading(f"{name} · {n} {'passage' if n == 1 else 'passages'}", level=2)
            for p in file_items:
                doc.add_paragraph(p.text, style="Quote")
                note = doc.add_paragraph()
                coder = (
                    ""
                    if p.reference.created_by == "human"
                    else f"Coded by {p.reference.created_by} · "
                )
                run = note.add_run(f"{coder}characters {p.reference.start}–{p.reference.end}")
                run.font.size = Pt(8)
                run.font.color.rgb = RGBColor(0x5B, 0x65, 0x73)
    return _bytes(doc)


def cases_csv(session: Session, project_id: int) -> bytes:
    """One row per case with its classification, attribute values and linked files."""
    classifications = list(
        session.scalars(
            select(Classification)
            .where(Classification.project_id == project_id)
            .order_by(Classification.name)
        )
    )
    attributes = [
        (k, a) for k in classifications for a in sorted(k.attributes, key=lambda a: a.position)
    ]
    names = [a.name for _, a in attributes]
    header = ["Case", "Classification"]
    header += [f"{k.name}: {a.name}" if names.count(a.name) > 1 else a.name for k, a in attributes]
    header += ["Files", "Coded passages", "Description"]
    cases = session.scalars(
        select(Case)
        .where(Case.project_id == project_id)
        .options(
            selectinload(Case.values),
            selectinload(Case.documents),
            selectinload(Case.references),
            selectinload(Case.classification),
        )
        .order_by(Case.name)
    )
    rows = []
    for case in cases:
        values = {v.attribute_id: v.value for v in case.values}
        rows.append(
            [case.name, case.classification.name if case.classification else ""]
            + [values.get(a.id, "") for _, a in attributes]
            + ["; ".join(d.name for d in case.documents), len(case.references), case.description]
        )
    return _csv(header, rows)


AI_ACTIONS = {
    "summary": "Summary",
    "suggest_coding": "Suggested coding",
    "sentiment": "Rated sentiment",
    "accept": "Accepted suggestion",
    "reject": "Rejected suggestion",
    "codebook_review": "Codebook review",
    "codebook_change": "Applied codebook change",
}


def ai_audit_csv(session: Session, project_id: int) -> bytes:
    """Every AI action in the project, oldest first."""
    events = session.scalars(
        select(AIEvent).where(AIEvent.project_id == project_id).order_by(AIEvent.id)
    )
    rows = [
        [
            e.created_at.isoformat(timespec="seconds"),
            AI_ACTIONS.get(e.action, e.action),
            e.document_name,
            e.detail,
            e.model,
        ]
        for e in events
    ]
    return _csv(["Time (UTC)", "Action", "File", "Detail", "Model"], rows)
