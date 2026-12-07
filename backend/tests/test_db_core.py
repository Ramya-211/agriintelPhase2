import pytest
from mysql.connector import errors
from app.db import pool, migrate
from app.db.repositories import users, farms, models
from app.farm import completeness
from tests.helpers import make_user_and_farm


# ---------- migrations ----------
def test_migrations_are_idempotent():
    assert migrate.migrate() == []


def test_pending_reports_unapplied_migrations(tmp_path, monkeypatch):
    assert migrate.pending() == []
    (tmp_path / "001_init.sql").write_text("SELECT 1;"); (tmp_path / "999_new.sql").write_text("SELECT 1;")
    monkeypatch.setattr(migrate, "MIGRATIONS_DIR", tmp_path)
    assert migrate.pending() == ["999_new.sql"]


def test_modified_applied_migration_is_rejected(tmp_path, monkeypatch):
    f = tmp_path / "001_init.sql"
    f.write_text("SELECT 1;")
    monkeypatch.setattr(migrate, "MIGRATIONS_DIR", tmp_path)
    with pytest.raises(RuntimeError, match="modified"):
        migrate.migrate()


def test_all_expected_tables_exist():
    names = {r[next(iter(r))] for r in pool.fetch_all("SHOW FULL TABLES")}
    expected = {"users", "farm_profiles", "model_metadata", "analysis_runs", "crop_analyses", "yield_predictions",
                "fertilizer_analyses", "weather_records", "farm_health_snapshots", "alerts", "reference_crop_yield",
                "chat_conversations", "chat_messages", "knowledge_documents", "knowledge_chunks", "intelligence_history"}
    assert expected <= names


# ---------- users ----------
def test_user_create_and_lookup_case_insensitive(user):
    assert users.get_by_email("FARMER@Example.com")["id"] == user


def test_duplicate_email_rejected(user):
    with pytest.raises(users.DuplicateEmail):
        users.create("Farmer@example.com", "Again", "hash")


def test_sql_injection_in_email_is_inert(user):
    assert users.get_by_email("x' OR '1'='1") is None
    assert users.get_by_email("farmer@example.com'; DROP TABLE users; --") is None
    assert users.get_by_id(user) is not None  # table still there


# ---------- farm profile ----------
def test_farm_upsert_create_then_partial_update(user):
    f = farms.upsert(user, {"name": "A", "soil_ph": 6.5, "latitude": 17.38, "longitude": 78.48}, 40)
    assert f["soil_ph"] == 6.5 and f["completeness_pct"] == 40
    f2 = farms.upsert(user, {"area_ha": 3.5}, 50)
    assert f2["name"] == "A" and f2["area_ha"] == 3.5 and f2["id"] == f["id"]  # untouched fields preserved


def test_farm_requires_name_on_create(user):
    with pytest.raises(ValueError, match="name"):
        farms.upsert(user, {"area_ha": 2}, 10)


def test_farm_rejects_unknown_columns(user):
    with pytest.raises(ValueError, match="Unknown"):
        farms.upsert(user, {"name": "A", "user_id; DROP TABLE users": 1}, 10)


@pytest.mark.parametrize("bad", [{"latitude": 123}, {"longitude": -200}, {"soil_ph": 15}, {"area_ha": 0}, {"nitrogen": -1}])
def test_farm_check_constraints(user, bad):
    with pytest.raises(errors.DatabaseError):
        farms.upsert(user, {"name": "A", **bad}, 10)


def test_user_can_own_several_farms_and_upsert_updates_in_place(farm, user):
    """Migration 005 replaced the one-farm-per-user key: several farms are allowed, and upsert still edits the selected one."""
    pool.execute("INSERT INTO farm_profiles (user_id, name) VALUES (%s, 'second')", (user,))
    assert pool.fetch_one("SELECT COUNT(*) n FROM farm_profiles WHERE user_id = %s", (user,))["n"] == 2
    farms.upsert(user, {"name": "Renamed"}, 10)
    assert pool.fetch_one("SELECT COUNT(*) n FROM farm_profiles WHERE user_id = %s", (user,))["n"] == 2


# ---------- completeness (pure) ----------
def test_completeness_empty_and_full():
    assert completeness.compute({})["pct"] == 0
    full = dict(name="F", state="Punjab", latitude=1, longitude=1, area_ha=2, soil_type="loam", soil_ph=6.5,
                nitrogen=1, phosphorus=1, potassium=1, irrigation="drip", current_crop="rice", season="Kharif")
    r = completeness.compute(full)
    assert r["pct"] == 100 and r["missing"] == []


def test_completeness_partial_lists_unlocks():
    r = completeness.compute({"name": "F", "latitude": 1})  # longitude missing -> coordinates incomplete
    assert r["pct"] == 10
    assert any(m["key"] == "coordinates" and "weather" in m["unlocks"] for m in r["missing"])


# ---------- model metadata ----------
def test_only_one_active_model_per_task():
    m1 = models.register("crop", "RandomForest", "v1", "2026-01-01 00:00:00", "a" * 64, {"accuracy": 0.9}, {}, "ml/a.joblib")
    m2 = models.register("crop", "RandomForest", "v2", "2026-02-01 00:00:00", "b" * 64, {"accuracy": 0.95}, {}, "ml/b.joblib")
    assert models.get_active("crop")["id"] == m2 and models.get(m1)["metrics_json"] == {"accuracy": 0.9}


def test_re_registering_same_version_updates_not_duplicates():
    a = models.register("yield", "HGB", "v1", "2026-01-01 00:00:00", "a" * 64, {"r2": 0.5}, {}, "p")
    b = models.register("yield", "HGB", "v1", "2026-01-02 00:00:00", "c" * 64, {"r2": 0.6}, {}, "p")
    assert a == b and models.get(a)["metrics_json"]["r2"] == 0.6


# ---------- cascade & persistence ----------
def test_deleting_user_cascades_everything(farm, user):
    from app.db.repositories import analyses, alerts, chat
    analyses.create(user, farm["id"], "crop", None, {"n": 1}, {"ok": 1}, None, "Rice — 90%", {"top_crop": "rice", "top_confidence": 0.9})
    alerts.upsert_open(farm["id"], "farm", "low", "t", "w", "y", "a", "k1")
    chat.create_conversation(user)
    users.delete(user)
    for t in ("farm_profiles", "analysis_runs", "crop_analyses", "alerts", "chat_conversations"):
        assert pool.fetch_one(f"SELECT COUNT(*) AS n FROM {t}")["n"] == 0, t


def test_data_persists_across_a_fresh_connection_pool(user):
    pool.reset_pool()  # simulates an app restart
    assert users.get_by_id(user)["email"] == "farmer@example.com"
