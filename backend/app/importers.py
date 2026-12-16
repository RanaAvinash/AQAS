"""Text extraction for imported files.

Every importer returns plain text with ``\\n`` line endings. Coding will anchor
on character offsets into this text, so extraction must be deterministic.
"""

import io
from dataclasses import dataclass
from pathlib import PurePath

from docx import Document as DocxDocument
from pypdf import PdfReader
from pypdf.errors import PdfReadError


class ImportError_(Exception):
    """Raised when a file cannot be imported; the message is shown to the user."""


class UnsupportedFileType(ImportError_):
    pass


@dataclass(frozen=True)
class Extracted:
    kind: str
    text: str


def _normalize(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    return text.strip("\n")


def _txt(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16"):
        try:
            if encoding == "utf-16" and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
                continue
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("cp1252", errors="replace")


def _docx(data: bytes) -> str:
    try:
        doc = DocxDocument(io.BytesIO(data))
    except Exception as exc:  # python-docx raises several unrelated types
        raise ImportError_("The file is not a valid Word document.") from exc
    blocks: list[str] = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            blocks.append("\t".join(cell.text for cell in row.cells))
    return "\n".join(blocks)


def _pdf(data: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(data))
        pages = [page.extract_text() or "" for page in reader.pages]
    except (PdfReadError, ValueError) as exc:
        raise ImportError_("The file is not a readable PDF.") from exc
    return "\n\n".join(p.strip("\n") for p in pages)


_EXTRACTORS = {".txt": ("txt", _txt), ".docx": ("docx", _docx), ".pdf": ("pdf", _pdf)}

SUPPORTED_EXTENSIONS = tuple(_EXTRACTORS)


def extract(filename: str, data: bytes) -> Extracted:
    ext = PurePath(filename).suffix.lower()
    if ext not in _EXTRACTORS:
        supported = ", ".join(e.lstrip(".").upper() for e in SUPPORTED_EXTENSIONS)
        raise UnsupportedFileType(
            f"Unsupported file type. Supported types: {supported}, "
            "audio (MP3, M4A, WAV, OGG, FLAC) and video (MP4, WEBM, MOV)."
        )
    kind, fn = _EXTRACTORS[ext]
    text = _normalize(fn(data))
    if not text.strip():
        hint = " Scanned PDFs need OCR, which is not supported yet." if kind == "pdf" else ""
        raise ImportError_(f"No text could be found in the file.{hint}")
    return Extracted(kind=kind, text=text)
