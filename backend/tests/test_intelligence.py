import pytest
from app.db import pool
from app.intelligence import health
from tests.helpers import register
from tests.wx_helpers import LAT, LON, ago, store

FULL = {"name": "Intel Farm", "state": "Punjab", "latitude": LAT, "longitude": LON, "current_crop": "rice", "irrigation": "Canal", "season": "Kharif",
        "area_ha": 2, "soil_type": "Loamy", "soil_ph": 6.5, "nitrogen": 90, "phosphorus": 42, "potassium": 43}


@pytest.fixture
def authed(client):
    register(client); return client


@pytest.fixture
def farmed(authed):
    authed.put("/api/farm", json=FULL); return authed


def farm_row(): return pool.fetch_one("SELECT * FROM farm_profiles")


# ───────── health formula ─────────
REF = {"p10": 10.0, "p25": 20.0, "p75": 40.0, "p90": 50.0}


@pytest.mark.parametrize("v,score", [(20, 100), (30, 100), (40, 100), (15, 75), (10, 50), (0, 0), (-5, 0), (45, 75), (50, 50), (60, 0), (80, 0)])
def test_nutrient_score_boundaries(v, score):
    assert health.nutrient_score(v, REF) == score


def test_nutrient_score_degenerate_band_does_not_divide_by_zero():
    flat = {"p10": 20, "p25": 20, "p75": 20, "p90": 20}      # zero-width reference: fallback unit width of 1
    assert health.nutrient_score(19.5, flat) == 75.0 and health.nutrient_score(5, flat) == 0.0 and health.nutrient_score(20, flat) == 100.0


def comp(res, key): return next(c for c in res["components"] if c["key"] == key)


def test_complete_score_matches_the_documented_formula(farmed):
    store(farm_row(), tmax=32, rain=2)                                 # a fresh snapshot with no risks -> weather 100
    r = farmed.get("/api/farm-health").json()
    n, w, c = comp(r, "nutrient_fit"), comp(r, "weather_conditions"), comp(r, "profile_completeness")
    assert r["status"] == "complete" and r["coverage_pct"] == 100 and r["is_ml"] is False and "not a machine-learning prediction" in r["label"]
    assert w["score"] == 100 and c["score"] == 100.0
    expected = round((40 * n["score"] + 40 * w["score"] + 20 * c["score"]) / 100, 1)
    assert r["score"] == expected and r["formula_version"] == "health-v1"
    assert {k: comp(r, k)["weight"] for k in ("nutrient_fit", "weather_conditions", "profile_completeness")} == {"nutrient_fit": 40, "weather_conditions": 40, "profile_completeness": 20}
    assert abs(sum(x["points_contributed"] + x["points_lost"] for x in r["components"] if x["available"]) - 100) < 0.5
    y = comp(r, "yield_vs_baseline")
    assert y["available"] is False and y["score"] is None and "state-level reference" in y["reason"]


def test_weather_penalties_reduce_score_with_explanation(farmed):
    store(farm_row(), rain=[130.0] + [1.0] * 6, tmax=[41.0] + [30.0] * 6)       # high (30) + medium (15) heat
    w = comp(farmed.get("/api/farm-health").json(), "weather_conditions")
    assert w["score"] == 55.0 and {i["risk"] for i in w["inputs"]} >= {"heavy_rain", "heat"} and "cost 45 points" in w["explanation"].replace("cost 4", "cost 4")


def test_partial_when_weather_missing_and_nothing_scored_as_zero_or_perfect(farmed):
    r = farmed.get("/api/farm-health").json()
    assert r["status"] == "partial" and r["coverage_pct"] == 60
    w = comp(r, "weather_conditions")
    assert w["available"] is False and w["score"] is None and "Open the weather view" in w["reason"]
    n, c = comp(r, "nutrient_fit"), comp(r, "profile_completeness")
    assert r["score"] == round((40 * n["score"] + 20 * c["score"]) / 60, 1)           # re-normalised over the available weights only
    assert "Partial score" in r["message"] and r["missing"][0]["component"] == "weather_conditions"


