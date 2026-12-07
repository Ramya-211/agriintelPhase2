import httpx
import pytest
from app.db import pool
from app.db.repositories import farms, weather
from app.weather import risks, service
from app.weather.provider import OpenMeteoProvider, WeatherProviderError, validate_coordinates
from tests.helpers import register
from tests.wx_helpers import LAT, LON, FakeProvider, ago, payload, raw, store

PROFILE = {"name": "Wx Farm", "state": "Punjab", "latitude": LAT, "longitude": LON, "current_crop": "rice", "irrigation": "Canal"}


@pytest.fixture
def authed(client):
    register(client)
    return client


@pytest.fixture
def farmed(authed):
    assert authed.put("/api/farm", json=PROFILE).status_code == 200
    return authed


def use(monkeypatch, provider):
    monkeypatch.setattr(service, "get_provider", lambda: provider)
    return provider


def mock_client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


# ───────── provider against mocked HTTP (mock tests: they prove our parsing/failure handling, not the real service) ─────────
def test_provider_parses_valid_response_and_labels_kinds():
    seen = {}
    def handler(req):
        seen.update(dict(req.url.params)); return httpx.Response(200, json=raw())
    p = OpenMeteoProvider(base_url="https://example.invalid/v1", client=mock_client(handler)).fetch(LAT, LON)
    assert seen["forecast_days"] == "7" and seen["latitude"] == "30.9000" and "temperature_2m_max" in seen["daily"]
    assert p["current"]["kind"] == "current_conditions" and "not a reading from a weather station" in p["current"]["basis"]
    assert len(p["daily"]) == 7 and all(d["kind"] == "forecast" for d in p["daily"])
    assert p["source"]["name"] == "Open-Meteo" and p["current"]["time_utc"].endswith("Z")


def test_provider_converts_local_time_to_utc():
    d = raw(current_time="2026-10-10T20:00"); d["utc_offset_seconds"] = 19800
    assert OpenMeteoProvider.normalise(d, LAT, LON)["current"]["time_utc"] == "2026-10-10T14:30:00Z"


@pytest.mark.parametrize("make,code", [
    (lambda r: (_ for _ in ()).throw(httpx.ReadTimeout("slow")), "timeout"),
    (lambda r: (_ for _ in ()).throw(httpx.ConnectError("no network")), "network"),
    (lambda r: httpx.Response(500, text="boom"), "http_error"),
    (lambda r: httpx.Response(429, text="slow down"), "rate_limited"),
    (lambda r: httpx.Response(200, text="<html>not json</html>"), "malformed"),
    (lambda r: httpx.Response(200, json=[1, 2]), "malformed"),
    (lambda r: httpx.Response(200, json={"error": True, "reason": "bad"}), "malformed"),
    (lambda r: httpx.Response(200, json={"current": {"time": "2026-01-01T00:00"}}), "malformed"),
])
def test_provider_failure_modes(make, code):
    with pytest.raises(WeatherProviderError) as e:
        OpenMeteoProvider(base_url="https://example.invalid", client=mock_client(make)).fetch(LAT, LON)
    assert e.value.code == code and e.value.message


@pytest.mark.parametrize("mutate", [
    lambda d: d["daily"].update(temperature_2m_max=[30.0] * 3),            # column length mismatch
    lambda d: d["daily"].update(time=[]),                                  # no days
    lambda d: d["current"].update(temperature_2m="hot"),                   # non-numeric
    lambda d: d["current"].update(relative_humidity_2m=240),               # implausible
    lambda d: d["daily"].update(temperature_2m_max=[999.0] * 7),           # implausible
    lambda d: d["daily"].update(time=["not-a-date"] * 7),
    lambda d: d["current"].update(time="garbage"),
])
def test_malformed_payloads_rejected_not_repaired(mutate):
    d = raw(); mutate(d)
    with pytest.raises(WeatherProviderError) as e:
        OpenMeteoProvider.normalise(d, LAT, LON)
    assert e.value.code == "malformed"


def test_null_values_stay_null_never_zero():
    d = raw(); d["daily"]["precipitation_sum"][2] = None; d["current"]["wind_speed_10m"] = None
    p = OpenMeteoProvider.normalise(d, LAT, LON)
    assert p["daily"][2]["precipitation_sum"] is None and p["current"]["wind_speed_10m"] is None


@pytest.mark.parametrize("lat,lon", [(91, 0), (-91, 0), (0, 181), (0, -181), ("x", 1), (None, 1), (float("nan"), 1)])
def test_invalid_coordinates(lat, lon):
    with pytest.raises(ValueError):
        validate_coordinates(lat, lon)


def test_unsupported_provider_setting(monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "weather_provider", "somethingelse")
    from app.weather.provider import get_provider
    with pytest.raises(WeatherProviderError) as e:
        get_provider()
    assert e.value.code == "unsupported_provider"


