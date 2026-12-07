from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_health_ok():
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_unknown_route_uses_structured_error():
    r = client.get("/api/nope")
    assert r.status_code == 404
    body = r.json()["error"]
    assert body["code"] == "http_error" and "message" in body


def test_settings_have_no_default_secrets(monkeypatch):
    from app.config import Settings
    for var in ("JWT_SECRET", "DB_PASSWORD", "LLM_API_KEY"):
        monkeypatch.delenv(var, raising=False)  # test env injects a per-run secret; we are checking the code defaults
    s = Settings(_env_file=None)
    assert s.jwt_secret == "" and s.db_password == "" and s.llm_api_key == ""
