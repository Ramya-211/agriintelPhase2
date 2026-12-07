import os

# Must be set before app.config is imported: tests never touch the real database.
os.environ["DB_NAME"] = "agriintel_test"
import secrets as _secrets
os.environ["JWT_SECRET"] = _secrets.token_urlsafe(48)  # per-run test secret, never a real one

import pytest
from app.db import pool, migrate

TABLES_DROP_ORDER = [
    "intelligence_history", "alert_events", "chat_messages", "chat_conversations", "knowledge_chunks", "knowledge_documents",
    "daily_tips", "crop_activities", "crop_cycles", "plots",
    "alerts", "farm_health_snapshots", "weather_records", "fertilizer_analyses", "yield_predictions", "crop_analyses",
    "analysis_runs", "model_metadata", "reference_crop_yield", "farm_profiles", "users", "schema_migrations",
]


def _drop_all():
    with pool.connection() as conn:
        pool.execute("SET FOREIGN_KEY_CHECKS = 0", conn=conn)
        pool.execute("DROP VIEW IF EXISTS intelligence_history", conn=conn)
        for t in TABLES_DROP_ORDER[1:]:
            pool.execute(f"DROP TABLE IF EXISTS {t}", conn=conn)
        pool.execute("SET FOREIGN_KEY_CHECKS = 1", conn=conn)


@pytest.fixture(scope="session", autouse=True)
def schema():
    pool.reset_pool()
    _drop_all()
    migrate.migrate()
    yield
    pool.reset_pool()


@pytest.fixture(autouse=True)
def clean():
    """Empty every data table before each test (schema_migrations and the view are left alone)."""
    with pool.connection() as conn:
        pool.execute("SET FOREIGN_KEY_CHECKS = 0", conn=conn)
        for t in TABLES_DROP_ORDER[1:-1]:
            pool.execute(f"TRUNCATE TABLE {t}", conn=conn)
        pool.execute("SET FOREIGN_KEY_CHECKS = 1", conn=conn)
    yield


@pytest.fixture
def user():
    from app.db.repositories import users
    uid = users.create("farmer@example.com", "Test Farmer", "hash")
    return uid


@pytest.fixture
def farm(user):
    from app.db.repositories import farms
    return farms.upsert(user, {"name": "Green Valley", "state": "Punjab"}, 15)


@pytest.fixture(autouse=True)
def reset_throttle():
    from app.auth.throttle import login_throttle
    login_throttle.clear_all()
    yield


@pytest.fixture
def client():
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)


@pytest.fixture
def make_client():
    """Factory for independent clients (separate cookie jars), e.g. two different users."""
    from fastapi.testclient import TestClient
    from app.main import app
    return lambda **kw: TestClient(app, **kw)
