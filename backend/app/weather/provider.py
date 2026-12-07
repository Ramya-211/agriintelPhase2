"""Weather provider interface and the Open-Meteo implementation.

The provider never fabricates data: any failure raises WeatherProviderError and the caller decides what to show.
Open-Meteo's `current` block is MODEL-ANALYSED current conditions (not a station reading); `daily` values are FORECASTS.
"""
import math
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone

import httpx

from ..config import get_settings

SOURCE = {"name": "Open-Meteo", "url": "https://open-meteo.com/", "licence": "CC BY 4.0 (non-commercial use on the free API)"}
CURRENT_VARS = ["temperature_2m", "relative_humidity_2m", "precipitation", "wind_speed_10m", "wind_gusts_10m", "weather_code"]
DAILY_VARS = ["temperature_2m_max", "temperature_2m_min", "temperature_2m_mean", "precipitation_sum", "wind_gusts_10m_max",
              "precipitation_probability_max", "wind_speed_10m_max", "weather_code"]
# physical sanity bounds: a value outside them means the response is malformed, not "extreme weather"
BOUNDS = {"temperature_2m": (-90, 65), "temperature_2m_max": (-90, 65), "temperature_2m_min": (-90, 65), "temperature_2m_mean": (-90, 65),
          "relative_humidity_2m": (0, 100), "precipitation": (0, 1000), "precipitation_sum": (0, 2000), "wind_speed_10m": (0, 500),
          "wind_gusts_10m": (0, 600), "wind_gusts_10m_max": (0, 600), "wind_speed_10m_max": (0, 500), "precipitation_probability_max": (0, 100)}


class WeatherProviderError(Exception):
    """code: timeout | network | http_error | rate_limited | malformed | unsupported_provider"""
    def __init__(self, code: str, message: str):
        super().__init__(message); self.code, self.message = code, message


def validate_coordinates(lat, lon) -> tuple[float, float]:
    try:
        la, lo = float(lat), float(lon)
    except (TypeError, ValueError):
        raise ValueError("Latitude and longitude must be numbers.")
    if not (math.isfinite(la) and math.isfinite(lo)) or not -90 <= la <= 90 or not -180 <= lo <= 180:
        raise ValueError("Latitude must be between -90 and 90 and longitude between -180 and 180.")
    return la, lo


class WeatherProvider(ABC):
    name: str

    @abstractmethod
    def fetch(self, lat: float, lon: float) -> dict:
        """Return a normalised payload (see OpenMeteoProvider.normalise) or raise WeatherProviderError."""


def _num(v, key):
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise WeatherProviderError("malformed", f"Provider returned a non-numeric value for {key}.")
    lo, hi = BOUNDS.get(key, (-1e9, 1e9))
    if not lo <= v <= hi:
        raise WeatherProviderError("malformed", f"Provider returned an implausible value for {key}: {v}.")
    return float(v)


