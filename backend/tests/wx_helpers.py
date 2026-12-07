"""Mock Open-Meteo payloads and helpers. These are SYNTHETIC test fixtures: tests using them verify our code, not the real provider
(the real provider is checked by scripts/smoke_weather_live.py)."""
from datetime import datetime, timedelta, timezone

from app.db.repositories import weather
from app.weather.provider import OpenMeteoProvider

LAT, LON = 30.9, 75.85  # Ludhiana-ish, valid


def raw(days=7, tmax=32.0, tmin=20.0, tmean=26.0, rain=2.0, gust=25.0, current_time=None, **cur):
    now = current_time or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M")
    start = datetime.now(timezone.utc).date()
    def col(v): return list(v) if isinstance(v, (list, tuple)) else [v] * days
    return {"latitude": LAT, "longitude": LON, "elevation": 240.0, "timezone": "UTC", "utc_offset_seconds": 0,
            "current": {"time": now, "temperature_2m": 27.5, "relative_humidity_2m": 61, "precipitation": 0.0, "wind_speed_10m": 9.4, "wind_gusts_10m": 18.0, "weather_code": 1, **cur},
            "daily": {"time": [(start + timedelta(days=i)).isoformat() for i in range(days)], "temperature_2m_max": col(tmax), "temperature_2m_min": col(tmin),
                      "temperature_2m_mean": col(tmean), "precipitation_sum": col(rain), "wind_gusts_10m_max": col(gust),
                      "precipitation_probability_max": col(40), "wind_speed_10m_max": col(14.0), "weather_code": col(3)}}


def payload(**kw):
    return OpenMeteoProvider.normalise(raw(**kw), LAT, LON)


class FakeProvider:
    name = "open-meteo"
    def __init__(self, data=None, error=None):
        self.data, self.error, self.calls = data, error, 0
    def fetch(self, lat, lon):
        self.calls += 1
        if self.error:
            raise self.error
        return self.data


def store(farm, fetched_at=None, lat=LAT, lon=LON, **kw):
    """Insert a snapshot as the service would (optionally back-dated)."""
    p = payload(**kw)
    p["location"]["latitude"], p["location"]["longitude"] = round(lat, 4), round(lon, 4)
    return weather.add(farm["id"], "open-meteo", p["current"]["temperature_2m"], p["current"]["relative_humidity_2m"], p["current"]["precipitation"],
                       p["current"]["wind_speed_10m"], p, [], fetched_at=fetched_at)


def ago(**kw):
    return (datetime.now(timezone.utc) - timedelta(**kw)).replace(tzinfo=None)
