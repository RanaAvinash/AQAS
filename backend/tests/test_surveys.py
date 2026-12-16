import io
import json

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from app.config import Settings
from app.main import create_app

CSV = (
    "ID,Age,Ward,What do you like about night shifts?,What would help?,Notes\n"
    "1,34,ICU,The ward is calmer and the team pulls together.,Fewer consecutive nights in a row,\n"
    "2,51,ER,Honestly nothing; I sleep badly for days afterwards.,,\n"
    "3,29,ICU,,Better handovers and a proper break at 3am,\n"
    "2,40,ER,Duplicate row should be skipped entirely here,Duplicate,\n"
    ",22,ER,No id so this row is skipped as well for sure,Skipped,\n"
)


@pytest.fixture
def client(tmp_path):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}", storage_dir=tmp_path / "storage"
    )
    with TestClient(create_app(settings)) as c:
        yield c


@pytest.fixture
def pid(client):
    return client.post("/api/projects", json={"name": "Survey"}).json()["id"]


def _file(data=CSV, name="responses.csv"):
    return {"file": (name, data.encode() if isinstance(data, str) else data, "text/csv")}


def test_preview_suggests_roles(client, pid):
    res = client.post(f"/api/projects/{pid}/surveys/preview", files=_file())
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["rows"] == 5
    roles = [(c["name"], c["role"], c["type"]) for c in body["columns"]]
    assert roles == [
        ("ID", "attribute", "number"),  # not unique (row 4 repeats 2), so not suggested as id
        ("Age", "attribute", "number"),
        ("Ward", "attribute", "text"),
        ("What do you like about night shifts?", "open", "text"),
        ("What would help?", "attribute", "text"),
        ("Notes", "ignore", "text"),
    ]
    assert body["columns"][3]["filled"] == 4
    assert body["columns"][3]["samples"][0] == "The ward is calmer and the team pulls together."


def test_preview_picks_unique_first_column_as_id(client, pid):
    data = (
        "Respondent,Comment\n"
        "R1,This is a fairly long free text comment here\n"
        "R2,Another long free-text answer to the question\n"
    )
    cols = client.post(f"/api/projects/{pid}/surveys/preview", files=_file(data)).json()["columns"]
    assert [c["role"] for c in cols] == ["id", "open"]


def _import(client, pid, roles, **extra):
    config = {"roles": {str(k): v for k, v in roles.items()}, **extra}
    return client.post(
        f"/api/projects/{pid}/surveys/import",
        files=_file(),
        data={"config": json.dumps(config)},
    )


def test_import_creates_cases_attributes_and_question_files(client, pid):
    roles = {0: "id", 1: "attribute", 2: "attribute", 3: "open", 4: "open", 5: "ignore"}
    res = _import(client, pid, roles, case_prefix="Respondent ")
    assert res.status_code == 200, res.text
    body = res.json()
    assert (body["cases_created"], body["cases_updated"]) == (3, 0)
    assert body["classification"]["name"] == "Survey respondent"
    assert [(a["name"], a["type"]) for a in body["classification"]["attributes"]] == [
        ("Age", "number"),
        ("Ward", "text"),
    ]
    assert body["errors"] == [
        "Row 5: respondent Respondent 2 appears again; row skipped",
        "Row 6: no respondent id; row skipped",
    ]
    assert [(d["name"], d["answers"]) for d in body["documents"]] == [
        ("What do you like about night shifts?", 2),
        ("What would help?", 2),
    ]

    doc_id = body["documents"][0]["id"]
    content = client.get(f"/api/documents/{doc_id}").json()["content"]
    assert content == (
        "Respondent 1:\nThe ward is calmer and the team pulls together.\n\n"
        "Respondent 2:\nHonestly nothing; I sleep badly for days afterwards."
    )
    cases = {c["name"]: c for c in client.get(f"/api/projects/{pid}/cases").json()}
    assert sorted(cases) == ["Respondent 1", "Respondent 2", "Respondent 3"]
    assert cases["Respondent 1"]["document_ids"] == []
    attrs = {a["name"]: a["id"] for a in body["classification"]["attributes"]}
    assert cases["Respondent 2"]["values"] == {str(attrs["Age"]): "51", str(attrs["Ward"]): "ER"}
    refs = client.get(f"/api/documents/{doc_id}/case-references").json()
    by_case = {r["case_id"]: content[r["start"] : r["end"]] for r in refs}
    assert by_case[cases["Respondent 2"]["id"]] == (
        "Honestly nothing; I sleep badly for days afterwards."
    )

    # A coding query scoped by attribute now finds answers by ward.
    words = client.post(
        f"/api/projects/{pid}/queries/word-frequency",
        json={"attribute_id": attrs["Ward"], "attribute_value": "ER"},
    )
    assert words.status_code == 200, words.text
    found = {w["word"] for w in words.json()["words"]}
    assert "honestly" in found and "calmer" not in found

    # Importing again updates the same respondents.
    again = _import(client, pid, roles, case_prefix="Respondent ").json()
    assert (again["cases_created"], again["cases_updated"]) == (0, 3)


def test_import_excel_and_bad_settings(client, pid):
    wb = Workbook()
    ws = wb.active
    ws.append(["Name", "Answer"])
    ws.append(["Ana", "Nights are hard on my family."])
    buf = io.BytesIO()
    wb.save(buf)
    res = client.post(
        f"/api/projects/{pid}/surveys/import",
        files=_file(buf.getvalue(), "r.xlsx"),
        data={"config": json.dumps({"roles": {"0": "id", "1": "open"}})},
    )
    assert res.status_code == 200, res.text
    assert res.json()["documents"][0]["name"] == "Answer"

    bad = [
        ({"roles": {"1": "open"}}, "exactly one column"),
        ({"roles": {"0": "id", "1": "ignore"}}, "at least one question"),
        ({"roles": {"0": "id", "9": "open"}}, "no column 10"),
        ({"roles": {"0": "id", "1": "bogus"}}, "Unknown role"),
        ("not json", "not valid"),
    ]
    for config, message in bad:
        res = client.post(
            f"/api/projects/{pid}/surveys/import",
            files=_file(buf.getvalue(), "r.xlsx"),
            data={"config": config if isinstance(config, str) else json.dumps(config)},
        )
        assert res.status_code == 422
        assert message in res.json()["detail"]
