"""Exchange projects with other QDA software in the REFI-QDA project format (.qdpx).

A .qdpx file is a zip holding ``project.qde`` (XML in the ``urn:QDA-XML:project:1.0``
namespace) and a ``sources/`` folder with each text source as UTF-8 plain text.
Positions in the XML are character (code point) offsets into that plain text, the
same as AQAS uses.

What maps across:

=====================  ==========================================================
AQAS                   REFI-QDA
=====================  ==========================================================
Files (their text)     TextSource with ``plainTextPath="internal://<guid>.txt"``
Codes and hierarchy    CodeBook / Code (nested), description and colour
Coded passages         PlainTextSelection + Coding, with the coder as a User
Cases                  Case, with SourceRef (linked files) and SelectionRef
Attributes             Variable + VariableValue; the classification is kept in
                       the variable's Description as ``Classification: <name>``
Memos                  Note, referenced from the code, file or project
Annotations            Note referenced from a PlainTextSelection
Sets                   Set with MemberSource / MemberCode
See-also links         Link between selections or sources
=====================  ==========================================================

Not exchanged: AI summaries and suggestions, PDF page layout (only the text is
kept), pictures, audio and video. Import reports what it skipped.
"""

import bisect
import io
import re
import uuid
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree as ET

from defusedxml import ElementTree as SafeET
from defusedxml.common import DefusedXmlException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.attributes import AttributeError_, normalize_value
from app.coding import merge_spans
from app.models import (
    Annotation,
    Attribute,
    AttributeValue,
    Case,
    CaseReference,
    Classification,
    Code,
    CodedReference,
    Document,
    ItemSet,
    Memo,
    Project,
    SeeAlsoLink,
    SetMember,
)

NS = "urn:QDA-XML:project:1.0"
Q = f"{{{NS}}}"
ORIGIN = "AQAS"
MEDIA_TYPE = "application/zip"
CLASSIFICATION_PREFIX = "Classification: "
DEFAULT_CLASSIFICATION = "Imported attributes"
DEFAULT_CODER = "human"

# Guards against hostile or broken archives.
MAX_MEMBERS = 20_000
MAX_UNCOMPRESSED = 500 * 1024 * 1024

TYPE_TO_REFI = {"text": "Text", "number": "Float", "date": "Date"}
REFI_TO_TYPE = {
    "Text": "text",
    "Boolean": "text",
    "Integer": "number",
    "Float": "number",
    "Date": "date",
    "DateTime": "date",
}
VALUE_ELEMENT = {"text": "TextValue", "number": "FloatValue", "date": "DateValue"}


class QdpxError(ValueError):
    """The file cannot be imported; the message is shown to the user."""


def _guid() -> str:
    return str(uuid.uuid4())


def _when(value: datetime | None) -> str:
    value = value or datetime.now(UTC)
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _excerpt(text: str, limit: int = 60) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


# ---------------------------------------------------------------- export


