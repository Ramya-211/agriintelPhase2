import pytest
from app.db import pool
from app.db.repositories import alerts as arepo
from app.alerts import engine
from tests.helpers import register
from tests.wx_helpers import LAT, LON, ago, store

PROFILE = {"name": "Alert Farm", "state": "Punjab", "latitude": LAT, "longitude": LON, "current_crop": "rice", "irrigation": "Canal", "season": "Kharif",
           "area_ha": 2, "soil_type": "Loamy", "soil_ph": 6.5, "nitrogen": 90, "phosphorus": 42, "potassium": 43}


@pytest.fixture
def farmed(client):
    register(client)
    assert client.put("/api/farm", json=PROFILE).status_code == 200
    return client


def farm_row():
    return pool.fetch_one("SELECT * FROM farm_profiles")


def user_row():
    return pool.fetch_one("SELECT * FROM users")


def run():
    return engine.evaluate(user_row(), __import__("app.db.repositories.farms", fromlist=["x"]).get(farm_row()["id"]))


def alerts_list(c, **q):
    return c.get("/api/alerts", params=q).json()


def test_requires_login_and_farm(client):
    for m, p in (("get", "/api/alerts"), ("post", "/api/alerts/evaluate"), ("get", "/api/alerts/1"), ("post", "/api/alerts/1/read"), ("post", "/api/alerts/1/resolve")):
        assert getattr(client, m)(p).status_code == 401
    register(client)
    assert client.get("/api/alerts").json()["error"]["code"] == "farm_profile_required"


def test_no_weather_data_means_no_weather_alerts_and_says_why(farmed):
    r = farmed.post("/api/alerts/evaluate").json()
    assert any(s["scope"] == "weather" and s["reason"] == "no_weather_snapshot" for s in r["skipped"])
    assert all(not a["dedupe_key"].startswith("wx:") for a in alerts_list(farmed)["items"])


def test_weather_alert_has_full_structure_and_evidence(farmed):
    sid = store(farm_row(), rain=[130.0] + [1.0] * 6)
    r = farmed.post("/api/alerts/evaluate").json()
    assert r["counts"]["created"] >= 1
    a = next(x for x in alerts_list(farmed)["items"] if x["dedupe_key"] == "wx:heavy_rain")
    assert a["severity"] == "high" and a["category"] == "weather" and a["advisory"] is True
    assert a["title"] and a["what_happened"] and a["why_it_matters"] and a["what_you_could_consider"]
    assert a["evidence"][0]["precipitation_sum_mm"] == 130.0 and a["threshold"]["value"] == 115.6
    assert a["source"]["type"] == "weather_snapshot" and a["source"]["id"] == sid and a["source_refs"]["weather_snapshot_id"] == sid
    assert a["created_at"].endswith("Z") and a["is_read"] is False and a["is_resolved"] is False and a["rule_id"] == "weather.heavy_rain"
    assert "guarantee" not in a["what_you_could_consider"].lower() and "will " not in a["what_you_could_consider"].lower()


def test_dedup_same_condition_does_not_duplicate(farmed):
    store(farm_row(), rain=[130.0] + [1.0] * 6)
    farmed.post("/api/alerts/evaluate")
    again = farmed.post("/api/alerts/evaluate").json()
    n = pool.fetch_one("SELECT COUNT(*) n FROM alerts WHERE dedupe_key='wx:heavy_rain'")["n"]
    assert n == 1 and any(u["key"] == "wx:heavy_rain" for u in again["unchanged"]) and not again["created"]


def test_unique_index_blocks_second_open_alert(farmed):
    store(farm_row(), rain=[130.0] + [1.0] * 6); farmed.post("/api/alerts/evaluate")
    with pytest.raises(Exception):
        pool.execute("INSERT INTO alerts (farm_id, category, priority, title, what_text, why_text, action_text, dedupe_key) VALUES (%s,'weather','low','x','x','x','x','wx:heavy_rain')", (farm_row()["id"],))


