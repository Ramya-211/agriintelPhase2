"""MOCKED-HTTP integration tests of the weather pipeline (request -> provider -> MySQL snapshot -> API -> alerts).

IMPORTANT: every response here is a synthetic fixture served by httpx.MockTransport. These tests prove our request building, validation,
storage, freshness labelling and alert wiring. They are NOT evidence that Open-Meteo itself was reached; that is only proven by
scripts/smoke_weather_live.py and tests/test_weather_live.py (skipped unless RUN_LIVE_WEATHER=1 and the network allows it).
"""
import httpx
import pytest
from app.config import get_settings
from app.db import pool
from app.weather import service
from app.weather.provider import OpenMeteoProvider
from tests.helpers import register
from tests.wx_helpers import LAT, LON, ago, raw, store

PROFILE = {"name": "Wx Farm", "state": "Punjab", "latitude": LAT, "longitude": LON, "current_crop": "rice", "irrigation": "Canal"}


@pytest.fixture
def farmed(client):
    register(client)
    assert client.put("/api/farm", json=PROFILE).status_code == 200
    return client


class Upstream:
    """Scriptable fake of the upstream HTTP service, wired in through the real OpenMeteoProvider."""
    def __init__(self, monkeypatch):
        self.requests, self.handler = [], lambda req: httpx.Response(200, json=raw())
        client = httpx.Client(transport=httpx.MockTransport(self._h))
        monkeypatch.setattr(service, "get_provider", lambda: OpenMeteoProvider(client=client))

    def _h(self, req):
        self.requests.append(req)
        r = self.handler(req)
        if isinstance(r, Exception):
            raise r
        return r


@pytest.fixture
def up(monkeypatch):
    return Upstream(monkeypatch)


def test_default_endpoint_is_official_and_needs_no_key():
    assert get_settings().weather_base_url == "https://api.open-meteo.com/v1/forecast"
    assert not any("key" in n.lower() for n in type(get_settings()).model_fields if n.startswith("weather"))


def test_request_uses_saved_farm_coordinates_and_requests_required_variables(farmed, up):
    assert farmed.get("/api/weather").status_code == 200
    req = up.requests[0]; q = dict(req.url.params)
    assert (q["latitude"], q["longitude"]) == (f"{LAT:.4f}", f"{LON:.4f}")
    for v in ("temperature_2m", "relative_humidity_2m", "precipitation", "wind_speed_10m"):
        assert v in q["current"].split(",")
    for v in ("precipitation_sum", "precipitation_probability_max", "wind_speed_10m_max", "wind_gusts_10m_max", "temperature_2m_max"):
        assert v in q["daily"].split(",")
    assert not {"apikey", "api_key", "key"} & set(q) and "authorization" not in {h.lower() for h in req.headers}


def test_forecast_includes_precipitation_probability_and_wind(farmed, up):
    d = farmed.get("/api/weather").json()["forecast"][0]
    assert d["precipitation_probability_max"] == 40 and d["wind_speed_10m_max"] == 14.0


def test_success_stores_snapshot_and_returns_same_data(farmed, up):
    b = farmed.get("/api/weather").json()
    row = pool.fetch_one("SELECT * FROM weather_records")
    assert row["id"] == b["snapshot_id"] and b["freshness"]["state"] == "live"
    assert b["location"]["latitude"] == round(LAT, 4) and b["location"]["longitude"] == round(LON, 4)


def test_refresh_updates_fetch_timestamp_and_adds_snapshot(farmed, up):
    farm = pool.fetch_one("SELECT * FROM farm_profiles")
    store(farm, fetched_at=ago(minutes=10))
    old = pool.fetch_one("SELECT fetched_at FROM weather_records")["fetched_at"]
    b = farmed.post("/api/weather/refresh").json()
    assert b["freshness"]["state"] == "live" and len(up.requests) == 1
    newest = pool.fetch_one("SELECT MAX(fetched_at) t, COUNT(*) n FROM weather_records")
    assert newest["n"] == 2 and newest["t"] > old and b["freshness"]["retrieved_at"].startswith(newest["t"].strftime("%Y-%m-%dT%H:%M"))


