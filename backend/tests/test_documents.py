from pathlib import Path

from tests.samples import make_docx, make_pdf


def _project(client) -> int:
    return client.post("/api/projects", json={"name": "Study"}).json()["id"]


def test_import_list_get_and_delete(client):
    pid = _project(client)
    files = [
        ("files", ("b-notes.txt", b"Hello\r\nworld", "text/plain")),
        ("files", ("a-interview.docx", make_docx(["Para"]), "application/octet-stream")),
        ("files", ("c-paper.pdf", make_pdf(["Page"]), "application/pdf")),
    ]
    res = client.post(f"/api/projects/{pid}/documents", files=files)
    assert res.status_code == 201
    body = res.json()
    assert body["failed"] == []
    assert [d["kind"] for d in body["imported"]] == ["txt", "docx", "pdf"]

    listed = client.get(f"/api/projects/{pid}/documents").json()
    assert [d["name"] for d in listed] == ["a-interview.docx", "b-notes.txt", "c-paper.pdf"]
    assert "content" not in listed[0]

    txt_id = body["imported"][0]["id"]
    doc = client.get(f"/api/documents/{txt_id}").json()
    assert doc["content"] == "Hello\nworld"

    stored = list(Path(client.app.state.settings.storage_dir).rglob("*.txt"))
    assert len(stored) == 1
    assert client.delete(f"/api/documents/{txt_id}").status_code == 204
    assert not stored[0].exists()
    assert client.get(f"/api/documents/{txt_id}").status_code == 404


def test_partial_failure_keeps_good_files(client):
    pid = _project(client)
    files = [
        ("files", ("ok.txt", b"Fine", "text/plain")),
        ("files", ("pic.png", b"\x89PNG", "image/png")),
    ]
    body = client.post(f"/api/projects/{pid}/documents", files=files).json()
    assert [d["name"] for d in body["imported"]] == ["ok.txt"]
    assert body["failed"][0]["name"] == "pic.png"
    assert "Unsupported" in body["failed"][0]["error"]


def test_all_failed_is_422(client):
    pid = _project(client)
    res = client.post(
        f"/api/projects/{pid}/documents", files=[("files", ("x.txt", b"  ", "text/plain"))]
    )
    assert res.status_code == 422
    assert res.json()["detail"][0]["name"] == "x.txt"


def test_size_limit(client):
    pid = _project(client)
    big = b"a" * (1024 * 1024 + 1)
    res = client.post(f"/api/projects/{pid}/documents", files=[("files", ("big.txt", big))])
    assert res.status_code == 422
    assert "over 1 MB" in res.json()["detail"][0]["error"]


def test_filename_path_is_stripped(client):
    pid = _project(client)
    files = [
        ("files", ("../../etc/evil.txt", b"x", "text/plain")),
        ("files", ("C:\\Users\\me\\win.txt", b"y", "text/plain")),
    ]
    body = client.post(f"/api/projects/{pid}/documents", files=files).json()
    assert [d["name"] for d in body["imported"]] == ["evil.txt", "win.txt"]


def test_unknown_project_is_404(client):
    res = client.post("/api/projects/99/documents", files=[("files", ("a.txt", b"x"))])
    assert res.status_code == 404
    assert client.get("/api/projects/99/documents").status_code == 404