def test_severity_change_updates_and_escalation_marks_unread(farmed):
    store(farm_row(), rain=[70.0] + [1.0] * 6)
    farmed.post("/api/alerts/evaluate")
    aid = next(x for x in alerts_list(farmed)["items"] if x["dedupe_key"] == "wx:heavy_rain")["id"]
    assert farmed.post(f"/api/alerts/{aid}/read").json()["is_read"] is True
    store(farm_row(), rain=[210.0] + [1.0] * 6)
    r = farmed.post("/api/alerts/evaluate").json()
    assert any(e["key"] == "wx:heavy_rain" for e in r["escalated"])
    a = farmed.get(f"/api/alerts/{aid}").json()
    assert a["id"] == aid and a["severity"] == "critical" and a["is_read"] is False and a["updated_at"] is not None
    assert [h["event"] for h in a["history"]] == ["created", "read", "escalated"]
    store(farm_row(), rain=[120.0] + [1.0] * 6)                      # drops to high: updated, not escalated
    assert any(e["key"] == "wx:heavy_rain" for e in farmed.post("/api/alerts/evaluate").json()["updated"])
    assert farmed.get(f"/api/alerts/{aid}").json()["history"][-1]["event"] == "updated"


def test_condition_cleared_on_fresh_data_auto_resolves(farmed):
    store(farm_row(), rain=[130.0] + [1.0] * 6); farmed.post("/api/alerts/evaluate")
    store(farm_row(), rain=1.0)
    r = farmed.post("/api/alerts/evaluate").json()
    assert any(x["key"] == "wx:heavy_rain" for x in r["resolved"])
    a = alerts_list(farmed, state="resolved")["items"][0]
    assert a["resolved_reason"] == "auto" and a["is_resolved"]
    assert not any(x["dedupe_key"] == "wx:heavy_rain" for x in alerts_list(farmed)["items"])
    assert farmed.get(f"/api/alerts/{a['id']}").json()["history"][-1]["detail"]["reason"] == "condition_cleared"


def test_stale_snapshot_creates_nothing_and_resolves_nothing(farmed):
    store(farm_row(), rain=[130.0] + [1.0] * 6); farmed.post("/api/alerts/evaluate")
    pool.execute("UPDATE weather_records SET fetched_at = DATE_SUB(UTC_TIMESTAMP(), INTERVAL 10 HOUR)")
    store_old = store(farm_row(), fetched_at=ago(hours=9), rain=1.0)       # newer-but-still-stale snapshot showing no risk
    r = farmed.post("/api/alerts/evaluate").json()
    assert any(s["scope"] == "weather" and s["reason"] == "weather_snapshot_too_old" for s in r["skipped"])
    assert any(x["dedupe_key"] == "wx:heavy_rain" for x in alerts_list(farmed)["items"])     # unknown is not "cleared"


def test_snapshot_for_other_location_not_used(farmed):
    store(farm_row(), lat=12.97, lon=77.59, rain=[130.0] + [1.0] * 6)
    r = farmed.post("/api/alerts/evaluate").json()
    assert not r["created"] or all(not c["key"].startswith("wx:") for c in r["created"])


def test_fertilizer_alert_created_with_source_run(farmed):
    farmed.post("/api/fertilizer/analyze", json={"crop": "rice", "N": 0, "P": 42, "K": 43})
    a = next((x for x in alerts_list(farmed)["items"] if x["dedupe_key"] == "fert:N"), None)
    assert a is not None and a["category"] == "fertilizer" and a["source"]["type"] == "analysis" and a["source_refs"]["analysis_run_id"]
    assert a["severity"] == "high"                      # N=0 is below the crop's P10