def export_qdpx(session: Session, project: Project) -> bytes:
    """Build a .qdpx archive of the whole project."""
    pid = project.id
    documents = list(
        session.scalars(select(Document).where(Document.project_id == pid).order_by(Document.id))
    )
    codes = list(session.scalars(select(Code).where(Code.project_id == pid).order_by(Code.id)))
    cases = list(session.scalars(select(Case).where(Case.project_id == pid).order_by(Case.name)))
    memos = list(session.scalars(select(Memo).where(Memo.project_id == pid).order_by(Memo.id)))
    classifications = list(
        session.scalars(
            select(Classification)
            .where(Classification.project_id == pid)
            .order_by(Classification.name)
        )
    )
    sets = list(
        session.scalars(select(ItemSet).where(ItemSet.project_id == pid).order_by(ItemSet.name))
    )
    doc_ids = [d.id for d in documents]
    refs = list(
        session.scalars(
            select(CodedReference)
            .where(CodedReference.document_id.in_(doc_ids))
            .order_by(CodedReference.document_id, CodedReference.start, CodedReference.id)
        )
    )
    case_refs = list(
        session.scalars(select(CaseReference).where(CaseReference.document_id.in_(doc_ids)))
    )
    annotations = list(
        session.scalars(
            select(Annotation).where(Annotation.document_id.in_(doc_ids)).order_by(Annotation.id)
        )
    )
    links = list(
        session.scalars(
            select(SeeAlsoLink).where(SeeAlsoLink.document_id.in_(doc_ids)).order_by(SeeAlsoLink.id)
        )
    )

    source_guid = {d.id: _guid() for d in documents}
    code_guid = {c.id: _guid() for c in codes}
    coders = sorted({r.created_by for r in refs} | {DEFAULT_CODER})
    user_guid = {name: _guid() for name in coders}

    # One selection per distinct span of a file, shared by coding, cases, notes and links.
    selections: dict[tuple[int, int, int], str] = {}

    def selection(document_id: int, start: int, end: int) -> str:
        return selections.setdefault((document_id, start, end), _guid())

    codings: dict[tuple[int, int, int], list[CodedReference]] = defaultdict(list)
    for r in refs:
        codings[(r.document_id, r.start, r.end)].append(r)
        selection(r.document_id, r.start, r.end)

    notes: list[tuple[str, str, str]] = []  # guid, name, text

    def note(name: str, text: str) -> str:
        guid = _guid()
        notes.append((guid, name, text))
        return guid

    selection_notes: dict[tuple[int, int, int], list[str]] = defaultdict(list)
    for a in annotations:
        key = (a.document_id, a.start, a.end)
        selection(*key)
        selection_notes[key].append(note("Annotation", a.body))
    for c in case_refs:
        selection(c.document_id, c.start, c.end)
    link_notes: dict[int, str] = {}
    for link in links:
        selection(link.document_id, link.start, link.end)
        if link.target_start is not None and link.target_end is not None:
            selection(link.target_document_id, link.target_start, link.target_end)
        if link.note:
            link_notes[link.id] = note("See also", link.note)

    memo_for_code = {}
    memo_for_document = {}
    project_notes = []
    for m in memos:
        guid = note(m.title, m.body)
        if m.code_id:
            memo_for_code[m.code_id] = guid
        elif m.document_id:
            memo_for_document[m.document_id] = guid
        else:
            # Standalone memos and case memos (REFI cases cannot hold notes).
            project_notes.append(guid)

    root = ET.Element(
        "Project",
        {
            "xmlns": NS,
            "name": project.name,
            "origin": ORIGIN,
            "creationDateTime": _when(project.created_at),
            "creatingUserGUID": user_guid[DEFAULT_CODER],
        },
    )

    users = ET.SubElement(root, "Users")
    for name in coders:
        ET.SubElement(users, "User", {"guid": user_guid[name], "name": name})

    if codes:
        by_parent: dict[int | None, list[Code]] = defaultdict(list)
        for c in codes:
            by_parent[c.parent_id].append(c)

        def add_codes(parent_el: ET.Element, parent_id: int | None) -> None:
            for c in sorted(by_parent[parent_id], key=lambda c: c.name.casefold()):
                el = ET.SubElement(
                    parent_el,
                    "Code",
                    {
                        "guid": code_guid[c.id],
                        "name": c.name,
                        "isCodable": "true",
                        "color": c.color.upper(),
                    },
                )
                if c.description:
                    ET.SubElement(el, "Description").text = c.description
                if c.id in memo_for_code:
                    ET.SubElement(el, "NoteRef", {"targetGUID": memo_for_code[c.id]})
                add_codes(el, c.id)

        add_codes(ET.SubElement(ET.SubElement(root, "CodeBook"), "Codes"), None)

    attributes = [(k, a) for k in classifications for a in k.attributes]
    variable_guid = {a.id: _guid() for _, a in attributes}
    if attributes:
        variables = ET.SubElement(root, "Variables")
        for k, a in attributes:
            el = ET.SubElement(
                variables,
                "Variable",
                {
                    "guid": variable_guid[a.id],
                    "name": a.name,
                    "typeOfVariable": TYPE_TO_REFI.get(a.type, "Text"),
                },
            )
            ET.SubElement(el, "Description").text = CLASSIFICATION_PREFIX + k.name

    if cases:
        cases_el = ET.SubElement(root, "Cases")
        for case in cases:
            el = ET.SubElement(cases_el, "Case", {"guid": _guid(), "name": case.name})
            if case.description:
                ET.SubElement(el, "Description").text = case.description
            for v in sorted(case.values, key=lambda v: v.attribute.position):
                if v.value == "" or v.attribute_id not in variable_guid:
                    continue
                value_el = ET.SubElement(el, "VariableValue")
                ET.SubElement(
                    value_el, "VariableRef", {"targetGUID": variable_guid[v.attribute_id]}
                )
                ET.SubElement(
                    value_el, VALUE_ELEMENT.get(v.attribute.type, "TextValue")
                ).text = v.value
            for d in case.documents:
                ET.SubElement(el, "SourceRef", {"targetGUID": source_guid[d.id]})
            for r in sorted(case.references, key=lambda r: (r.document_id, r.start)):
                key = (r.document_id, r.start, r.end)
                ET.SubElement(el, "SelectionRef", {"targetGUID": selections[key]})

    files: dict[str, bytes] = {}
    if documents:
        sources = ET.SubElement(root, "Sources")
        spans_by_doc: dict[int, list[tuple[int, int]]] = defaultdict(list)
        for doc_id, start, end in selections:
            spans_by_doc[doc_id].append((start, end))
        for d in documents:
            guid = source_guid[d.id]
            files[f"sources/{guid}.txt"] = d.content.encode("utf-8")
            el = ET.SubElement(
                sources,
                "TextSource",
                {
                    "guid": guid,
                    "name": d.name,
                    "plainTextPath": f"internal://{guid}.txt",
                    "creationDateTime": _when(d.created_at),
                },
            )
            for start, end in sorted(spans_by_doc[d.id]):
                key = (d.id, start, end)
                sel = ET.SubElement(
                    el,
                    "PlainTextSelection",
                    {
                        "guid": selections[key],
                        "name": _excerpt(d.content[start:end]),
                        "startPosition": str(start),
                        "endPosition": str(end),
                    },
                )
                for r in codings.get(key, []):
                    coding = ET.SubElement(
                        sel,
                        "Coding",
                        {"guid": _guid(), "creatingUser": user_guid[r.created_by]},
                    )
                    ET.SubElement(coding, "CodeRef", {"targetGUID": code_guid[r.code_id]})
                for note_guid in selection_notes.get(key, []):
                    ET.SubElement(sel, "NoteRef", {"targetGUID": note_guid})
            if d.id in memo_for_document:
                ET.SubElement(el, "NoteRef", {"targetGUID": memo_for_document[d.id]})

    if notes:
        notes_el = ET.SubElement(root, "Notes")
        for guid, name, text in notes:
            el = ET.SubElement(notes_el, "Note", {"guid": guid, "name": name})
            ET.SubElement(el, "PlainTextContent").text = text

    if links:
        links_el = ET.SubElement(root, "Links")
        for link in links:
            if link.target_start is not None and link.target_end is not None:
                target = selections[(link.target_document_id, link.target_start, link.target_end)]
            else:
                target = source_guid[link.target_document_id]
            el = ET.SubElement(
                links_el,
                "Link",
                {
                    "guid": _guid(),
                    "name": "See also",
                    "direction": "OneWay",
                    "originGUID": selections[(link.document_id, link.start, link.end)],
                    "targetGUID": target,
                },
            )
            if link.id in link_notes:
                ET.SubElement(el, "NoteRef", {"targetGUID": link_notes[link.id]})

    if sets:
        sets_el = ET.SubElement(root, "Sets")
        for s in sets:
            el = ET.SubElement(sets_el, "Set", {"guid": _guid(), "name": s.name})
            if s.description:
                ET.SubElement(el, "Description").text = s.description
            members = sorted(s.members, key=lambda m: m.id)
            for m in members:
                if m.code_id:
                    ET.SubElement(el, "MemberCode", {"targetGUID": code_guid[m.code_id]})
            for m in members:
                if m.document_id:
                    ET.SubElement(el, "MemberSource", {"targetGUID": source_guid[m.document_id]})

    if project.description:
        ET.SubElement(root, "Description").text = project.description
    for guid in project_notes:
        ET.SubElement(root, "NoteRef", {"targetGUID": guid})

    ET.indent(root)
    xml = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("project.qde", xml)
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


