import pytest

from app.search import context, find_all

INT1 = "Nights were exhausting. The NIGHT rota was hard. Été was calm."
INT2 = "Days were fine. Support from the team helped."


@pytest.fixture
def project(client):
    pid = client.post("/api/projects", json={"name": "Study"}).json()["id"]
    files = [
        ("files", ("int1.txt", INT1.encode(), "text/plain")),
        ("files", ("int2.txt", INT2.encode(), "text/plain")),
    ]
    docs = client.post(f"/api/projects/{pid}/documents", files=files).json()["imported"]
    code = client.post(
        f"/api/projects/{pid}/codes", json={"name": "Night work", "description": "Shift timing"}
    ).json()
    case = client.post(f"/api/projects/{pid}/cases", json={"name": "P1"}).json()
    return {
        "id": pid,
        "d1": docs[0]["id"],
        "d2": docs[1]["id"],
        "code": code["id"],
        "case": case["id"],
    }


def test_find_all_and_context():
    assert find_all("Night night NIGHT", "night", 2) == [(0, 5), (6, 11)]
    text = "word " * 30 + "TARGET" + " word" * 30
    before, match, after = context(text, 150, 156)
    assert match == "TARGET"
    assert before.startswith("…") and after.endswith("…")


def test_search_across_items(client, project):
    pid = project["id"]
    client.post(f"/api/projects/{pid}/memos", json={"title": "Thoughts", "body": "Nights matter."})
    client.post(
        f"/api/documents/{project['d2']}/annotations",
        json={"start": 0, "end": 4, "body": "Ask about nights"},
    )
    res = client.get(f"/api/projects/{pid}/search", params={"q": "night"}).json()

    assert [d["name"] for d in res["documents"]] == ["int1.txt"]
    doc = res["documents"][0]
    assert doc["hit_count"] == 2
    assert [h["match"] for h in doc["hits"]] == ["Night", "NIGHT"]
    assert INT1[doc["hits"][1]["start"] : doc["hits"][1]["end"]] == "NIGHT"

    found = {(i["type"], i["name"]) for i in res["items"]}
    assert found == {
        ("code", "Night work"),
        ("memo", "Thoughts"),
        ("annotation", "Annotation in int2.txt"),
    }


def test_search_unicode_and_empty(client, project):
    pid = project["id"]
    res = client.get(f"/api/projects/{pid}/search", params={"q": "été"}).json()
    assert res["documents"][0]["hits"][0]["match"] == "Été"
    assert client.get(f"/api/projects/{pid}/search", params={"q": "   "}).status_code == 422
    assert client.get(f"/api/projects/{pid}/search", params={"q": "zzz"}).json()["documents"] == []


def test_sets(client, project):
    pid = project["id"]
    s = client.post(f"/api/projects/{pid}/sets", json={"name": "Night shift"}).json()
    assert client.post(f"/api/projects/{pid}/sets", json={"name": "night SHIFT"}).status_code == 409

    members = [
        {"type": "document", "id": project["d1"]},
        {"type": "code", "id": project["code"]},
        {"type": "case", "id": project["case"]},
        {"type": "document", "id": project["d1"]},
    ]
    s = client.post(f"/api/sets/{s['id']}/members", json=members).json()
    assert [(m["type"], m["name"]) for m in s["members"]] == [
        ("document", "int1.txt"),
        ("case", "P1"),
        ("code", "Night work"),
    ]
    s = client.post(
        f"/api/sets/{s['id']}/members/remove", json=[{"type": "case", "id": project["case"]}]
    ).json()
    assert len(s["members"]) == 2

    # Deleting an item drops it from sets; deleting the set keeps the items.
    client.delete(f"/api/documents/{project['d1']}")
    assert client.get(f"/api/projects/{pid}/sets").json()[0]["members"] == [
        {"type": "code", "id": project["code"], "name": "Night work"}
    ]
    renamed = client.patch(f"/api/sets/{s['id']}", json={"name": "Nights"}).json()
    assert renamed["name"] == "Nights"
    assert client.delete(f"/api/sets/{s['id']}").status_code == 204
    assert client.get(f"/api/projects/{pid}/codes").json()[0]["name"] == "Night work"


def test_set_members_must_be_in_project(client, project):
    other = client.post("/api/projects", json={"name": "Other"}).json()["id"]
    s = client.post(f"/api/projects/{other}/sets", json={"name": "S"}).json()
    res = client.post(
        f"/api/sets/{s['id']}/members", json=[{"type": "code", "id": project["code"]}]
    )
    assert res.status_code == 422


def test_see_also_links(client, project):
    d1, d2 = project["d1"], project["d2"]
    res = client.post(
        f"/api/documents/{d1}/links",
        json={
            "start": 0,
            "end": 6,
            "target_document_id": d2,
            "target_start": 16,
            "target_end": 23,
            "note": " Contrast ",
        },
    )
    assert res.status_code == 201
    link = res.json()
    assert link["target_text"] == "Support"
    assert link["note"] == "Contrast"

    whole = client.post(
        f"/api/documents/{d1}/links", json={"start": 24, "end": 33, "target_document_id": d2}
    ).json()
    assert whole["target_text"] is None

    outgoing = client.get(f"/api/documents/{d1}/links").json()
    assert [(x["id"], x["direction"]) for x in outgoing] == [
        (link["id"], "outgoing"),
        (whole["id"], "outgoing"),
    ]
    incoming = client.get(f"/api/documents/{d2}/links").json()
    assert {x["direction"] for x in incoming} == {"incoming"}
    assert incoming[0]["source_document_name"] == "int1.txt"

    assert client.delete(f"/api/links/{whole['id']}").status_code == 204
    client.delete(f"/api/documents/{d2}")
    assert client.get(f"/api/documents/{d1}/links").json() == []


def test_link_validation(client, project):
    d1, d2 = project["d1"], project["d2"]
    url = f"/api/documents/{d1}/links"
    assert (
        client.post(url, json={"start": 5, "end": 5, "target_document_id": d2}).status_code == 422
    )
    assert (
        client.post(
            url, json={"start": 0, "end": 5, "target_document_id": d2, "target_start": 3}
        ).status_code
        == 422
    )
    assert (
        client.post(
            url,
            json={
                "start": 0,
                "end": 5,
                "target_document_id": d2,
                "target_start": 0,
                "target_end": 999,
            },
        ).status_code
        == 422
    )
    other = client.post("/api/projects", json={"name": "Other"}).json()["id"]
    files = [("files", ("x.txt", b"other text", "text/plain"))]
    foreign = client.post(f"/api/projects/{other}/documents", files=files).json()["imported"][0]
    assert (
        client.post(
            url, json={"start": 0, "end": 5, "target_document_id": foreign["id"]}
        ).status_code
        == 422
    )