def test_stale_weather_is_not_used_for_health(farmed):
    store(farm_row(), fetched_at=ago(hours=8))
    assert comp(farmed.get("/api/farm-health").json(), "weather_conditions")["available"] is False


def test_unavailable_when_no_agronomic_data(authed):
    authed.put("/api/farm", json={"name": "Bare"})
    r = authed.get("/api/farm-health").json()
    assert r["status"] == "unavailable" and r["score"] is None and r["coverage_pct"] == 0 and "enough data" in r["message"]
    assert comp(r, "nutrient_fit")["reason"].startswith("Missing from your profile")


def test_nutrient_fit_needs_all_four_inputs(authed):
    authed.put("/api/farm", json={"name": "F", "current_crop": "rice", "nitrogen": 80, "phosphorus": 40})
    n = comp(authed.get("/api/farm-health").json(), "nutrient_fit")
    assert n["available"] is False and "potassium" in n["reason"]


def test_snapshots_saved_only_for_valid_scores_and_dedup(authed, monkeypatch):
    authed.put("/api/farm", json={"name": "Bare"})
    r = authed.post("/api/farm-health/snapshots")
    assert r.status_code == 409 and r.json()["error"]["code"] == "health_unavailable"
    assert pool.fetch_one("SELECT COUNT(*) n FROM farm_health_snapshots")["n"] == 0
    authed.put("/api/farm", json=FULL)
    first = authed.post("/api/farm-health/snapshots").json()
    assert first["saved"] is True and first["health"]["status"] == "partial"
    again = authed.post("/api/farm-health/snapshots").json()
    assert again["saved"] is False and again["reason"] == "unchanged_recently" and again["snapshot_id"] == first["snapshot_id"]
    row = pool.fetch_one("SELECT * FROM farm_health_snapshots")
    assert row["formula_version"] == "health-v1" and float(row["score"]) == first["health"]["score"]


def test_history_has_only_real_points_and_comparable_delta(farmed):
    h = farmed.get("/api/farm-health/history").json()
    assert h["points"] == [] and h["latest_change"] is None
    farmed.post("/api/farm-health/snapshots")
    pool.execute("UPDATE farm_health_snapshots SET created_at = DATE_SUB(UTC_TIMESTAMP(), INTERVAL 3 HOUR)")
    farmed.put("/api/farm", json={"nitrogen": 5})
    farmed.post("/api/farm-health/snapshots")
    h = farmed.get("/api/farm-health/history").json()
    assert len(h["points"]) == 2 and h["points"][0]["score"] > h["points"][1]["score"] and h["latest_change"] < 0
    assert h["points"][0]["status"] == "partial" and h["points"][0]["created_at"].endswith("Z") and "nothing is interpolated" in h["note"]
    store(farm_row())                                                       # now a complete score: not comparable with the partial one
    farmed.post("/api/farm-health/snapshots")
    assert farmed.get("/api/farm-health/history").json()["latest_change"] is None
    assert farmed.get("/api/farm-health/history?days=0").status_code == 422


def test_health_endpoints_scoped_and_authenticated(client, farmed, make_client):
    farmed.post("/api/farm-health/snapshots")
    other = make_client(); register(other, "o@example.com", "O"); other.put("/api/farm", json={"name": "Other"})
    assert other.get("/api/farm-health/history").json()["points"] == []
    fresh = make_client()
    for m, p in (("get", "/api/farm-health"), ("post", "/api/farm-health/snapshots"), ("get", "/api/farm-health/history"), ("get", "/api/intelligence")):
        assert getattr(fresh, m)(p).status_code == 401


# ───────── intelligence overview ─────────
def card(r, cid): return next((c for c in r["insights"] if c["id"] == cid), None)