# ---------------------------------------------------------------- import


@dataclass
class ImportReport:
    project: Project
    counts: dict[str, int] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def _read_archive(data: bytes) -> tuple[bytes, dict[str, bytes]]:
    """Return the .qde XML and the other members (by name) of a .qdpx archive."""
    if not zipfile.is_zipfile(io.BytesIO(data)):
        # A bare .qde file: text must then be inline (PlainTextContent).
        return data, {}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        infos = [i for i in archive.infolist() if not i.is_dir()]
        if len(infos) > MAX_MEMBERS:
            raise QdpxError("The archive has too many files.")
        if sum(i.file_size for i in infos) > MAX_UNCOMPRESSED:
            raise QdpxError("The archive is too large once unpacked.")
        qde = [i for i in infos if i.filename.lower().endswith(".qde")]
        if not qde:
            raise QdpxError("No project.qde file was found in the archive.")
        main = min(qde, key=lambda i: (i.filename.count("/"), i.filename))
        members = {}
        for info in infos:
            if info is main or not info.filename.lower().startswith("sources/"):
                continue
            members[PurePosixPath(info.filename).name] = archive.read(info)
        return archive.read(main), members


class _Positions:
    """Maps offsets in text with CRLF line endings to offsets after normalising to LF."""

    def __init__(self, raw: str):
        self.removed = []  # raw offsets of each dropped "\r"
        index = raw.find("\r\n")
        while index >= 0:
            self.removed.append(index)
            index = raw.find("\r\n", index + 2)
        self.text = raw.replace("\r\n", "\n").replace("\r", "\n")

    def __call__(self, offset: int) -> int:
        return offset - bisect.bisect_left(self.removed, offset)


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16"):
        if encoding == "utf-16" and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
            continue
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def _unique(name: str, taken: set[str], limit: int = 200) -> str:
    name = (name.strip() or "Untitled")[:limit]
    candidate, n = name, 2
    while candidate.casefold() in taken:
        suffix = f" ({n})"
        candidate = name[: limit - len(suffix)] + suffix
        n += 1
    taken.add(candidate.casefold())
    return candidate


