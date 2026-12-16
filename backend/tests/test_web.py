from fastapi.testclient import TestClient

from app import cli
from app.config import Settings
from app.main import create_app


def make_web_dir(tmp_path):
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<html>AQAS app</html>")
    (web / "assets" / "app.js").write_text("console.log('hi')")
    (tmp_path / "secret.txt").write_text("outside")
    return web


def settings(tmp_path, web_dir):
    return Settings(
        database_url=f"sqlite:///{tmp_path / 'test.db'}",
        storage_dir=tmp_path / "storage",
        web_dir=web_dir,
    )


def test_serves_web_app_and_api_from_one_process(tmp_path):
    app = create_app(settings(tmp_path, make_web_dir(tmp_path)))
    assert app.state.web_app_served
    with TestClient(app) as client:
        assert client.get("/").text == "<html>AQAS app</html>"
        assert client.get("/assets/app.js").text == "console.log('hi')"
        # Unknown paths are the web app's own routes.
        page = client.get("/projects/3")
        assert page.text == "<html>AQAS app</html>"
        assert page.headers["cache-control"] == "no-cache"
        # The API is untouched, and unknown API paths stay JSON 404s.
        assert client.get("/api/health").json()["status"] == "ok"
        missing = client.get("/api/nope")
        assert missing.status_code == 404
        assert missing.json() == {"detail": "Not found"}
        # No escaping the web folder.
        assert "outside" not in client.get("/../secret.txt").text
        assert "outside" not in client.get("/%2e%2e/secret.txt").text


def test_no_web_app_when_not_built(tmp_path):
    app = create_app(settings(tmp_path, tmp_path / "missing"))
    assert not app.state.web_app_served
    with TestClient(app) as client:
        assert client.get("/").status_code == 404
        assert client.get("/api/health").status_code == 200


def test_cli_keeps_data_in_the_data_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("AQAS_DATABASE_URL", raising=False)
    monkeypatch.delenv("AQAS_STORAGE_DIR", raising=False)
    data = tmp_path / "My AQAS"
    s = cli.build_settings(data)
    assert s.database_url == f"sqlite:///{(data / 'aqas.db').as_posix()}"
    assert s.storage_dir == data / "storage"


def test_cli_respects_configured_values(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AQAS_DATABASE_URL", "sqlite:///elsewhere.db")
    data = tmp_path / "data"
    data.mkdir()
    (data / ".env").write_text("AQAS_STORAGE_DIR=/srv/files\nAQAS_AI_ENABLED=true\n")
    s = cli.build_settings(data)
    assert s.database_url == "sqlite:///elsewhere.db"
    assert str(s.storage_dir) == "/srv/files"
    assert s.ai_enabled


def test_cli_stops_when_port_is_taken(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "port_in_use", lambda host, port: True)
    monkeypatch.setattr(cli, "is_aqas", lambda url: False)
    assert cli.main(["--data-dir", str(tmp_path / "d"), "--no-browser"]) == 1
    assert "already used by another program" in capsys.readouterr().err


def test_cli_opens_a_running_aqas_instead_of_failing(tmp_path, monkeypatch, capsys):
    opened = []
    monkeypatch.setattr(cli, "port_in_use", lambda host, port: True)
    monkeypatch.setattr(cli, "is_aqas", lambda url: True)
    monkeypatch.setattr(cli.webbrowser, "open", opened.append)
    assert cli.main(["--data-dir", str(tmp_path / "d")]) == 0
    assert opened == ["http://localhost:8765"]
    assert "already running" in capsys.readouterr().out
