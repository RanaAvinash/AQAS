import pytest

TEXT = "The new rota helped. 😊 Nights were still exhausting."


@pytest.fixture
def project(client):
    pid = client.post("/api/projects", json={"name": "Study"}).json()["id"]
    files = [("files", ("int1.txt", TEXT.encode(), "text/plain"))]
    doc = client.post(f"/api/projects/{pid}/documents", files=files).json()["imported"][0]
    code = client.post(f"/api/projects/{pid}/codes", json={"name": "Fatigue"}).json()
    case = client.post(f"/api/projects/{pid}/cases", json={"name": "P1"}).json()
    return {"id": pid, "doc": doc["id"], "code": code["id"], "case": case["id"]}


def _memo(client, pid, **body):
    res = client.post(f"/api/projects/{pid}/memos", json={"title": "Memo", **body})
    return res


def test_memo_crud(client, project):
    pid = project["id"]
    memo = _memo(client, pid, title="  Early impressions ", body="Rota matters.").json()
    assert memo["title"] == "Early impressions"
    assert memo["link"] is None

    updated = client.patch(f"/api/memos/{memo['id']}", json={"body": "Rota matters a lot."}).json()
    assert updated["body"] == "Rota matters a lot."
    assert client.get(f"/api/memos/{memo['id']}").json()["title"] == "Early impressions"

    assert [m["id"] for m in client.get(f"/api/projects/{pid}/memos").json()] == [memo["id"]]
    assert client.delete(f"/api/memos/{memo['id']}").status_code == 204
    assert client.get(f"/api/memos/{memo['id']}").status_code == 404
    assert _memo(client, pid, title="").status_code == 422


@pytest.mark.parametrize(
    ("type_", "key", "name"),
    [
        ("document", "doc", "int1.txt"),
        ("code", "code", "Fatigue"),
        ("case", "case", "P1"),
    ],
)
def test_linked_memo(client, project, type_, key, name):
    pid, item = project["id"], project[key]
    lookup = f"/api/projects/{pid}/linked-memo?type={type_}&id={item}"
    assert client.get(lookup).json() is None

    memo = _memo(client, pid, link={"type": type_, "id": item}).json()
    assert memo["link"] == {"type": type_, "id": item}
    assert memo["link_name"] == name
    assert client.get(lookup).json()["id"] == memo["id"]

    # One linked memo per item.
    second = _memo(client, pid, link={"type": type_, "id": item})
    assert second.status_code == 409
    assert second.headers["X-Memo-Id"] == str(memo["id"])


def test_deleting_item_unlinks_but_keeps_memo(client, project):
    pid = project["id"]
    memos = [
        _memo(client, pid, title=t, link={"type": t, "id": project[k]}).json()
        for t, k in (("document", "doc"), ("code", "code"), ("case", "case"))
    ]
    client.delete(f"/api/documents/{project['doc']}")
    client.delete(f"/api/codes/{project['code']}")
    client.delete(f"/api/cases/{project['case']}")
    for memo in memos:
        kept = client.get(f"/api/memos/{memo['id']}").json()
        assert kept["link"] is None


def test_link_must_be_in_project(client, project):
    other = client.post("/api/projects", json={"name": "Other"}).json()["id"]
    res = _memo(client, other, link={"type": "code", "id": project["code"]})
    assert res.status_code == 422
    assert _memo(client, project["id"], link={"type": "memo", "id": 1}).status_code == 422
    url = f"/api/projects/{other}/linked-memo?type=code&id={project['code']}"
    assert client.get(url).status_code == 404


def test_annotations(client, project):
    pid, doc = project["id"], project["doc"]
    start = TEXT.index("Nights")
    end = start + len("Nights were still exhausting")
    res = client.post(
        f"/api/documents/{doc}/annotations",
        json={"start": start, "end": end, "body": " Check against rota dates. "},
    )
    assert res.status_code == 201
    note = res.json()
    assert note["text"] == "Nights were still exhausting"
    assert note["body"] == "Check against rota dates."

    edited = client.patch(f"/api/annotations/{note['id']}", json={"body": "Ask P1"}).json()
    assert edited["body"] == "Ask P1"
    assert [a["id"] for a in client.get(f"/api/documents/{doc}/annotations").json()] == [note["id"]]
    listed = client.get(f"/api/projects/{pid}/annotations").json()
    assert listed[0]["document_name"] == "int1.txt"

    assert client.delete(f"/api/annotations/{note['id']}").status_code == 204
    assert client.get(f"/api/documents/{doc}/annotations").json() == []


def test_annotation_validation_and_cascade(client, project):
    doc = project["doc"]
    url = f"/api/documents/{doc}/annotations"
    assert client.post(url, json={"start": 3, "end": 3, "body": "x"}).status_code == 422
    assert client.post(url, json={"start": 0, "end": 999, "body": "x"}).status_code == 422
    assert client.post(url, json={"start": 0, "end": 3, "body": ""}).status_code == 422
    client.post(url, json={"start": 0, "end": 3, "body": "x"})
    client.delete(f"/api/documents/{doc}")
    assert client.get(f"/api/projects/{project['id']}/annotations").json() == []
