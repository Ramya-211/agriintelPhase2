import pytest
from app.ml import registry
from tests.helpers import register

CROP = {"N": 90, "P": 42, "K": 43, "temperature": 21, "humidity": 82, "ph": 6.5, "rainfall": 203}
PROFILE = {"name": "Green Valley", "state": "Punjab", "season": "Kharif", "current_crop": "rice",
           "nitrogen": 90, "phosphorus": 42, "potassium": 43, "soil_ph": 6.5}


@pytest.fixture
def authed(client):
    register(client)
    return client


@pytest.fixture
def farmed(authed):
    assert authed.put("/api/farm", json=PROFILE).status_code == 200
    return authed


def fields(r):
    return {d["field"]: d["message"] for d in r.json()["error"]["details"]}


# ---- auth / profile gate
@pytest.mark.parametrize("method,path", [("post", "/api/crops/analyze"), ("post", "/api/yield/analyze"), ("post", "/api/fertilizer/analyze"),
                                          ("get", "/api/history"), ("get", "/api/history/1")])
def test_requires_login(client, method, path):
    assert getattr(client, method)(path, **({"json": {}} if method == "post" else {})).status_code == 401


def test_requires_farm_profile(authed):
    r = authed.post("/api/crops/analyze", json=CROP)
    assert r.status_code == 409 and r.json()["error"]["code"] == "farm_profile_required"


# ---- crop
def test_crop_valid_prediction_semantics_and_persistence(farmed):
    r = farmed.post("/api/crops/analyze", json=CROP)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["recommended"]["crop"] == "rice" and 0 < b["recommended"]["probability"] <= 1
    assert b["probability_semantics"]["calibrated"] is False and "confidence" not in b["recommended"]
    assert len(b["alternatives"]) == 4 and b["created_at"].endswith("Z") and b["is_demo"] is False
    assert b["model"]["version"] == "crop-v1" and b["model"]["metrics"]
    ex = b["explanation"]
    # SHAP additivity: base rate + contributions == displayed probability (percentage points)
    total = ex["base_rate_pct"] + sum(f["contribution_pts"] for f in ex["factors"])
    assert total == pytest.approx(b["recommended"]["probability"] * 100, abs=0.1)
    assert "calibrated probability" not in ex["method_note"]


@pytest.mark.parametrize("field,val", [("N", -1), ("N", 1001), ("ph", 15), ("humidity", 101), ("temperature", 80), ("rainfall", -5)])
def test_crop_out_of_range_rejected_field_level(farmed, field, val):
    r = farmed.post("/api/crops/analyze", json={**CROP, field: val})
    assert r.status_code == 422 and field in fields(r)


def test_crop_missing_unknown_and_wrong_type(farmed):
    r = farmed.post("/api/crops/analyze", json={"N": 1})
    assert r.status_code == 422 and {"P", "K", "temperature", "humidity", "ph", "rainfall"} <= set(fields(r))
    r = farmed.post("/api/crops/analyze", json={**CROP, "bogus": 1})
    assert r.status_code == 422 and fields(r)["bogus"] == "Unknown field."
    assert farmed.post("/api/crops/analyze", json={**CROP, "N": "abc"}).status_code == 422
    assert farmed.get("/api/history").json()["total"] == 0          # nothing saved on failure


def test_crop_out_of_training_range_warns(farmed):
    r = farmed.post("/api/crops/analyze", json={**CROP, "rainfall": 4000})
    assert r.status_code == 200 and any(w["feature"] == "rainfall" for w in r.json()["warnings"])


def test_crop_prefill_from_profile_never_invents(farmed):
    body = {"use_profile": True, "temperature": 21, "humidity": 82, "rainfall": 203}
    r = farmed.post("/api/crops/analyze", json=body)
    assert r.status_code == 200
    assert r.json()["input"]["N"] == 90 and r.json()["input_sources"]["N"] == "farm_profile.nitrogen"
    assert r.json()["input_sources"]["rainfall"] == "request"
    farmed.put("/api/farm", json={"potassium": None})
    r = farmed.post("/api/crops/analyze", json=body)
    assert r.status_code == 422 and "K" in fields(r) and "farm profile" in fields(r)["K"]
    # without use_profile nothing is prefilled
    assert farmed.post("/api/crops/analyze", json={"temperature": 21, "humidity": 82, "rainfall": 203}).status_code == 422


def test_request_values_override_profile(farmed):
    r = farmed.post("/api/crops/analyze", json={**CROP, "use_profile": True, "N": 10})
    assert r.json()["input"]["N"] == 10 and r.json()["input_sources"]["N"] == "request"


# ---- yield
YIELD = {"crop": "rice", "state": "Punjab", "season": "Kharif"}


def test_yield_valid(farmed):
    r = farmed.post("/api/yield/analyze", json=YIELD)
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["available"] and b["estimate_t_ha"] > 0 and b["kind_of_estimate"] == "state_level_reference"
    assert "not a measurement or prediction for your individual farm" in b["scope_warning"]
    assert b["interval_available"] and b["interval"]["low"] < b["estimate_t_ha"] < b["interval"]["high"]
    assert b["model"]["version"] == "yield-v1" and b["model"]["metrics"]
    assert all("average" in i["source"] for i in b["inputs"].values())
    assert b["explanation"]["factors"] and all("sentence" in f for f in b["explanation"]["factors"])