def test_incomplete_data_is_reported_honestly(authed):
    authed.put("/api/farm", json={"name": "Bare"})
    r = authed.get("/api/intelligence").json()
    assert r["is_complete"] is False and set(r["incomplete"]) >= {"farm profile", "weather", "nutrient analysis", "crop analysis", "yield forecast"}
    assert r["data_state"]["weather"]["state"] == "no_coordinates"
    assert card(r, "weather.no_location") and card(r, "nutrient.missing_data") and card(r, "crop.not_run") and card(r, "profile.incomplete")
    assert r["health"]["status"] == "unavailable" and r["health"]["score"] is None and r["recent_history"] == []
    for c in r["insights"]:
        assert {"finding", "priority", "why_it_matters", "suggested_action", "evidence", "reference"} <= set(c)


def test_cards_reference_real_records_and_carry_limits(farmed):
    store(farm_row(), rain=[130.0] + [1.0] * 6)
    c1 = farmed.post("/api/crops/analyze", json={"use_profile": True, "temperature": 21, "humidity": 82, "rainfall": 203}).json()
    y = farmed.post("/api/yield/analyze", json={"use_profile": True}).json()
    f = farmed.post("/api/fertilizer/analyze", json={"use_profile": True, "N": 5}).json()
    r = farmed.get("/api/intelligence").json()
    assert card(r, "crop.latest")["reference"]["id"] == c1["id"] and "not a calibrated likelihood" in card(r, "crop.latest")["why_it_matters"]
    yc = card(r, "yield.latest")
    assert yc["reference"]["id"] == y["id"] and "not a measurement or forecast for your own farm" in yc["why_it_matters"]
    nc = card(r, "nutrient.off_band")
    assert nc["reference"]["id"] == f["id"] and nc["method"] == "rule_based" and nc["evidence"][0]["nutrient"] == "N"
    wc = card(r, "weather.heavy_rain")
    assert wc["priority"] == "high" and wc["reference"]["type"] == "weather_snapshot" and wc["data_freshness"]["state"] == "recent"
    assert wc["evidence"][0]["threshold"]["value"] == 115.6 and wc["evidence"][0]["values"][0]["precipitation_sum_mm"] == 130.0
    assert r["data_state"]["weather"]["state"] == "recent" and r["alerts"]["counts"]["open"] >= 1
    ranks = {"critical": 4, "high": 3, "medium": 2, "low": 1, "info": 0}
    ps = [ranks[c["priority"]] for c in r["insights"]]
    assert ps == sorted(ps, reverse=True)
    assert [h["id"] for h in r["recent_history"]] == [f["id"], y["id"], c1["id"]] and r["recent_history"][0]["href"] == f"/api/history/{f['id']}"
    assert r["health"]["status"] == "complete" and all(c["advisory"] for c in r["insights"])


def test_stale_weather_gets_a_stale_card_not_risk_cards(farmed):
    store(farm_row(), fetched_at=ago(hours=9), rain=[130.0] + [1.0] * 6)
    r = farmed.get("/api/intelligence").json()
    assert card(r, "weather.stale") and card(r, "weather.heavy_rain") is None
    assert card(r, "weather.stale")["data_freshness"]["is_stale"] is True and r["data_state"]["weather"]["state"] == "cached"


def test_intelligence_never_calls_the_provider(farmed, monkeypatch):
    from app.weather import service
    monkeypatch.setattr(service, "get_provider", lambda: (_ for _ in ()).throw(AssertionError("provider called")))
    assert farmed.get("/api/intelligence").status_code == 200
    assert card(farmed.get("/api/intelligence").json(), "weather.none_retrieved")


def test_intelligence_is_isolated_per_user(farmed, make_client):
    farmed.post("/api/fertilizer/analyze", json={"use_profile": True})
    other = make_client(); register(other, "o@example.com", "O"); other.put("/api/farm", json={"name": "Other"})
    r = other.get("/api/intelligence").json()
    assert r["recent_history"] == [] and card(r, "nutrient.off_band") is None and card(r, "nutrient.ok") is None and r["farm"]["name"] == "Other"