class OpenMeteoProvider(WeatherProvider):
    name = "open-meteo"

    def __init__(self, base_url: str | None = None, timeout: float | None = None, client: httpx.Client | None = None):
        s = get_settings()
        self.base_url, self.timeout, self._client = base_url or s.weather_base_url, timeout or s.weather_timeout_s, client

    def fetch(self, lat: float, lon: float) -> dict:
        lat, lon = validate_coordinates(lat, lon)
        params = {"latitude": f"{lat:.4f}", "longitude": f"{lon:.4f}", "current": ",".join(CURRENT_VARS), "daily": ",".join(DAILY_VARS),
                  "forecast_days": 7, "timezone": "auto", "wind_speed_unit": "kmh", "temperature_unit": "celsius", "precipitation_unit": "mm"}
        try:
            if self._client is not None:
                r = self._client.get(self.base_url, params=params, timeout=self.timeout)
            else:
                with httpx.Client() as c:
                    r = c.get(self.base_url, params=params, timeout=self.timeout)
        except httpx.TimeoutException:
            raise WeatherProviderError("timeout", "The weather service didn't respond in time.")
        except httpx.HTTPError as e:
            raise WeatherProviderError("network", f"Couldn't reach the weather service ({type(e).__name__}).")
        if r.status_code == 429:
            raise WeatherProviderError("rate_limited", "The weather service is rate-limiting requests.")
        if r.status_code >= 400:
            reason = ""
            try:                      # Open-Meteo reports API errors as {"error": true, "reason": "..."}
                body = r.json()
                if isinstance(body, dict) and isinstance(body.get("reason"), str):
                    reason = f" ({body['reason'][:160]})"
            except ValueError:
                pass
            raise WeatherProviderError("http_error", f"The weather service returned HTTP {r.status_code}{reason}.")
        try:
            data = r.json()
        except ValueError:
            raise WeatherProviderError("malformed", "The weather service returned something that isn't JSON.")
        return self.normalise(data, lat, lon)

    @staticmethod
    def normalise(data: dict, lat: float, lon: float) -> dict:
        if not isinstance(data, dict) or data.get("error"):
            raise WeatherProviderError("malformed", f"Weather service reported an error: {data.get('reason') if isinstance(data, dict) else 'bad body'}.")
        cur, daily = data.get("current"), data.get("daily")
        if not isinstance(cur, dict) or not isinstance(daily, dict) or not isinstance(cur.get("time"), str):
            raise WeatherProviderError("malformed", "Weather response is missing its current or daily block.")
        try:
            offset = int(data.get("utc_offset_seconds", 0))
            local = datetime.fromisoformat(cur["time"])
        except (TypeError, ValueError):
            raise WeatherProviderError("malformed", "Weather response has an invalid time.")
        observed_utc = (local - timedelta(seconds=offset)).replace(tzinfo=timezone.utc)
        current = {k: _num(cur.get(k), k) for k in CURRENT_VARS if k != "weather_code"}
        current["weather_code"] = cur.get("weather_code") if isinstance(cur.get("weather_code"), int) else None
        if all(v is None for k, v in current.items() if k != "weather_code"):
            raise WeatherProviderError("malformed", "Weather response contains no current values.")
        dates = daily.get("time")
        if not isinstance(dates, list) or not dates:
            raise WeatherProviderError("malformed", "Weather response has no forecast days.")
        cols = {}
        for k in DAILY_VARS:
            col = daily.get(k)
            if col is None and k != "weather_code":
                col = [None] * len(dates)
            if col is None or not isinstance(col, list) or len(col) != len(dates):
                if k in ("weather_code", "precipitation_probability_max", "wind_speed_10m_max"):
                    col = [None] * len(dates)
                else:
                    raise WeatherProviderError("malformed", f"Forecast column {k} doesn't match the number of days.")
            cols[k] = col
        days = []
        for i, d in enumerate(dates):
            try:
                datetime.fromisoformat(d)
            except (TypeError, ValueError):
                raise WeatherProviderError("malformed", "Forecast has an invalid date.")
            row = {"date": d, "kind": "forecast"}
            for k in DAILY_VARS:
                v = cols[k][i]
                row[k] = (v if isinstance(v, int) and not isinstance(v, bool) else None) if k == "weather_code" else _num(v, k)
            days.append(row)
        return {
            "location": {"latitude": round(lat, 4), "longitude": round(lon, 4), "elevation_m": data.get("elevation"),
                         "timezone": data.get("timezone"), "utc_offset_seconds": offset},
            "current": {**current, "kind": "current_conditions", "time_utc": observed_utc.isoformat().replace("+00:00", "Z"),
                        "basis": "Model-analysed current conditions for the grid cell at your coordinates, not a reading from a weather station."},
            "daily": days,
            "units": {"temperature": "°C", "precipitation": "mm", "wind": "km/h", "humidity": "%"},
            "source": SOURCE,
        }


def get_provider() -> WeatherProvider:
    name = get_settings().weather_provider
    if name in ("open_meteo", "open-meteo"):
        return OpenMeteoProvider()
    raise WeatherProviderError("unsupported_provider", f"Weather provider '{name}' isn't supported; set WEATHER_PROVIDER=open_meteo.")