def _color(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip()
    if re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        return value.lower()
    if re.fullmatch(r"#[0-9a-fA-F]{3}", value):
        return "#" + "".join(ch * 2 for ch in value[1:]).lower()
    return None


def _int(value: str | None) -> int | None:
    try:
        return int(value) if value is not None else None
    except ValueError:
        return None


def _text(el: ET.Element | None, tag: str) -> str:
    if el is None:
        return ""
    child = el.find(Q + tag)
    return (child.text or "").strip() if child is not None else ""


def import_qdpx(
    session: Session, data: bytes, storage_dir: Path, palette: list[str]
) -> ImportReport:
    """Create a new project from a .qdpx (or bare .qde) file."""
    xml, members = _read_archive(data)
    try:
        root = SafeET.fromstring(xml)
    except (ET.ParseError, DefusedXmlException):
        raise QdpxError("project.qde is not valid XML.") from None
    if root.tag != Q + "Project":
        raise QdpxError("This is not a REFI-QDA project (no QDA-XML Project element).")

    project = Project(
        name=(root.get("name") or "Imported project").strip()[:200] or "Imported project",
        description=_text(root, "Description"),
    )
    session.add(project)
    session.flush()
    report = ImportReport(project=project)
    warnings = report.warnings
    counts: dict[str, int] = defaultdict(int)
    storage = storage_dir / str(project.id)

    users = {
        u.get("guid"): (u.get("name") or "").strip()[:32] or DEFAULT_CODER
        for u in root.iter(Q + "User")
    }

    def coder(guid: str | None) -> str:
        return users.get(guid, DEFAULT_CODER) if guid else DEFAULT_CODER

    # Notes first: other elements refer to them.
    notes: dict[str, tuple[str, str]] = {}
    used_notes: set[str] = set()
    notes_el = root.find(Q + "Notes")
    for n in notes_el.findall(Q + "Note") if notes_el is not None else []:
        body = _text(n, "PlainTextContent")
        path = n.get("plainTextPath")
        if not body and path and path.startswith("internal://"):
            raw = members.get(PurePosixPath(path[len("internal://") :]).name)
            body = _decode(raw).strip() if raw is not None else ""
        notes[n.get("guid", "")] = ((n.get("name") or "Note").strip()[:200] or "Note", body)

    def note_refs(el: ET.Element) -> list[str]:
        return [r.get("targetGUID", "") for r in el.findall(Q + "NoteRef") if r.get("targetGUID")]

    memo_titles: set[str] = set()

    def memo(guid: str, **link) -> None:
        if guid not in notes:
            return
        used_notes.add(guid)
        title, body = notes[guid]
        session.add(Memo(project_id=project.id, title=title, body=body, **link))
        counts["memos"] += 1
        memo_titles.add(title)

    # Codes.
    code_by_guid: dict[str, Code] = {}
    code_memos: list[tuple[Code, list[str]]] = []
    color_index = 0

    def add_code(el: ET.Element, parent: Code | None, siblings: set[str]) -> None:
        nonlocal color_index
        name = _unique(el.get("name") or "Code", siblings)
        color = _color(el.get("color"))
        if color is None:
            color = palette[color_index % len(palette)]
        color_index += 1
        code = Code(
            project_id=project.id,
            parent=parent,
            name=name,
            description=_text(el, "Description"),
            color=color,
        )
        session.add(code)
        counts["codes"] += 1
        if el.get("guid"):
            code_by_guid[el.get("guid")] = code
        code_memos.append((code, note_refs(el)))
        children: set[str] = set()
        for child in el.findall(Q + "Code"):
            add_code(child, code, children)

    codes_el = root.find(f"{Q}CodeBook/{Q}Codes")
    roots: set[str] = set()
    for el in codes_el.findall(Q + "Code") if codes_el is not None else []:
        add_code(el, None, roots)
    session.flush()
    for code, refs in code_memos:
        for i, guid in enumerate(refs):
            memo(guid, code_id=code.id if i == 0 else None)

    # Sources.
    source_by_guid: dict[str, Document] = {}
    # selection guid -> (document, start, end), in normalised offsets
    selection_by_guid: dict[str, tuple[Document, int, int]] = {}
    spans: dict[tuple[int, int, str], list[tuple[int, int]]] = defaultdict(list)
    names: set[str] = set()
    skipped: dict[str, int] = defaultdict(int)

    def source_text(el: ET.Element) -> str | None:
        inline = el.find(Q + "PlainTextContent")
        if inline is not None:
            return inline.text or ""
        path = el.get("plainTextPath") or ""
        if path.startswith("internal://"):
            raw = members.get(PurePosixPath(path[len("internal://") :]).name)
            if raw is not None:
                return _decode(raw)
        return None

    def add_source(el: ET.Element, text_el: ET.Element, kind: str) -> None:
        name = el.get("name") or "Untitled"
        raw = source_text(text_el)
        if raw is None:
            warnings.append(f'Skipped "{name}": its text was not in the file.')
            return
        positions = _Positions(raw)
        text = positions.text
        storage.mkdir(parents=True, exist_ok=True)
        path = storage / f"{uuid.uuid4().hex}.txt"
        path.write_text(text, encoding="utf-8")
        document = Document(
            project_id=project.id,
            name=_unique(name, names, 255),
            kind=kind,
            content=text,
            size_bytes=len(text.encode("utf-8")),
            storage_path=str(path),
        )
        session.add(document)
        session.flush()
        counts["files"] += 1
        if el.get("guid"):
            source_by_guid[el.get("guid")] = document
        for i, guid in enumerate(note_refs(el)):
            memo(guid, document_id=document.id if i == 0 else None)

        def code_span(coding_el: ET.Element, start: int, end: int) -> None:
            ref = coding_el.find(Q + "CodeRef")
            code = code_by_guid.get(ref.get("targetGUID")) if ref is not None else None
            if code is None:
                skipped["codings to unknown codes"] += 1
                return
            spans[(document.id, code.id, coder(coding_el.get("creatingUser")))].append((start, end))

        bad = 0
        for sel in text_el.findall(Q + "PlainTextSelection"):
            start = _int(sel.get("startPosition"))
            end = _int(sel.get("endPosition"))
            if start is None or end is None:
                bad += 1
                continue
            start, end = positions(min(start, end)), positions(max(start, end))
            if start < 0 or end > len(text) or start == end:
                bad += 1
                continue
            if sel.get("guid"):
                selection_by_guid[sel.get("guid")] = (document, start, end)
            for coding in sel.findall(Q + "Coding"):
                code_span(coding, start, end)
            for guid in note_refs(sel):
                if guid in notes:
                    used_notes.add(guid)
                    body = notes[guid][1] or notes[guid][0]
                    session.add(
                        Annotation(document_id=document.id, start=start, end=end, body=body)
                    )
                    counts["annotations"] += 1
        if bad:
            warnings.append(
                f'Skipped {bad} passage(s) in "{name}" with positions outside the text.'
            )
        # Coding of the whole source.
        for coding in el.findall(Q + "Coding") + (
            text_el.findall(Q + "Coding") if text_el is not el else []
        ):
            if text:
                code_span(coding, 0, len(text))

    def kind_of(name: str) -> str:
        suffix = PurePosixPath(name).suffix.lower().lstrip(".")
        return suffix if suffix in ("txt", "docx", "pdf") else "txt"

    sources_el = root.find(Q + "Sources")
    for el in list(sources_el) if sources_el is not None else []:
        tag = el.tag.removeprefix(Q)
        if tag == "TextSource":
            add_source(el, el, kind_of(el.get("name") or ""))
        elif tag == "PDFSource":
            representation = el.find(Q + "Representation")
            if representation is None:
                skipped["PDF files without a text version"] += 1
                continue
            add_source(el, representation, "pdf")
            if el.findall(Q + "PDFSelection"):
                skipped["PDF area selections"] += len(el.findall(Q + "PDFSelection"))
        else:
            skipped[
                {"PictureSource": "pictures", "AudioSource": "audio files"}.get(
                    tag, "video files" if tag == "VideoSource" else tag
                )
            ] += 1

    for (document_id, code_id, who), ranges in spans.items():
        for start, end in merge_spans(ranges):
            session.add(
                CodedReference(
                    code_id=code_id, document_id=document_id, start=start, end=end, created_by=who
                )
            )
            counts["coded passages"] += 1
    session.flush()

    # Variables -> classifications and attributes.
    variables: dict[str, Attribute] = {}
    classifications: dict[str, Classification] = {}
    vars_el = root.find(Q + "Variables")
    for el in vars_el.findall(Q + "Variable") if vars_el is not None else []:
        description = _text(el, "Description")
        group = (
            description[len(CLASSIFICATION_PREFIX) :].strip()
            if description.startswith(CLASSIFICATION_PREFIX)
            else ""
        ) or DEFAULT_CLASSIFICATION
        k = classifications.get(group.casefold())
        if k is None:
            k = Classification(project_id=project.id, name=group[:200])
            session.add(k)
            classifications[group.casefold()] = k
        taken = {a.name.casefold() for a in k.attributes}
        attr = Attribute(
            name=_unique(el.get("name") or "Attribute", taken),
            type=REFI_TO_TYPE.get(el.get("typeOfVariable") or "Text", "text"),
            position=len(k.attributes),
        )
        k.attributes.append(attr)
        variables[el.get("guid", "")] = attr
        counts["attributes"] += 1
    session.flush()

    # Cases.
    case_names: set[str] = set()
    cases_el = root.find(Q + "Cases")
    for el in cases_el.findall(Q + "Case") if cases_el is not None else []:
        case = Case(
            project_id=project.id,
            name=_unique(el.get("name") or f"Case {counts['cases'] + 1}", case_names),
            description=_text(el, "Description"),
        )
        session.add(case)
        counts["cases"] += 1
        for value_el in el.findall(Q + "VariableValue"):
            ref = value_el.find(Q + "VariableRef")
            attr = variables.get(ref.get("targetGUID")) if ref is not None else None
            if attr is None:
                continue
            if case.classification is None:
                case.classification = attr.classification
            if attr.classification is not case.classification:
                skipped["attribute values from a second classification"] += 1
                continue
            raw = next((c.text for c in value_el if c is not ref), None)
            try:
                value = normalize_value(raw, attr.type)
            except AttributeError_:
                value = (raw or "").strip()
                skipped[f"values that did not match the type of {attr.name}"] += 1
            if value:
                case.values.append(AttributeValue(attribute=attr, value=value))
        for ref in el.findall(Q + "SourceRef"):
            document = source_by_guid.get(ref.get("targetGUID"))
            if document is not None and document not in case.documents:
                case.documents.append(document)
        case_spans: dict[int, list[tuple[int, int]]] = defaultdict(list)
        for ref in el.findall(Q + "SelectionRef"):
            found = selection_by_guid.get(ref.get("targetGUID"))
            if found:
                case_spans[found[0].id].append((found[1], found[2]))
        # Some programs define a case by a code: everything coded there belongs to it.
        for ref in el.findall(Q + "CodeRef"):
            code = code_by_guid.get(ref.get("targetGUID"))
            if code is None or code.id is None:
                continue
            coded = select(CodedReference).where(CodedReference.code_id == code.id)
            for r in session.scalars(coded):
                case_spans[r.document_id].append((r.start, r.end))
        session.flush()
        for document_id, ranges in case_spans.items():
            for start, end in merge_spans(ranges):
                session.add(
                    CaseReference(case_id=case.id, document_id=document_id, start=start, end=end)
                )

    # Sets.
    set_names: set[str] = set()
    sets_el = root.find(Q + "Sets")
    for el in sets_el.findall(Q + "Set") if sets_el is not None else []:
        item_set = ItemSet(
            project_id=project.id,
            name=_unique(el.get("name") or "Set", set_names),
            description=_text(el, "Description"),
        )
        session.add(item_set)
        counts["sets"] += 1
        seen: set[tuple[str, int]] = set()
        for ref in el.findall(Q + "MemberCode"):
            code = code_by_guid.get(ref.get("targetGUID"))
            if code is not None and ("code", code.id) not in seen:
                seen.add(("code", code.id))
                item_set.members.append(SetMember(code_id=code.id))
        for ref in el.findall(Q + "MemberSource"):
            document = source_by_guid.get(ref.get("targetGUID"))
            if document is not None and ("doc", document.id) not in seen:
                seen.add(("doc", document.id))
                item_set.members.append(SetMember(document_id=document.id))

    # Links between passages or files.
    links_el = root.find(Q + "Links")
    for el in links_el.findall(Q + "Link") if links_el is not None else []:
        origin = selection_by_guid.get(el.get("originGUID"))
        target_guid = el.get("targetGUID")
        if origin is None or not target_guid:
            skipped["links that are not between text passages"] += 1
            continue
        target_sel = selection_by_guid.get(target_guid)
        target_doc = target_sel[0] if target_sel else source_by_guid.get(target_guid)
        if target_doc is None:
            skipped["links that are not between text passages"] += 1
            continue
        text = ""
        for guid in note_refs(el):
            if guid in notes:
                used_notes.add(guid)
                text = notes[guid][1]
        session.add(
            SeeAlsoLink(
                document_id=origin[0].id,
                start=origin[1],
                end=origin[2],
                target_document_id=target_doc.id,
                target_start=target_sel[1] if target_sel else None,
                target_end=target_sel[2] if target_sel else None,
                note=text or ("" if el.get("name") in (None, "See also") else el.get("name")),
            )
        )
        counts["links"] += 1

    # Remaining notes (project notes and any not attached above) become standalone memos.
    for guid in notes:
        if guid not in used_notes:
            memo(guid)

    if skipped:
        warnings.append(
            "Not imported: " + ", ".join(f"{n} {what}" for what, n in sorted(skipped.items()))
        )
    session.commit()
    report.counts = dict(counts)
    return report