# ───────── endpoint behaviour ─────────
def test_requires_login(client):
    for path in ("/api/weather", "/api/weather/history"):
        assert client.get(path).status_code == 401
    assert client.post("/api/weather/refresh").status_code == 401


def test_requires_farm_and_coordinates(authed):
    assert authed.get("/api/weather").json()["error"]["code"] == "farm_profile_required"
    authed.put("/api/farm", json={"name": "No coords"})
    r = authed.get("/api/weather")
    assert r.status_code == 409 and r.json()["error"]["code"] == "coordinates_required" and r.json()["error"]["details"]["missing"] == ["latitude", "longitude"]


def test_live_fetch_is_stored_with_source_time_and_labels(farmed, monkeypatch):
    prov = use(monkeypatch, FakeProvider(payload()))
    r = farmed.get("/api/weather"); b = r.json()
    assert r.status_code == 200 and prov.calls == 1
    assert b["freshness"]["state"] == "live" and b["freshness"]["is_stale"] is False and b["freshness"]["retrieved_at"].endswith("Z")
    assert b["source"]["name"] == "Open-Meteo" and b["provider"] == "open-meteo"
    assert b["current"]["kind"] == "current_conditions" and "current conditions" in b["labels"]["current"]
    assert len(b["forecast"]) == 7 and all(d["kind"] == "forecast" for d in b["forecast"]) and "not an observation" in b["labels"]["forecast"]
    row = pool.fetch_one("SELECT * FROM weather_records")
    assert row["provider"] == "open-meteo" and float(row["temp_c"]) == 27.5 and row["fetched_at"] is not None


def test_recent_snapshot_served_without_calling_provider(farmed, monkeypatch):
    prov = use(monkeypatch, FakeProvider(payload()))
    farmed.get("/api/weather"); r = farmed.get("/api/weather")
    assert prov.calls == 1 and r.json()["freshness"]["state"] == "recent"
    assert pool.fetch_one("SELECT COUNT(*) n FROM weather_records")["n"] == 1


def test_old_snapshot_triggers_refresh(farmed, monkeypatch):
    farm = farms.get_by_user(1) or pool.fetch_one("SELECT * FROM farm_profiles")
    store(farm, fetched_at=ago(minutes=45))
    prov = use(monkeypatch, FakeProvider(payload()))
    assert farmed.get("/api/weather").json()["freshness"]["state"] == "live" and prov.calls == 1


def test_provider_failure_shows_cached_with_age_never_as_current(farmed, monkeypatch):
    farm = pool.fetch_one("SELECT * FROM farm_profiles")
    store(farm, fetched_at=ago(hours=5))
    use(monkeypatch, FakeProvider(error=WeatherProviderError("timeout", "The weather service didn't respond in time.")))
    r = farmed.get("/api/weather"); b = r.json()
    assert r.status_code == 200
    assert b["freshness"]["state"] == "cached" and b["freshness"]["is_stale"] is True and 17900 <= b["freshness"]["age_seconds"] <= 18200
    assert "5 h ago" in b["freshness"]["label"] and "not current weather" in b["freshness"]["note"]
    assert b["provider_error"]["code"] == "timeout"
    assert pool.fetch_one("SELECT COUNT(*) n FROM weather_records")["n"] == 1      # nothing fabricated or stored on failure


def test_provider_failure_without_snapshot_is_503_not_fake_data(farmed, monkeypatch):
    use(monkeypatch, FakeProvider(error=WeatherProviderError("network", "Couldn't reach the weather service.")))
    r = farmed.get("/api/weather")
    assert r.status_code == 503 and r.json()["error"]["code"] == "weather_unavailable" and r.json()["error"]["details"]["code"] == "network"
    assert pool.fetch_one("SELECT COUNT(*) n FROM weather_records")["n"] == 0


def test_snapshot_for_old_coordinates_is_never_reused(farmed, monkeypatch):
    farm = pool.fetch_one("SELECT * FROM farm_profiles")
    store(farm, fetched_at=ago(hours=2))
    farmed.put("/api/farm", json={"latitude": 12.97, "longitude": 77.59})
    use(monkeypatch, FakeProvider(error=WeatherProviderError("timeout", "slow")))
    assert farmed.get("/api/weather").status_code == 503                      # the Punjab snapshot must not be shown for Bengaluru


def test_refresh_is_rate_limited_to_once_a_minute(farmed, monkeypatch):
    prov = use(monkeypatch, FakeProvider(payload()))
    farmed.get("/api/weather"); farmed.post("/api/weather/refresh")
    assert prov.calls == 1
    farm = pool.fetch_one("SELECT * FROM farm_profiles")
    pool.execute("UPDATE weather_records SET fetched_at = DATE_SUB(UTC_TIMESTAMP(), INTERVAL 5 MINUTE)")
    assert farmed.post("/api/weather/refresh").json()["freshness"]["state"] == "live" and prov.calls == 2


