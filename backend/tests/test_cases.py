import pytest


@pytest.fixture
def project(client):
    pid = client.post("/api/projects", json={"name": "Study"}).json()["id"]
    files = [
        ("files", ("P1 interview.txt", b"one", "text/plain")),
        ("files", ("P2 interview.txt", b"two", "text/plain")),
    ]
    docs = client.post(f"/api/projects/{pid}/documents", files=files).json()["imported"]
    return {"id": pid, "docs": [d["id"] for d in docs]}


def _classification(client, pid, name="Participant", attributes=None):
    res = client.post(
        f"/api/projects/{pid}/classifications",
        json={"name": name, "attributes": attributes or []},
    )
    assert res.status_code == 201, res.json()
    return res.json()


def _attr_ids(classification):
    return {a["name"]: a["id"] for a in classification["attributes"]}


def test_classification_and_attributes(client, project):
    pid = project["id"]
    c = _classification(
        client, pid, attributes=[{"name": "Age", "type": "number"}, {"name": "Role"}]
    )
    assert [(a["name"], a["type"]) for a in c["attributes"]] == [
        ("Age", "number"),
        ("Role", "text"),
    ]

    assert (
        client.post(
            f"/api/projects/{pid}/classifications", json={"name": "participant"}
        ).status_code
        == 409
    )
    res = client.post(f"/api/classifications/{c['id']}/attributes", json={"name": "age"})
    assert res.status_code == 409
    res = client.post(
        f"/api/classifications/{c['id']}/attributes", json={"name": "Start", "type": "colour"}
    )
    assert res.status_code == 422

    start = client.post(
        f"/api/classifications/{c['id']}/attributes", json={"name": "Start", "type": "date"}
    ).json()
    renamed = client.patch(f"/api/attributes/{start['id']}", json={"name": "Start date"}).json()
    assert renamed["name"] == "Start date"
    client.patch(f"/api/classifications/{c['id']}", json={"name": "Person"})
    listed = client.get(f"/api/projects/{pid}/classifications").json()
    assert listed[0]["name"] == "Person"
    assert [a["name"] for a in listed[0]["attributes"]] == ["Age", "Role", "Start date"]


def test_case_values_and_files(client, project):
    pid, docs = project["id"], project["docs"]
    c = _classification(
        client, pid, attributes=[{"name": "Age", "type": "number"}, {"name": "Role"}]
    )
    ids = _attr_ids(c)
    case = client.post(
        f"/api/projects/{pid}/cases",
        json={"name": "P1", "classification_id": c["id"], "document_ids": [docs[0]]},
    ).json()
    assert case["document_ids"] == [docs[0]]

    res = client.put(
        f"/api/cases/{case['id']}/values", json={ids["Age"]: "34", ids["Role"]: "Nurse"}
    )
    assert res.json()["values"] == {str(ids["Age"]): "34", str(ids["Role"]): "Nurse"}

    bad = client.put(f"/api/cases/{case['id']}/values", json={ids["Age"]: "old"})
    assert bad.status_code == 422
    assert "Age" in bad.json()["detail"]

    cleared = client.put(f"/api/cases/{case['id']}/values", json={ids["Role"]: ""}).json()
    assert cleared["values"] == {str(ids["Age"]): "34"}

    linked = client.put(f"/api/cases/{case['id']}/documents", json=docs).json()
    assert sorted(linked["document_ids"]) == sorted(docs)

    # Deleting a file unlinks it from the case.
    client.delete(f"/api/documents/{docs[1]}")
    assert client.get(f"/api/projects/{pid}/cases").json()[0]["document_ids"] == [docs[0]]


def test_values_need_classification_and_reclassify_clears_them(client, project):
    pid = project["id"]
    case = client.post(f"/api/projects/{pid}/cases", json={"name": "Ward A"}).json()
    assert client.put(f"/api/cases/{case['id']}/values", json={"1": "x"}).status_code == 422

    first = _classification(client, pid, "Ward", [{"name": "Beds", "type": "number"}])
    second = _classification(client, pid, "Site", [{"name": "City"}])
    client.patch(f"/api/cases/{case['id']}", json={"classification_id": first["id"]})
    client.put(f"/api/cases/{case['id']}/values", json={_attr_ids(first)["Beds"]: "20"})

    moved = client.patch(f"/api/cases/{case['id']}", json={"classification_id": second["id"]})
    assert moved.json()["values"] == {}
    # An attribute from another classification is rejected.
    res = client.put(f"/api/cases/{case['id']}/values", json={_attr_ids(first)["Beds"]: "5"})
    assert res.status_code == 422

    unclassified = client.patch(f"/api/cases/{case['id']}", json={"unclassify": True}).json()
    assert unclassified["classification_id"] is None


