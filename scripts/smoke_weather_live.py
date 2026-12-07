#!/usr/bin/env python3
"""LIVE smoke test of the real Open-Meteo API (no database, no login, no mocks).

Run this on your own machine: it is the ONLY check in the repo that talks to the real provider.
The automated test suite uses synthetic mock payloads, which prove our parsing/failure handling, not the provider itself.

Usage:  cd backend && python ../scripts/smoke_weather_live.py [LAT LON]      (default: 30.90 75.85)
Exit code 0 = the real API answered and its response passed our validation; non-zero = it did not (the reason is printed).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.weather.provider import OpenMeteoProvider, WeatherProviderError  # noqa: E402
from app.weather import risks  # noqa: E402


def main() -> int:
    lat, lon = (float(sys.argv[1]), float(sys.argv[2])) if len(sys.argv) == 3 else (30.90, 75.85)
    try:
        p = OpenMeteoProvider().fetch(lat, lon)
    except WeatherProviderError as e:
        print(f"FAIL [{e.code}] {e.message}")
        return 1
    cur, days = p["current"], p["daily"]
    print(f"OK  real response for ({lat}, {lon}); elevation {p['location']['elevation_m']} m; timezone {p['location']['timezone']}")
    print(f"    current ({cur['kind']}, {cur['time_utc']}): {cur['temperature_2m']} °C, humidity {cur['relative_humidity_2m']} %, wind {cur['wind_speed_10m']} km/h")
    for d in days:
        print(f"    {d['date']} (forecast): {d['temperature_2m_min']}–{d['temperature_2m_max']} °C, rain {d['precipitation_sum']} mm, gust {d['wind_gusts_10m_max']} km/h")
    found = risks.evaluate(days, {})
    print("    risks vs documented thresholds:", [(r['type'], r['severity']) for r in found] or "none")
    ok = len(days) == 7
    print("PASS" if ok else f"WARN: expected 7 forecast days, got {len(days)}")
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