def test_weather_is_farm_scoped(farmed, make_client, monkeypatch):
    use(monkeypatch, FakeProvider(payload()))
    farmed.get("/api/weather")
    other = make_client(); register(other, "o@example.com", "O"); other.put("/api/farm", json={"name": "Other", "latitude": 12.97, "longitude": 77.59})
    assert other.get("/api/weather/history").json()["items"] == []
    h = farmed.get("/api/weather/history").json()["items"]
    assert len(h) == 1 and h[0]["provider"] == "open-meteo"


def test_thresholds_endpoint_documents_rules(client):
    t = client.get("/api/weather/thresholds").json()["thresholds"]
    assert {"heavy_rain", "heat", "frost", "wind", "dry_spell", "crop_temperature"} <= set(t) and t["heavy_rain"]["basis"]


# ───────── risk rules: boundaries & evidence ─────────
def days(**kw):
    return payload(**kw)["daily"]


def one(rows, kind):
    return next((r for r in rows if r["type"] == kind), None)


@pytest.mark.parametrize("rain,sev", [(64.4, None), (64.5, "medium"), (115.5, "medium"), (115.6, "high"), (204.4, "high"), (204.5, "critical")])
def test_heavy_rain_boundaries(rain, sev):
    r = one(risks.evaluate(days(rain=[rain] + [0.0] * 6), {}), "heavy_rain")
    assert (r["severity"] if r else None) == sev


@pytest.mark.parametrize("t,sev", [(39.9, None), (40.0, "medium"), (44.9, "medium"), (45.0, "high")])
def test_heat_boundaries(t, sev):
    r = one(risks.evaluate(days(tmax=[t] + [30.0] * 6), {}), "heat")
    assert (r["severity"] if r else None) == sev


@pytest.mark.parametrize("t,sev", [(2.1, None), (2.0, "medium"), (0.1, "medium"), (0.0, "high"), (-3.0, "high")])
def test_frost_boundaries(t, sev):
    r = one(risks.evaluate(days(tmin=[t] + [15.0] * 6), {}), "frost")
    assert (r["severity"] if r else None) == sev


@pytest.mark.parametrize("g,sev", [(61.9, None), (62.0, "medium"), (74.9, "medium"), (75.0, "high"), (89.0, "critical")])
def test_wind_boundaries(g, sev):
    r = one(risks.evaluate(days(gust=[g] + [10.0] * 6), {}), "wind")
    assert (r["severity"] if r else None) == sev


def test_risk_evidence_has_values_threshold_and_explanation():
    r = one(risks.evaluate(days(rain=[120.0] + [0.0] * 6), {}), "heavy_rain")
    assert r["evidence"][0]["precipitation_sum_mm"] == 120.0 and r["threshold"]["value"] == 115.6 and "IMD" in r["threshold"]["basis"]
    assert "120 mm" in r["explanation"] and r["severity"] == "high"


def test_dry_spell_only_for_rainfed_and_needs_full_week():
    dry = days(rain=0.1)
    assert one(risks.evaluate(dry, {"irrigation": "Rainfed"}), "dry_spell")["severity"] == "medium"
    assert one(risks.evaluate(dry, {"irrigation": "Canal"}), "dry_spell") is None
    assert one(risks.evaluate(dry, {}), "dry_spell") is None
    assert one(risks.evaluate(days(rain=0.1)[:4], {"irrigation": "Rainfed"}), "dry_spell") is None
    assert one(risks.evaluate(days(rain=0.3), {"irrigation": "Rainfed"}), "dry_spell") is None      # 2.1 mm total: above the 2 mm line


def test_missing_values_never_trigger_risks():
    rows = days(); rows[0]["precipitation_sum"] = None; rows[0]["temperature_2m_max"] = None
    assert risks.evaluate(rows, {}) == []


def test_crop_temperature_is_crop_aware_and_needs_a_crop():
    ref = {"p10": 20.87, "p90": 26.47}
    farm = {"current_crop": "rice"}
    assert one(risks.evaluate(days(tmean=26.47), farm, ref), "crop_temperature") is None            # on the boundary: inside
    r = one(risks.evaluate(days(tmean=28.0), farm, ref), "crop_temperature")
    assert r["severity"] == "medium" and r["crop_aware"] and r["crop"] == "rice"
    assert one(risks.evaluate(days(tmean=30.0), farm, ref), "crop_temperature")["severity"] == "high"
    assert one(risks.evaluate(days(tmean=30.0), {}, ref), "crop_temperature") is None               # no crop in profile -> not evaluated
    assert one(risks.evaluate(days(tmean=30.0), farm, None), "crop_temperature") is None


def test_endpoint_returns_risks_with_evidence(farmed, monkeypatch):
    use(monkeypatch, FakeProvider(payload(rain=[130.0] + [1.0] * 6, tmean=33.0)))
    b = farmed.get("/api/weather").json()
    kinds = {r["type"]: r for r in b["risks"]}
    assert kinds["heavy_rain"]["severity"] == "high" and kinds["crop_temperature"]["crop_aware"] is True
    assert "Advisory" in b["risk_basis"]