def test_fertilizer_alert_rule_thresholds_and_resolution(farmed):
    from app.ml import registry
    ref = registry.json_asset("nutrient_reference.json")["crops"]["rice"]["N"]
    just_below = ref["p25"] - 0.5
    farmed.post("/api/fertilizer/analyze", json={"crop": "rice", "N": just_below, "P": 42, "K": 43})
    a = next(x for x in alerts_list(farmed)["items"] if x["dedupe_key"] == "fert:N")
    assert a["severity"] == ("high" if just_below < ref["p10"] else "medium") and "below" in a["title"]
    farmed.post("/api/fertilizer/analyze", json={"crop": "rice", "N": max(ref["p10"] - 5, 0) if ref["p10"] > 5 else 0, "P": 42, "K": 43})
    a2 = next(x for x in alerts_list(farmed)["items"] if x["dedupe_key"] == "fert:N")
    assert a2["id"] == a["id"] and a2["severity"] in ("medium", "high")                      # same open alert, updated
    farmed.post("/api/fertilizer/analyze", json={"crop": "rice", "N": ref["median"], "P": 42, "K": 43})
    assert not any(x["dedupe_key"] == "fert:N" for x in alerts_list(farmed)["items"])      # condition cleared by a newer analysis
    assert any(x["dedupe_key"] == "fert:N" and x["resolved_reason"] == "auto" for x in alerts_list(farmed, state="resolved")["items"])


def test_crop_mismatch_info_alert_and_resolution(farmed):
    farmed.put("/api/farm", json={"current_crop": "mango"})
    farmed.post("/api/crops/analyze", json={"N": 90, "P": 42, "K": 43, "temperature": 21, "humidity": 82, "ph": 6.5, "rainfall": 203})
    a = next(x for x in alerts_list(farmed)["items"] if x["dedupe_key"] == "crop:mismatch")
    assert a["severity"] == "info" and a["category"] == "crop" and "vote share" in a["what_happened"] and "calibrated" in a["why_it_matters"]
    assert a["threshold"]["probability_semantics"].startswith("random_forest_vote_share")
    farmed.put("/api/farm", json={"current_crop": "rice"})
    farmed.post("/api/alerts/evaluate")
    assert not any(x["dedupe_key"] == "crop:mismatch" for x in alerts_list(farmed)["items"])


def test_farm_profile_alerts_no_coordinates_and_incomplete(client):
    register(client); client.put("/api/farm", json={"name": "Bare"})
    r = client.post("/api/alerts/evaluate").json()
    keys = {c["key"] for c in r["created"]}
    assert {"farm:no_coordinates", "farm:profile_incomplete"} <= keys
    client.put("/api/farm", json={"latitude": LAT, "longitude": LON})
    client.post("/api/alerts/evaluate")
    assert not any(x["dedupe_key"] == "farm:no_coordinates" for x in alerts_list(client)["items"])


def test_filter_sort_pagination_read_resolve_history(farmed):
    store(farm_row(), rain=[130.0] + [1.0] * 6, tmax=[41.0] + [30.0] * 6, gust=[63.0] + [10.0] * 6)
    farmed.post("/api/alerts/evaluate")
    items = alerts_list(farmed)["items"]
    sev_order = [i["severity"] for i in items]
    rank = {"critical": 4, "high": 3, "medium": 2, "low": 1, "info": 0}
    assert [rank[s] for s in sev_order] == sorted([rank[s] for s in sev_order], reverse=True)
    assert all(i["category"] == "weather" for i in alerts_list(farmed, category="weather")["items"])
    assert {i["severity"] for i in alerts_list(farmed, severity="high")["items"]} == {"high"}
    assert alerts_list(farmed, limit=1)["items"][0]["id"] == items[0]["id"] and alerts_list(farmed, limit=1, offset=1)["items"][0]["id"] != items[0]["id"]
    new = alerts_list(farmed, sort="newest")["items"]; old = alerts_list(farmed, sort="oldest")["items"]
    assert new[0]["id"] == old[-1]["id"]
    target = items[0]["id"]
    assert farmed.post(f"/api/alerts/{target}/read").json()["is_read"]
    assert target not in [i["id"] for i in alerts_list(farmed, unread="true")["items"]]
    res = farmed.post(f"/api/alerts/{target}/resolve").json()
    assert res["is_resolved"] and res["resolved_reason"] == "user" and res["resolved_at"].endswith("Z")
    assert target not in [i["id"] for i in alerts_list(farmed)["items"]]
    assert target in [i["id"] for i in alerts_list(farmed, state="resolved")["items"]]
    assert target in [i["id"] for i in alerts_list(farmed, state="all")["items"]]
    assert farmed.post(f"/api/alerts/{target}/resolve").json()["resolved_at"] == res["resolved_at"]       # idempotent
    assert farmed.get("/api/alerts?sort=bogus").status_code == 422 and farmed.get("/api/alerts?severity=urgent").status_code == 422
    assert alerts_list(farmed)["counts"]["open"] == len(items) - 1


