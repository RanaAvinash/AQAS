from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_health_reports_ok(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["database"] is True
    assert body["ai_available"] is False


def test_ai_needs_flag_and_key(tmp_path):
    url = f"sqlite:///{tmp_path / 'ai.db'}"
    assert not Settings(database_url=url, ai_enabled=True).ai_available
    assert not Settings(database_url=url, anthropic_api_key="k").ai_available
    settings = Settings(database_url=url, ai_enabled=True, anthropic_api_key="k")
    with TestClient(create_app(settings)) as c:
        assert c.get("/api/health").json()["ai_available"] is True
