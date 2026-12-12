import io
from datetime import datetime

import pytest
from openpyxl import Workbook

from app.attributes import AttributeError_, infer_type, normalize_value, read_table


@pytest.mark.parametrize(
    ("raw", "type_", "expected"),
    [
        (" Nurse ", "text", "Nurse"),
        ("", "number", ""),
        (None, "date", ""),
        ("42", "number", "42"),
        (42.0, "number", "42"),
        ("1,250.5", "number", "1250.5"),
        ("2026-03-01", "date", "2026-03-01"),
        ("01/03/2026", "date", "2026-03-01"),
        (datetime(2026, 3, 1, 9, 30), "date", "2026-03-01"),
    ],
)
def test_normalize_value(raw, type_, expected):
    assert normalize_value(raw, type_) == expected


def test_normalize_rejects_bad_values():
    with pytest.raises(AttributeError_, match="not a number"):
        normalize_value("forty", "number")
    with pytest.raises(AttributeError_, match="not a date"):
        normalize_value("March", "date")


def test_infer_type():
    assert infer_type(["34", "51", None, ""]) == "number"
    assert infer_type(["2026-01-02", datetime(2026, 1, 3)]) == "date"
    assert infer_type(["34", "unknown"]) == "text"
    assert infer_type([None, ""]) == "text"


def test_read_csv_pads_short_rows_and_skips_blank_lines():
    data = b"Participant,Age,Role\nP1,34,Nurse\n\nP2,51\n"
    header, rows = read_table("people.csv", data)
    assert header == ["Participant", "Age", "Role"]
    assert rows == [["P1", "34", "Nurse"], ["P2", "51", None]]


def test_read_xlsx():
    wb = Workbook()
    ws = wb.active
    ws.append(["Participant", "Age"])
    ws.append(["P1", 34])
    buf = io.BytesIO()
    wb.save(buf)
    header, rows = read_table("people.xlsx", buf.getvalue())
    assert header == ["Participant", "Age"]
    assert rows == [["P1", 34]]


def test_read_table_errors():
    with pytest.raises(AttributeError_, match="CSV or Excel"):
        read_table("people.txt", b"a,b")
    with pytest.raises(AttributeError_, match="header row"):
        read_table("people.csv", b"Participant,Age\n")
    with pytest.raises(AttributeError_, match="Excel"):
        read_table("people.xlsx", b"not a workbook")