def test_yield_overrides_and_warnings(farmed):
    r = farmed.post("/api/yield/analyze", json={**YIELD, "rainfall_mm": 9000})
    assert r.status_code == 200 and r.json()["inputs"]["rainfall_mm"]["source"] == "your override"
    assert any(w["feature"] == "rainfall_mm" for w in r.json()["warnings"])
    r = farmed.post("/api/yield/analyze", json={**YIELD, "temp_min": 40, "temp_max": 20})
    assert r.status_code == 422 and "temp_avg" in fields(r)
    assert farmed.post("/api/yield/analyze", json={**YIELD, "rainfall_mm": -1}).status_code == 422


def test_yield_unsupported_combinations_are_explicit_and_not_saved(farmed):
    for body, code in [({**YIELD, "crop": "cotton"}, "crop_unsupported"), ({**YIELD, "crop": "mango"}, "crop_unsupported"),
                       ({**YIELD, "state": "Jammu and Kashmir"}, "state_unsupported"), ({**YIELD, "crop": "banana", "state": "Punjab"}, "no_history")]:
        r = farmed.post("/api/yield/analyze", json=body)
        assert r.status_code == 200 and r.json()["available"] is False and r.json()["code"] == code and r.json()["saved"] is False, (body, r.text)
    assert farmed.get("/api/history").json()["total"] == 0


def test_yield_unknown_crop_code_when_not_in_mapping(farmed, monkeypatch):
    from app.ml import yield_model
    monkeypatch.setattr(yield_model, "crop_map", lambda: {"supported": {}, "unsupported": {}})
    r = farmed.post("/api/yield/analyze", json=YIELD)
    assert r.json()["available"] is False and r.json()["code"] == "crop_unknown"


def test_models_unregistered_is_reported_honestly(client):
    c = {m["task"]: m for m in client.get("/api/models").json()["models"]}["crop"]
    assert c["verification"]["registered"] is False and c["registered_model_id"] is None


def test_yield_invalid_choices_are_422(farmed):
    r = farmed.post("/api/yield/analyze", json={"crop": "unicorn", "state": "Narnia", "season": "Monsoon"})
    assert r.status_code == 422 and {"crop", "state", "season"} <= set(fields(r))
    assert farmed.post("/api/yield/analyze", json={}).status_code == 422


def test_yield_prefill(farmed):
    r = farmed.post("/api/yield/analyze", json={"use_profile": True})
    assert r.status_code == 200 and r.json()["input_sources"]["state"] == "farm_profile.state"
    farmed.put("/api/farm", json={"season": None})
    r = farmed.post("/api/yield/analyze", json={"use_profile": True})
    assert r.status_code == 422 and "season" in fields(r)


def test_yield_options(client):
    r = client.get("/api/yield/options")
    assert r.status_code == 200 and "rice" in r.json()["supported_crops"] and "cotton" in r.json()["unsupported_crops"]
    assert {"crop": "rice", "state": "Punjab", "season": "Kharif"} in r.json()["combinations"]


# ---- fertilizer
def test_fertilizer_rule_based_and_labelled(farmed):
    r = farmed.post("/api/fertilizer/analyze", json={"crop": "rice", "N": 5, "P": 42, "K": 43})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["method"] == "rule_based" and b["is_machine_learning"] is False
    assert {n["nutrient"]: n["status"] for n in b["nutrients"]}["N"] == "low"
    assert b["guidance"]["source"] in {"rule", "none"} and "No machine-learning" in b["guidance"]["not_a_model"]
    assert "dosage" not in str(b["guidance"]["products"]).lower() and "kg" not in str(b["guidance"]["products"]).lower()


def test_fertilizer_validation_and_prefill(farmed):
    assert farmed.post("/api/fertilizer/analyze", json={"crop": "rice", "N": -1, "P": 1, "K": 1}).status_code == 422
    assert "crop" in fields(farmed.post("/api/fertilizer/analyze", json={"crop": "xx", "N": 1, "P": 1, "K": 1}))
    r = farmed.post("/api/fertilizer/analyze", json={"use_profile": True})
    assert r.status_code == 200 and r.json()["crop"] == "rice" and r.json()["input_sources"]["K"] == "farm_profile.potassium"
    assert set(fields(farmed.post("/api/fertilizer/analyze", json={}))) == {"crop", "N", "P", "K"}


