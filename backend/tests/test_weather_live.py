"""REAL Open-Meteo smoke test. Skipped by default. Run with:  RUN_LIVE_WEATHER=1 pytest tests/test_weather_live.py -v
Passing proves a genuine HTTP round trip to https://api.open-meteo.com; skipping/failing proves nothing either way.
No mocks, no stand-in server."""
import os

import pytest
from app.weather.provider import OpenMeteoProvider, WeatherProviderError

pytestmark = pytest.mark.skipif(os.environ.get("RUN_LIVE_WEATHER") != "1", reason="set RUN_LIVE_WEATHER=1 to call the real Open-Meteo API")


def test_real_open_meteo_round_trip():
    from app.config import get_settings
    assert get_settings().weather_base_url == "https://api.open-meteo.com/v1/forecast"
    try:
        p = OpenMeteoProvider().fetch(30.90, 75.85)
    except WeatherProviderError as e:
        pytest.fail(f"real API call failed: [{e.code}] {e.message}")
    assert len(p["daily"]) == 7 and p["current"]["temperature_2m"] is not None and p["source"]["name"] == "Open-Meteo"