def test_case_names_unique_and_cross_project_checks(client, project):
    pid = project["id"]
    client.post(f"/api/projects/{pid}/cases", json={"name": "P1"})
    assert client.post(f"/api/projects/{pid}/cases", json={"name": "p1"}).status_code == 409

    other = client.post("/api/projects", json={"name": "Other"}).json()["id"]
    foreign = _classification(client, other)
    res = client.post(
        f"/api/projects/{pid}/cases", json={"name": "P2", "classification_id": foreign["id"]}
    )
    assert res.status_code == 422
    res = client.post(
        f"/api/projects/{other}/cases", json={"name": "X", "document_ids": project["docs"]}
    )
    assert res.status_code == 422


def test_cases_from_documents(client, project):
    pid, docs = project["id"], project["docs"]
    c = _classification(client, pid)
    made = client.post(
        f"/api/projects/{pid}/cases/from-documents",
        json={"document_ids": docs, "classification_id": c["id"]},
    ).json()
    assert sorted(m["name"] for m in made) == ["P1 interview", "P2 interview"]
    assert all(m["classification_id"] == c["id"] for m in made)
    # Running again creates nothing new.
    again = client.post(f"/api/projects/{pid}/cases/from-documents", json={"document_ids": docs})
    assert again.json() == []


def test_delete_classification_unclassifies_cases(client, project):
    pid = project["id"]
    c = _classification(client, pid, attributes=[{"name": "Role"}])
    case = client.post(
        f"/api/projects/{pid}/cases", json={"name": "P1", "classification_id": c["id"]}
    ).json()
    client.put(f"/api/cases/{case['id']}/values", json={_attr_ids(c)["Role"]: "Nurse"})
    assert client.delete(f"/api/classifications/{c['id']}").status_code == 204
    listed = client.get(f"/api/projects/{pid}/cases").json()
    assert listed[0]["classification_id"] is None
    assert listed[0]["values"] == {}


def test_delete_case_keeps_files(client, project):
    pid = project["id"]
    case = client.post(
        f"/api/projects/{pid}/cases", json={"name": "P1", "document_ids": project["docs"]}
    ).json()
    assert client.delete(f"/api/cases/{case['id']}").status_code == 204
    assert len(client.get(f"/api/projects/{pid}/documents").json()) == 2


def test_import_spreadsheet(client, project):
    pid = project["id"]
    existing = client.post(f"/api/projects/{pid}/cases", json={"name": "p1"}).json()
    sheet = (
        "Participant,Age,Role,Started\n"
        "P1,34,Nurse,2024-05-01\n"
        "P2,51,,01/02/2020\n"
        ",9,x,\n"
        "P3,old,HCA,\n"
    )
    res = client.post(
        f"/api/projects/{pid}/cases/import",
        data={"classification_name": "Participant"},
        files={"file": ("people.csv", sheet.encode(), "text/csv")},
    )
    assert res.status_code == 200, res.json()
    body = res.json()
    assert (body["cases_created"], body["cases_updated"]) == (2, 1)
    assert body["attributes_created"] == ["Age", "Role", "Started"]
    types = {a["name"]: a["type"] for a in body["classification"]["attributes"]}
    # "old" in the Age column makes it text, so P3 imports cleanly.
    assert types == {"Age": "text", "Role": "text", "Started": "date"}
    assert body["errors"] == ["Row 4: no case name"]

    ids = _attr_ids(body["classification"])
    cases = {c["name"]: c for c in client.get(f"/api/projects/{pid}/cases").json()}
    assert cases["p1"]["id"] == existing["id"]
    assert cases["p1"]["values"][str(ids["Role"])] == "Nurse"
    assert cases["P2"]["values"] == {str(ids["Age"]): "51", str(ids["Started"]): "2020-02-01"}

    # A second import into the same classification reuses attributes and reports bad values.
    client.post(
        f"/api/classifications/{body['classification']['id']}/attributes",
        json={"name": "Years", "type": "number"},
    )
    res = client.post(
        f"/api/projects/{pid}/cases/import",
        data={"classification_name": "participant"},
        files={"file": ("more.csv", b"Participant,Years\nP2,ten\nP4,3\n", "text/csv")},
    ).json()
    assert res["attributes_created"] == []
    assert res["errors"] == ['Row 2, Years: "ten" is not a number']
    assert (res["cases_created"], res["cases_updated"]) == (1, 1)


def test_import_rejects_bad_file(client, project):
    res = client.post(
        f"/api/projects/{project['id']}/cases/import",
        data={"classification_name": "Participant"},
        files={"file": ("people.pdf", b"%PDF", "application/pdf")},
    )
    assert res.status_code == 422