# ---- persistence / history / ownership
def test_history_list_detail_roundtrip(farmed):
    a = farmed.post("/api/crops/analyze", json=CROP).json()
    y = farmed.post("/api/yield/analyze", json=YIELD).json()
    f = farmed.post("/api/fertilizer/analyze", json={"crop": "rice", "N": 5, "P": 42, "K": 43}).json()
    h = farmed.get("/api/history").json()
    assert h["total"] == 3 and [i["id"] for i in h["items"]] == [f["id"], y["id"], a["id"]]
    assert [i["id"] for i in farmed.get("/api/history?kind=yield").json()["items"]] == [y["id"]]
    assert farmed.get("/api/history?limit=1&offset=1").json()["items"][0]["id"] == y["id"]
    assert farmed.get("/api/history?kind=bad").status_code == 422
    d = farmed.get(f"/api/history/{a['id']}").json()
    assert d["input"]["values"]["N"] == 90 and d["output"]["recommended"]["crop"] == "rice" and d["explanation"]["factors"]
    assert d["model"]["version"] == "crop-v1" and d["detail"]["top_crop"] == "rice" and d["created_at"].endswith("Z") and d["is_demo"] is False
    dy = farmed.get(f"/api/history/{y['id']}").json()
    assert dy["detail"]["predicted_t_ha"] == pytest.approx(y["estimate_t_ha"]) and dy["model"]["version"] == "yield-v1"
    df = farmed.get(f"/api/history/{f['id']}").json()
    assert df["model"] is None and df["detail"]["n_status"] == "low" and df["detail"]["product_source"] in {"rule", "none"}


def test_demo_flag_is_preserved(farmed):
    from app.db import pool
    pool.execute("UPDATE users SET is_demo = 1")
    r = farmed.post("/api/crops/analyze", json=CROP).json()
    assert r["is_demo"] is True and farmed.get(f"/api/history/{r['id']}").json()["is_demo"] is True
    assert farmed.get("/api/history").json()["items"][0]["is_demo"] is True


def test_cross_user_access_blocked(farmed, make_client):
    run = farmed.post("/api/crops/analyze", json=CROP).json()
    other = make_client(); register(other, "other@example.com", "Other")
    other.put("/api/farm", json={"name": "Other farm"})
    assert other.get(f"/api/history/{run['id']}").status_code == 404
    assert other.get(f"/api/history/{run['id']}").json()["error"]["code"] == "not_found"
    assert other.get("/api/history").json() == {"items": [], "total": 0, "limit": 20, "offset": 0}
    assert other.delete(f"/api/history/{run['id']}").status_code == 405
    assert other.put(f"/api/history/{run['id']}", json={}).status_code == 405
    assert farmed.get(f"/api/history/{run['id']}").status_code == 200       # still the owner's, untouched
    assert other.get("/api/history/999999").status_code == 404


def test_failed_persistence_leaves_no_partial_rows(farmed, monkeypatch):
    from app.db import pool
    from app.db.repositories import analyses
    monkeypatch.setitem(analyses.DETAIL_SQL, "crop", ("INSERT INTO crop_analyses (run_id, nope) VALUES (%s,%s)", ("top_crop",)))
    with pytest.raises(Exception):
        farmed.post("/api/crops/analyze", json=CROP)
    assert pool.fetch_one("SELECT COUNT(*) n FROM analysis_runs")["n"] == 0


# ---- models
def test_models_endpoints_use_real_reports(client):
    registry.register_all()
    r = client.get("/api/models"); assert r.status_code == 200
    cards = {m["task"]: m for m in r.json()["models"]}
    assert set(cards) == {"crop", "yield", "fertilizer"}
    for t in ("crop", "yield"):
        v = cards[t]["verification"]
        assert all(v.values()), (t, v)
        assert cards[t]["metrics"] == registry.report(t)["metrics"]
        assert cards[t]["limitations"] is not None
    assert cards["crop"]["probability_semantics"]["calibrated"] is False
    assert cards["fertilizer"]["type"] == "rule_based" and cards["fertilizer"]["is_machine_learning"] is False and cards["fertilizer"]["metrics"] is None
    assert client.get("/api/models/yield").json()["version"] == "yield-v1"
    assert client.get("/api/models/nope").status_code == 404


def test_missing_artifacts_give_structured_503(farmed, monkeypatch, tmp_path):
    monkeypatch.setattr(registry, "ARTIFACT_DIR", tmp_path)
    registry.artifact.cache_clear()
    try:
        r = farmed.post("/api/crops/analyze", json=CROP)
        assert r.status_code == 503 and r.json()["error"]["code"] == "model_unavailable"
        assert farmed.post("/api/yield/analyze", json=YIELD).status_code == 503
        m = {c["task"]: c for c in farmed.get("/api/models").json()["models"]}
        assert m["crop"]["available"] is False and m["crop"]["verification"]["artifact_present"] is False
        assert farmed.get("/api/history").json()["total"] == 0
        assert farmed.post("/api/fertilizer/analyze", json={"crop": "rice", "N": 1, "P": 1, "K": 1}).status_code == 200  # rule-based path needs no model
    finally:
        registry.artifact.cache_clear()


def test_missing_report_gives_503(client, monkeypatch, tmp_path):
    monkeypatch.setattr(registry, "REPORT_DIR", tmp_path)
    registry.report.cache_clear()
    try:
        r = client.get("/api/models/crop")
        assert r.status_code == 503 and r.json()["error"]["code"] == "model_unavailable"
    finally:
        registry.report.cache_clear()