@pytest.mark.parametrize("make,code", [
    (lambda r: httpx.ReadTimeout("slow"), "timeout"),
    (lambda r: httpx.Response(503, text="down"), "http_error"),
    (lambda r: httpx.Response(200, text="<html>"), "malformed"),
    (lambda r: httpx.Response(200, json={"current": {"time": "x"}, "daily": {}}), "malformed"),
])
def test_failure_without_snapshot_is_503_and_nothing_is_stored(farmed, up, make, code):
    up.handler = make
    r = farmed.get("/api/weather")
    assert r.status_code == 503 and r.json()["error"]["details"]["code"] == code
    assert pool.fetch_one("SELECT COUNT(*) n FROM weather_records")["n"] == 0


def test_api_error_reason_is_surfaced(farmed, up):
    up.handler = lambda r: httpx.Response(400, json={"error": True, "reason": "Latitude must be in range of -90 to 90."})
    d = farmed.get("/api/weather").json()["error"]["details"]
    assert d["code"] == "http_error" and "HTTP 400" in d["message"] and "Latitude must be in range" in d["message"]


def test_outage_serves_labelled_stale_cache_then_recovers(farmed, up):
    farm = pool.fetch_one("SELECT * FROM farm_profiles")
    store(farm, fetched_at=ago(hours=8))
    up.handler = lambda r: httpx.ReadTimeout("slow")
    b = farmed.post("/api/weather/refresh").json()
    assert b["freshness"]["state"] == "cached" and b["freshness"]["is_stale"] and b["provider_error"]["code"] == "timeout"
    assert b["freshness"]["age_seconds"] >= 8 * 3600 - 5 and "alerts" not in b               # no alert evaluation on stale data
    up.handler = lambda r: httpx.Response(200, json=raw())                                    # service recovers
    b2 = farmed.post("/api/weather/refresh").json()
    assert b2["freshness"]["state"] == "live" and not b2["freshness"]["is_stale"] and "provider_error" not in b2
    assert b2["freshness"]["age_seconds"] < 30 and pool.fetch_one("SELECT COUNT(*) n FROM weather_records")["n"] == 2


def test_missing_coordinates_never_calls_provider_or_substitutes_a_location(client, up):
    register(client)
    client.put("/api/farm", json={"name": "No Coords", "state": "Punjab"})
    r = client.get("/api/weather")
    assert r.status_code == 409 and r.json()["error"]["code"] == "coordinates_required" and up.requests == []


def test_invalid_coordinates_cannot_be_stored_and_service_rejects_them_before_any_request(farmed, up):
    import mysql.connector
    with pytest.raises(mysql.connector.Error):                       # DB CHECK constraint ck_farm_lat
        pool.execute("UPDATE farm_profiles SET latitude = 95.0")
    from app.errors import AppError
    with pytest.raises(AppError) as e:
        service.get_weather({"id": 1, "latitude": 95.0, "longitude": 10.0})
    assert e.value.status_code == 422 and up.requests == []


def test_profile_rejects_out_of_range_coordinates(farmed):
    assert farmed.put("/api/farm", json={"latitude": 123, "longitude": 10}).status_code == 422


def test_alerts_use_the_fetched_data_and_say_they_are_forecast_based(farmed, up):
    up.handler = lambda r: httpx.Response(200, json=raw(rain=[0, 0, 130.0, 0, 0, 0, 0]))
    b = farmed.post("/api/weather/refresh").json()
    hr = next(r for r in b["risks"] if r["type"] == "heavy_rain")
    assert hr["severity"] == "high" and hr["data_basis"] == "forecast" and "FORECAST" in hr["data_basis_label"]
    assert sum(b["alerts"]["counts"].values()) >= 1 and all(x["scope"] != "weather" for x in b["alerts"]["skipped"])
    ev = pool.fetch_one("SELECT evidence_json FROM alerts WHERE rule_id = 'weather.heavy_rain'")["evidence_json"]
    ev = pool.jload(ev) if isinstance(ev, (str, bytes)) else ev
    assert ev["data_basis"] == "forecast" and ev["source"]["kind"] == "forecast"
    assert any(e["precipitation_sum_mm"] == 130.0 for e in ev["evidence"])


def test_thresholds_unchanged_by_this_work():
    from app.weather.risks import THRESHOLDS
    assert THRESHOLDS["heavy_rain"]["levels"] == [("medium", 64.5), ("high", 115.6), ("critical", 204.5)]
    assert THRESHOLDS["heat"]["levels"] == [("medium", 40.0), ("high", 45.0)] and THRESHOLDS["wind"]["levels"][0] == ("medium", 62.0)
