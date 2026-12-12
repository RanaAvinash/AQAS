import pytest

TEXT = "Facilitator: Welcome.\nAna: Nights are hard.\nBen: I like days.\nAna: Pay is low."


@pytest.fixture
def project(client):
    pid = client.post("/api/projects", json={"name": "Focus groups"}).json()["id"]
    files = [("files", ("fg1.txt", TEXT.encode(), "text/plain"))]
    doc = client.post(f"/api/projects/{pid}/documents", files=files).json()["imported"][0]
    ana = client.post(f"/api/projects/{pid}/cases", json={"name": "Ana"}).json()
    ben = client.post(f"/api/projects/{pid}/cases", json={"name": "Ben"}).json()
    return {"id": pid, "doc": doc["id"], "ana": ana["id"], "ben": ben["id"]}


def _span(phrase: str) -> tuple[int, int]:
    start = TEXT.index(phrase)
    return start, start + len(phrase)


def _apply(client, doc, case, phrase, action="case-code"):
    start, end = _span(phrase)
    return client.post(
        f"/api/documents/{doc}/{action}", json={"case_id": case, "start": start, "end": end}
    )


def test_code_passages_at_cases(client, project):
    doc, ana, ben = project["doc"], project["ana"], project["ben"]
    _apply(client, doc, ana, "Ana: Nights are hard.")
    _apply(client, doc, ben, "Ben: I like days.")
    refs = _apply(client, doc, ana, "Ana: Pay is low.").json()
    assert sorted((r["case_id"], r["start"]) for r in refs) == sorted(
        [(ana, _span("Ana: Nights")[0]), (ben, _span("Ben:")[0]), (ana, _span("Ana: Pay")[0])]
    )

    passages = client.get(f"/api/cases/{ana}/references").json()
    assert [p["text"] for p in passages] == ["Ana: Nights are hard.", "Ana: Pay is low."]
    assert passages[0]["document_name"] == "fg1.txt"

    cases = {c["name"]: c for c in client.get(f"/api/projects/{project['id']}/cases").json()}
    assert (cases["Ana"]["passage_count"], cases["Ben"]["passage_count"]) == (2, 1)


def test_case_uncode_and_cascades(client, project):
    doc, ana = project["doc"], project["ana"]
    _apply(client, doc, ana, "Ana: Nights are hard.")
    refs = _apply(client, doc, ana, "Nights", action="case-uncode").json()
    texts = [TEXT[r["start"] : r["end"]] for r in refs]
    assert texts == ["Ana: ", " are hard."]

    client.delete(f"/api/cases/{ana}")
    assert client.get(f"/api/documents/{doc}/case-references").json() == []


def test_case_coding_validation(client, project):
    doc = project["doc"]
    other = client.post("/api/projects", json={"name": "Other"}).json()["id"]
    foreign = client.post(f"/api/projects/{other}/cases", json={"name": "X"}).json()
    assert _apply(client, doc, foreign["id"], "Ben").status_code == 422
    res = client.post(
        f"/api/documents/{doc}/case-code",
        json={"case_id": project["ana"], "start": 0, "end": len(TEXT) + 5},
    )
    assert res.status_code == 422
    assert client.get("/api/cases/999/references").status_code == 404
