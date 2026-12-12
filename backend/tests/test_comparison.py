import pytest

from app.queries import agreement, agreement_from_counts

TEXT = "a" * 100


def test_agreement_maths():
    assert agreement([(0, 50)], [(0, 50)], 100)["kappa"] == 1.0
    half = agreement([(0, 50)], [(25, 75)], 100)
    assert (half["both"], half["a_only"], half["b_only"], half["neither"]) == (25, 25, 25, 25)
    assert (half["agreement"], half["kappa"]) == (50.0, 0.0)
    # Nobody coded anything: full agreement, and kappa 1 by convention.
    assert agreement([], [], 100) == {**agreement_from_counts(0, 0, 0, 100)}
    assert agreement([], [], 100)["kappa"] == 1.0
    # Textbook case: po = 0.85, pe = 0.5 -> kappa 0.7.
    assert agreement_from_counts(40, 5, 10, 45)["kappa"] == 0.7


@pytest.fixture
def project(client):
    pid = client.post("/api/projects", json={"name": "Reliability"}).json()["id"]
    files = [
        ("files", ("one.txt", TEXT.encode(), "text/plain")),
        ("files", ("two.txt", TEXT.encode(), "text/plain")),
    ]
    docs = {
        d["name"]: d["id"]
        for d in client.post(f"/api/projects/{pid}/documents", files=files).json()["imported"]
    }
    code = client.post(f"/api/projects/{pid}/codes", json={"name": "Stress"}).json()["id"]
    return {"id": pid, "docs": docs, "code": code}


def _code(client, doc, code, start, end, coder, action="code"):
    res = client.post(
        f"/api/documents/{doc}/{action}",
        json={"code_id": code, "start": start, "end": end, "coder": coder},
    )
    assert res.status_code in (200, 201), res.text
    return res.json()


def test_coding_is_kept_per_coder(client, project):
    doc, code = project["docs"]["one.txt"], project["code"]
    _code(client, doc, code, 0, 50, "alice")
    refs = _code(client, doc, code, 25, 75, "bob")
    assert sorted((r["created_by"], r["start"], r["end"]) for r in refs) == [
        ("alice", 0, 50),
        ("bob", 25, 75),
    ]
    refs = _code(client, doc, code, 0, 30, "bob", action="uncode")
    assert sorted((r["created_by"], r["start"], r["end"]) for r in refs) == [
        ("alice", 0, 50),
        ("bob", 30, 75),
    ]
    coders = client.get(f"/api/projects/{project['id']}/coders").json()
    assert coders == [
        {"name": "alice", "reference_count": 1},
        {"name": "bob", "reference_count": 1},
    ]


def test_default_coder_and_merge_keeps_coders(client, project):
    pid, doc, code = project["id"], project["docs"]["one.txt"], project["code"]
    other = client.post(f"/api/projects/{pid}/codes", json={"name": "Worry"}).json()["id"]
    res = client.post(f"/api/documents/{doc}/code", json={"code_id": code, "start": 0, "end": 10})
    assert res.json()[0]["created_by"] == "human"
    _code(client, doc, other, 5, 20, "bob")
    client.post(f"/api/codes/{other}/merge-into/{code}")
    refs = client.get(f"/api/documents/{doc}/references").json()
    assert sorted((r["created_by"], r["start"], r["end"]) for r in refs) == [
        ("bob", 5, 20),
        ("human", 0, 10),
    ]


def _compare(client, project, **body):
    return client.post(f"/api/projects/{project['id']}/queries/coding-comparison", json=body)


def test_coding_comparison(client, project):
    docs, code = project["docs"], project["code"]
    _code(client, docs["one.txt"], code, 0, 50, "alice")
    _code(client, docs["one.txt"], code, 25, 75, "bob")
    _code(client, docs["two.txt"], code, 0, 40, "alice")
    _code(client, docs["two.txt"], code, 0, 40, "bob")
    res = _compare(client, project, coder_a="alice", coder_b="bob", code_ids=[code])
    assert res.status_code == 200, res.text
    rows = res.json()["rows"]
    assert [(r["document_name"], r["agreement"], r["kappa"]) for r in rows] == [
        (None, 75.0, pytest.approx(0.4949, abs=1e-4)),
        ("one.txt", 50.0, 0.0),
        ("two.txt", 100.0, 1.0),
    ]
    assert (rows[0]["both"], rows[0]["a_only"], rows[0]["b_only"]) == (65, 25, 25)

    scoped = _compare(
        client,
        project,
        coder_a="alice",
        coder_b="bob",
        code_ids=[code],
        document_ids=[docs["two.txt"]],
    ).json()["rows"]
    assert [r["kappa"] for r in scoped] == [1.0, 1.0]


def test_comparison_within_case_passages(client, project):
    pid, doc, code = project["id"], project["docs"]["one.txt"], project["code"]
    case = client.post(f"/api/projects/{pid}/cases", json={"name": "P1"}).json()["id"]
    client.post(f"/api/documents/{doc}/case-code", json={"case_id": case, "start": 50, "end": 100})
    _code(client, doc, code, 0, 75, "alice")
    _code(client, doc, code, 50, 75, "bob")
    rows = _compare(
        client, project, coder_a="alice", coder_b="bob", code_ids=[code], case_ids=[case]
    ).json()["rows"]
    # Only characters 50-100 are compared; there both coded 50-75.
    assert (rows[1]["both"], rows[1]["neither"], rows[1]["kappa"]) == (25, 25, 1.0)


def test_comparison_validation(client, project):
    code = project["code"]
    assert _compare(client, project, coder_a="x", coder_b="x", code_ids=[code]).status_code == 422
    assert _compare(client, project, coder_a="x", coder_b="y", code_ids=[]).status_code == 422
    assert _compare(client, project, coder_a="x", coder_b="y", code_ids=[999]).status_code == 422
