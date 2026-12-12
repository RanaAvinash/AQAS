import pytest

TEXT = "I felt supported by the team. Nights were exhausting. 😊 Pay is low."


@pytest.fixture
def project(client):
    pid = client.post("/api/projects", json={"name": "Study"}).json()["id"]
    files = [("files", ("int1.txt", TEXT.encode(), "text/plain"))]
    doc = client.post(f"/api/projects/{pid}/documents", files=files).json()["imported"][0]
    return {"id": pid, "doc": doc["id"]}


def _code(client, pid, name, **kw):
    res = client.post(f"/api/projects/{pid}/codes", json={"name": name, **kw})
    assert res.status_code == 201, res.json()
    return res.json()


def _apply(client, doc, code, start, end, action="code"):
    return client.post(
        f"/api/documents/{doc}/{action}", json={"code_id": code, "start": start, "end": end}
    )


def test_code_tree_crud(client, project):
    pid = project["id"]
    wellbeing = _code(client, pid, "Wellbeing", color="#AA3355")
    support = _code(client, pid, "Support", parent_id=wellbeing["id"])
    assert wellbeing["color"] == "#aa3355"

    codes = client.get(f"/api/projects/{pid}/codes").json()
    assert {(c["name"], c["parent_id"]) for c in codes} == {
        ("Wellbeing", None),
        ("Support", wellbeing["id"]),
    }

    # Same name under the same parent is rejected, case-insensitively.
    res = client.post(
        f"/api/projects/{pid}/codes", json={"name": "support", "parent_id": wellbeing["id"]}
    )
    assert res.status_code == 409
    # The same name elsewhere is fine.
    _code(client, pid, "Support")

    renamed = client.patch(f"/api/codes/{support['id']}", json={"name": "Peer support"}).json()
    assert renamed["name"] == "Peer support"

    moved = client.patch(f"/api/codes/{support['id']}", json={"move_to_root": True}).json()
    assert moved["parent_id"] is None

    assert client.patch(f"/api/codes/{support['id']}", json={"color": "red"}).status_code == 422


def test_new_codes_get_distinct_colours(client, project):
    colours = {_code(client, project["id"], f"C{i}")["color"] for i in range(5)}
    assert len(colours) == 5


def test_cannot_move_code_inside_itself(client, project):
    pid = project["id"]
    a = _code(client, pid, "A")
    b = _code(client, pid, "B", parent_id=a["id"])
    res = client.patch(f"/api/codes/{a['id']}", json={"parent_id": b["id"]})
    assert res.status_code == 422
    assert client.patch(f"/api/codes/{a['id']}", json={"parent_id": a["id"]}).status_code == 422


def test_delete_code_removes_children_and_coding(client, project):
    pid, doc = project["id"], project["doc"]
    parent = _code(client, pid, "Parent")
    child = _code(client, pid, "Child", parent_id=parent["id"])
    _apply(client, doc, child["id"], 0, 6)
    assert client.delete(f"/api/codes/{parent['id']}").status_code == 204
    assert client.get(f"/api/projects/{pid}/codes").json() == []
    assert client.get(f"/api/documents/{doc}/references").json() == []


def test_code_merges_overlapping_ranges_and_counts(client, project):
    pid, doc = project["id"], project["doc"]
    code = _code(client, pid, "Support")
    _apply(client, doc, code["id"], 0, 6)
    _apply(client, doc, code["id"], 4, 15)
    refs = _apply(client, doc, code["id"], 30, 40).json()
    assert [(r["start"], r["end"]) for r in refs] == [(0, 15), (30, 40)]

    listed = client.get(f"/api/projects/{pid}/codes").json()[0]
    assert (listed["reference_count"], listed["document_count"]) == (2, 1)

    coded = client.get(f"/api/codes/{code['id']}/references").json()
    assert coded[0]["text"] == "I felt supported"[:15]
    assert coded[0]["document_name"] == "int1.txt"


def test_offsets_are_code_points(client, project):
    pid, doc = project["id"], project["doc"]
    code = _code(client, pid, "Pay")
    start = TEXT.index("Pay")
    _apply(client, doc, code["id"], start, len(TEXT))
    assert client.get(f"/api/codes/{code['id']}/references").json()[0]["text"] == "Pay is low."


def test_uncode_splits_and_trims(client, project):
    pid, doc = project["id"], project["doc"]
    code = _code(client, pid, "Support")
    other = _code(client, pid, "Team")
    _apply(client, doc, code["id"], 0, 20)
    _apply(client, doc, other["id"], 0, 20)
    refs = _apply(client, doc, code["id"], 5, 10, action="uncode").json()
    spans = sorted((r["code_id"], r["start"], r["end"]) for r in refs)
    assert spans == sorted([(code["id"], 0, 5), (code["id"], 10, 20), (other["id"], 0, 20)])


def test_invalid_ranges(client, project):
    pid, doc = project["id"], project["doc"]
    code = _code(client, pid, "X")
    assert _apply(client, doc, code["id"], 5, 5).status_code == 422
    assert _apply(client, doc, code["id"], 0, len(TEXT) + 1).status_code == 422
    assert _apply(client, doc, 999, 0, 2).status_code == 422
    assert _apply(client, 999, code["id"], 0, 2).status_code == 404


def test_code_from_other_project_rejected(client, project):
    other_pid = client.post("/api/projects", json={"name": "Other"}).json()["id"]
    foreign = _code(client, other_pid, "Foreign")
    assert _apply(client, project["doc"], foreign["id"], 0, 2).status_code == 422
    res = client.post(
        f"/api/projects/{project['id']}/codes", json={"name": "Y", "parent_id": foreign["id"]}
    )
    assert res.status_code == 422


def test_merge_code(client, project):
    pid, doc = project["id"], project["doc"]
    source = _code(client, pid, "Support")
    target = _code(client, pid, "Team support")
    child = _code(client, pid, "From managers", parent_id=source["id"])
    _apply(client, doc, source["id"], 0, 10)
    _apply(client, doc, target["id"], 8, 20)

    merged = client.post(f"/api/codes/{source['id']}/merge-into/{target['id']}")
    assert merged.status_code == 200
    assert merged.json()["reference_count"] == 1

    codes = {c["name"]: c for c in client.get(f"/api/projects/{pid}/codes").json()}
    assert set(codes) == {"Team support", "From managers"}
    assert codes["From managers"]["parent_id"] == target["id"]
    refs = client.get(f"/api/documents/{doc}/references").json()
    assert [(r["code_id"], r["start"], r["end"]) for r in refs] == [(target["id"], 0, 20)]
    assert child["id"] == codes["From managers"]["id"]


def test_merge_into_own_child_rejected(client, project):
    pid = project["id"]
    parent = _code(client, pid, "Parent")
    child = _code(client, pid, "Child", parent_id=parent["id"])
    assert client.post(f"/api/codes/{parent['id']}/merge-into/{child['id']}").status_code == 422
    assert client.post(f"/api/codes/{parent['id']}/merge-into/{parent['id']}").status_code == 422


def test_deleting_document_removes_its_coding(client, project):
    pid, doc = project["id"], project["doc"]
    code = _code(client, pid, "X")
    _apply(client, doc, code["id"], 0, 5)
    client.delete(f"/api/documents/{doc}")
    assert client.get(f"/api/projects/{pid}/codes").json()[0]["reference_count"] == 0
