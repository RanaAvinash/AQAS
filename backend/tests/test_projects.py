def test_create_list_and_get_project(client):
    body = {"name": "  Nurses interviews ", "description": "Pilot"}
    res = client.post("/api/projects", json=body)
    assert res.status_code == 201
    project = res.json()
    assert project["name"] == "Nurses interviews"

    listed = client.get("/api/projects").json()
    assert [p["id"] for p in listed] == [project["id"]]

    assert client.get(f"/api/projects/{project['id']}").json()["description"] == "Pilot"


def test_rejects_empty_name(client):
    assert client.post("/api/projects", json={"name": ""}).status_code == 422


def test_missing_project_is_404(client):
    assert client.get("/api/projects/999").status_code == 404
