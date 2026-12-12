import pytest

from app.importers import ImportError_, UnsupportedFileType, extract
from tests.samples import make_docx, make_pdf


def test_txt_normalizes_line_endings_and_bom():
    result = extract("notes.TXT", "﻿Line one\r\nLine two\rLine three\n".encode())
    assert result.kind == "txt"
    assert result.text == "Line one\nLine two\nLine three"


def test_txt_falls_back_to_cp1252():
    assert extract("a.txt", "café".encode("cp1252")).text == "café"


def test_txt_utf16():
    assert extract("a.txt", "Interview 1".encode("utf-16")).text == "Interview 1"


def test_docx_paragraphs_and_tables():
    data = make_docx(["Q: How was your shift?", "A: Long."], table=[["Age", "Role"], ["34", "RN"]])
    result = extract("interview.docx", data)
    assert result.kind == "docx"
    assert result.text == "Q: How was your shift?\nA: Long.\nAge\tRole\n34\tRN"


def test_pdf_pages_are_separated_by_blank_line():
    result = extract("paper.pdf", make_pdf(["First page", "Second page"]))
    assert result.kind == "pdf"
    assert result.text == "First page\n\nSecond page"


def test_unsupported_type():
    with pytest.raises(UnsupportedFileType, match="TXT, DOCX, PDF"):
        extract("image.png", b"\x89PNG")


def test_empty_text_is_rejected():
    with pytest.raises(ImportError_, match="No text"):
        extract("blank.txt", b"\n\n  ")


def test_corrupt_docx_and_pdf():
    with pytest.raises(ImportError_, match="Word"):
        extract("bad.docx", b"not a zip")
    with pytest.raises(ImportError_, match="PDF"):
        extract("bad.pdf", b"not a pdf")
