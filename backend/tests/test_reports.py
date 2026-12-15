import csv
import io

import pytest
from docx import Document as DocxDocument

TEXT = "Ana: Night shifts are hard.\nBen: The pay, frankly, is low."


def _span(phrase):
    start = TEXT.index(phrase)
    return start, start + len(phrase)


@pytest.fixture
def project(client):
    pid = client.post("/api/projects", json={"name": "Shift work: 2026/27"}).json()["id"]
    files = [("files", ("fg1.txt", TEXT.encode(), "text/plain"))]
    doc = client.post(f"/api/projects/{pid}/documents", files=files).json()["imported"][0]["id"]

    def code(name, parent=None, description=""):
        body = {"name": name, "parent_id": parent, "description": description}
        return client.post(f"/api/projects/{pid}/codes", json=body).json()["id"]

    work = code("Working conditions", description="Anything about the job itself")
    hours = code("Hours", work)
    pay = code("Pay", work, 'Wages, "overtime", money')
    code("Unused")
    for code_id, phrase, coder in (
        (hours, "Night shifts are hard", "human"),
        (pay, "The pay, frankly, is low", "priya"),
        (pay, "pay", "tom"),
    ):
        s, e = _span(phrase)
        client.post(
            f"/api/documents/{doc}/code",
            json={"code_id": code_id, "start": s, "end": e, "coder": coder},
        )
    client.post(
        f"/api/projects/{pid}/memos",
        json={
            "title": "Pay memo",
            "body": "Pay comes up a lot.",
            "link": {"type": "code", "id": pay},
        },
    )

    person = client.post(
        f"/api/projects/{pid}/classifications",
        json={
            "name": "Person",
            "attributes": [{"name": "Shift"}, {"name": "Age", "type": "number"}],
        },
    ).json()
    shift, age = (a["id"] for a in person["attributes"])
    ana = client.post(
        f"/api/projects/{pid}/cases",
        json={"name": "Ana", "classification_id": person["id"], "document_ids": [doc]},
    ).json()["id"]
    client.put(f"/api/cases/{ana}/values", json={str(shift): "Night", str(age): "34"})
    client.post(f"/api/projects/{pid}/cases", json={"name": "Ben"})
    return {"id": pid, "pay": pay, "hours": hours}


def _csv(res):
    assert res.status_code == 200, res.text
    assert res.headers["content-type"].startswith("text/csv")
    assert res.content.startswith(b"\xef\xbb\xbf")
    return list(csv.reader(io.StringIO(res.content.decode("utf-8-sig"))))


def _docx(res):
    assert res.status_code == 200, res.text
    assert "wordprocessingml" in res.headers["content-type"]
    return DocxDocument(io.BytesIO(res.content))


def test_codebook_csv(client, project):
    res = client.get(f"/api/projects/{project['id']}/reports/codebook?format=csv")
    assert 'filename="Shift-work-202627-codebook.csv"' in res.headers["content-disposition"]
    rows = _csv(res)
    assert rows[0][:3] == ["Code", "Path", "Level"]
    assert [(r[0], r[1], r[2], r[5], r[6]) for r in rows[1:]] == [
        ("Unused", "Unused", "1", "0", "0"),
        ("Working conditions", "Working conditions", "1", "0", "0"),
        ("Hours", "Working conditions / Hours", "2", "1", "1"),
        ("Pay", "Working conditions / Pay", "2", "2", "1"),
    ]
    assert rows[4][3] == 'Wages, "overtime", money'
    assert rows[4][7] == "Pay comes up a lot."


def test_codebook_docx(client, project):
    doc = _docx(client.get(f"/api/projects/{project['id']}/reports/codebook"))
    text = "\n".join(p.text for p in doc.paragraphs)
    assert "Codebook" in text and "4 codes · 3 coded passages · 1 files" in text
    table = doc.tables[0]
    assert [c.text for c in table.rows[0].cells] == ["Code", "Description", "Passages", "Files"]
    assert table.rows[4].cells[0].text == "    Pay"
    assert "Pay comes up a lot." in text


def test_coding_report_csv_filters_codes(client, project):
    pid = project["id"]
    rows = _csv(
        client.get(f"/api/projects/{pid}/reports/coding?format=csv&code_id={project['pay']}")
    )
    assert rows[0] == ["Code", "Path", "File", "Coder", "Start", "End", "Text"]
    assert [(r[0], r[3], r[6]) for r in rows[1:]] == [
        ("Pay", "priya", "The pay, frankly, is low"),
        ("Pay", "tom", "pay"),
    ]
    all_rows = _csv(client.get(f"/api/projects/{pid}/reports/coding?format=csv"))
    assert len(all_rows) == 4


def test_coding_report_docx(client, project):
    doc = _docx(client.get(f"/api/projects/{project['id']}/reports/coding"))
    paras = [(p.style.name, p.text) for p in doc.paragraphs]
    assert ("Heading 1", "Working conditions / Pay") in paras
    assert ("Heading 2", "fg1.txt · 2 passages") in paras
    assert ("Quote", "Night shifts are hard") in paras
    assert any(t.startswith("Coded by tom") for _, t in paras)
    assert ("Normal", "No coded passages.") in paras


def test_cases_csv(client, project):
    rows = _csv(client.get(f"/api/projects/{project['id']}/reports/cases"))
    assert rows[0] == [
        "Case",
        "Classification",
        "Shift",
        "Age",
        "Files",
        "Coded passages",
        "Description",
    ]
    assert rows[1] == ["Ana", "Person", "Night", "34", "fg1.txt", "0", ""]
    assert rows[2][:2] == ["Ben", ""]


def test_reports_404(client):
    assert client.get("/api/projects/999/reports/codebook").status_code == 404
    assert client.get("/api/projects/999/reports/cases").status_code == 404
