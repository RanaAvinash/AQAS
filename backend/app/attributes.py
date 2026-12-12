"""Attribute value validation and spreadsheet parsing for case import."""

import csv
import io
from datetime import date, datetime
from pathlib import PurePath

from openpyxl import load_workbook


class AttributeError_(ValueError):
    """A value or file the user supplied is not valid; the message is shown to them."""


def normalize_value(value: object, type_: str) -> str:
    """Validate a raw value for an attribute type and return its stored string form.

    Empty values return "" (meaning "not set"). Numbers are stored without
    a trailing ".0"; dates are stored as ISO ``YYYY-MM-DD``.
    """
    if value is None:
        return ""
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        if type_ == "date":
            return value.isoformat()
        value = value.isoformat()
    text = str(value).strip()
    if text == "":
        return ""
    if type_ == "number":
        try:
            number = float(text.replace(",", ""))
        except ValueError:
            raise AttributeError_(f'"{text}" is not a number') from None
        return str(int(number)) if number.is_integer() else repr(number)
    if type_ == "date":
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d"):
            try:
                return datetime.strptime(text[:10], fmt).date().isoformat()
            except ValueError:
                continue
        raise AttributeError_(f'"{text}" is not a date (use YYYY-MM-DD)')
    return text


def infer_type(values: list[object]) -> str:
    """Guess an attribute type from a column of spreadsheet values."""
    present = [v for v in values if v is not None and str(v).strip() != ""]
    if not present:
        return "text"
    for type_ in ("number", "date"):
        try:
            for v in present:
                if type_ == "number" and isinstance(v, (date, datetime)):
                    raise AttributeError_("date")
                normalize_value(v, type_)
            return type_
        except AttributeError_:
            continue
    return "text"


def read_table(filename: str, data: bytes) -> tuple[list[str], list[list[object]]]:
    """Read a CSV or XLSX file into a header row and data rows."""
    ext = PurePath(filename).suffix.lower()
    if ext == ".csv":
        text = data.decode("utf-8-sig", errors="replace")
        rows: list[list[object]] = [list(r) for r in csv.reader(io.StringIO(text))]
    elif ext == ".xlsx":
        try:
            wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception as exc:
            raise AttributeError_("The file is not a valid Excel workbook.") from exc
        rows = [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
    else:
        raise AttributeError_("Use a CSV or Excel (.xlsx) file.")

    rows = [r for r in rows if any(v is not None and str(v).strip() for v in r)]
    if len(rows) < 2:
        raise AttributeError_("The file needs a header row and at least one case row.")
    header = [str(h).strip() if h is not None else "" for h in rows[0]]
    if not header[0]:
        header[0] = "Case"
    width = len(header)
    body = [(r + [None] * width)[:width] for r in rows[1:]]
    return header, body