def test_manually_resolved_alert_is_suppressed_unless_it_worsens(farmed):
    store(farm_row(), rain=[130.0] + [1.0] * 6); farmed.post("/api/alerts/evaluate")
    aid = next(x for x in alerts_list(farmed)["items"] if x["dedupe_key"] == "wx:heavy_rain")["id"]
    farmed.post(f"/api/alerts/{aid}/resolve")
    r = farmed.post("/api/alerts/evaluate").json()
    assert any(s["key"] == "wx:heavy_rain" for s in r["suppressed"]) and not any(x["dedupe_key"] == "wx:heavy_rain" for x in alerts_list(farmed)["items"])
    store(farm_row(), rain=[210.0] + [1.0] * 6)
    assert any(c["key"] == "wx:heavy_rain" for c in farmed.post("/api/alerts/evaluate").json()["created"])     # worse -> comes back


def test_cross_user_alert_access_blocked(farmed, make_client):
    store(farm_row(), rain=[130.0] + [1.0] * 6); farmed.post("/api/alerts/evaluate")
    aid = alerts_list(farmed)["items"][0]["id"]
    other = make_client(); register(other, "o@example.com", "O"); other.put("/api/farm", json={"name": "Other"})
    assert other.get(f"/api/alerts/{aid}").status_code == 404
    assert other.post(f"/api/alerts/{aid}/read").status_code == 404
    assert other.post(f"/api/alerts/{aid}/resolve").status_code == 404
    assert alerts_list(other)["total"] == 0 or all(i["id"] != aid for i in alerts_list(other, state="all")["items"])
    a = farmed.get(f"/api/alerts/{aid}").json()
    assert a["is_read"] is False and a["is_resolved"] is False                              # untouched
    assert other.post("/api/alerts/evaluate").status_code == 200
    assert arepo.get_full(pool.fetch_one("SELECT id FROM farm_profiles WHERE name='Other'")["id"], aid) is None


def test_demo_flag_propagates_to_alerts(farmed):
    pool.execute("UPDATE users SET is_demo = 1")
    store(farm_row(), rain=[130.0] + [1.0] * 6); farmed.post("/api/alerts/evaluate")
    assert all(i["is_demo"] for i in alerts_list(farmed)["items"])


def test_alert_engine_failure_never_fails_an_analysis(farmed, monkeypatch):
    monkeypatch.setattr(engine, "evaluate", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    r = farmed.post("/api/fertilizer/analyze", json={"crop": "rice", "N": 5, "P": 42, "K": 43})
    assert r.status_code == 200 and farmed.get("/api/history").json()["total"] == 1


def test_phase3_repository_contract_still_works(farmed):
    fid = farm_row()["id"]
    aid, created = arepo.upsert_open(fid, "farm", "low", "t", "w", "y", "a", "legacy:key")
    assert created and arepo.upsert_open(fid, "farm", "low", "t", "w", "y", "a", "legacy:key") == (aid, False)
    assert arepo.resolve_by_key(fid, "legacy:key") == 1


def test_migration_003_is_applied_and_backward_compatible():
    from app.db import migrate
    assert migrate.pending() == []
    cols = {r["COLUMN_NAME"] for r in pool.fetch_all("SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'alerts'")}
    assert {"rule_id", "evidence_json", "updated_at", "resolved_reason"} <= cols
    assert pool.fetch_one("SELECT COUNT(*) n FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'alert_events'")["n"] == 1


def test_deleting_an_alert_cascades_its_events(farmed):
    store(farm_row(), rain=[130.0] + [1.0] * 6); farmed.post("/api/alerts/evaluate")
    assert pool.fetch_one("SELECT COUNT(*) n FROM alert_events")["n"] >= 1
    pool.execute("DELETE FROM alerts")
    assert pool.fetch_one("SELECT COUNT(*) n FROM alert_events")["n"] == 0
