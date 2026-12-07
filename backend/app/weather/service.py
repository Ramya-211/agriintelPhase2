"""Weather snapshots: fetch from the provider, store genuine snapshots, label freshness, never fabricate.

Freshness states returned to clients:
  live    – fetched from the provider during this request
  recent  – stored snapshot younger than WEATHER_FRESH_MINUTES (provider not called)
  cached  – the provider failed (or the snapshot is older than the freshness window); this is a previous snapshot shown with its age
"""
from datetime import datetime, timezone

from ..config import get_settings
from ..db.repositories import weather
from ..errors import AppError
from ..ml import registry
from . import risks as risk_rules
from .provider import WeatherProviderError, get_provider, validate_coordinates

CACHE_NOTE = "This is a stored snapshot from the provider, not current weather. Its age is shown; it is never presented as live."


def now_utc() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso(dt: datetime | None) -> str | None:
    return dt.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z") if dt else None


def farm_coordinates(farm: dict) -> tuple[float, float]:
    if farm.get("latitude") is None or farm.get("longitude") is None:
        raise AppError(409, "coordinates_required", "Add your farm's location to see weather.", {"next": "/app/profile", "missing": ["latitude", "longitude"]})
    try:
        return validate_coordinates(farm["latitude"], farm["longitude"])
    except ValueError as e:
        raise AppError(422, "validation_error", str(e), [{"field": "latitude", "message": str(e)}])


def _crop_temperature_ref(farm: dict) -> dict | None:
    crop = farm.get("current_crop")
    if not crop:
        return None
    try:
        return registry.artifact("crop")["crop_reference"][crop]["temperature"]
    except (registry.ModelUnavailable, KeyError):
        return None


def risks_for(payload: dict, farm: dict) -> list[dict]:
    return risk_rules.evaluate(payload["daily"], farm, _crop_temperature_ref(farm))


def same_place(row: dict, lat: float, lon: float) -> bool:
    loc = (row.get("payload_json") or {}).get("location") or {}
    return loc.get("latitude") == round(lat, 4) and loc.get("longitude") == round(lon, 4)


def freshness(row: dict, state: str | None = None) -> dict:
    age = max(0, int((now_utc() - row["fetched_at"]).total_seconds()))
    if state is None:
        state = "recent" if age <= get_settings().weather_fresh_minutes * 60 else "cached"
    label = {"live": "Retrieved just now", "recent": f"Retrieved {age // 60} min ago", "cached": f"Cached snapshot from {age // 60} min ago" if age < 7200 else f"Cached snapshot from {round(age / 3600)} h ago"}[state]
    return {"state": state, "age_seconds": age, "retrieved_at": iso(row["fetched_at"]), "label": label, "is_stale": state == "cached",
            **({"note": CACHE_NOTE} if state == "cached" else {})}


def view(row: dict, farm: dict, state: str | None = None, provider_error: dict | None = None) -> dict:
    p = row["payload_json"]
    out = {"snapshot_id": row["id"], "provider": row["provider"], "source": p["source"], "location": p["location"], "units": p["units"],
           "freshness": freshness(row, state), "current": p["current"], "forecast": p["daily"],
           "labels": {"current": "current conditions (model analysis for your location)", "forecast": "forecast (a prediction, not an observation)"},
           "risks": risks_for(p, farm), "risk_basis": "Documented thresholds; see GET /api/weather/thresholds. Advisory, not a prediction of crop outcomes."}
    if provider_error:
        out["provider_error"] = provider_error
    return out


def latest_for(farm: dict) -> dict | None:
    """Latest stored snapshot for the farm's CURRENT coordinates (a snapshot for another location is never reused)."""
    if farm.get("latitude") is None or farm.get("longitude") is None:
        return None
    row = weather.latest(farm["id"])
    return row if row and same_place(row, float(farm["latitude"]), float(farm["longitude"])) else None


def usable_for_alerts(farm: dict) -> dict | None:
    """A snapshot young enough to base alerts / health on, else None (stale data is never treated as current)."""
    row = latest_for(farm)
    if row and (now_utc() - row["fetched_at"]).total_seconds() <= get_settings().weather_alert_max_age_minutes * 60:
        return row
    return None


def fetch_and_store(farm: dict) -> dict:
    lat, lon = farm_coordinates(farm)
    payload = get_provider().fetch(lat, lon)
    cur = payload["current"]
    rid = weather.add(farm["id"], get_provider().name, cur.get("temperature_2m"), cur.get("relative_humidity_2m"), cur.get("precipitation"),
                      cur.get("wind_speed_10m"), payload, risks_for(payload, farm))
    return weather.get(farm["id"], rid)


def get_weather(farm: dict, force: bool = False) -> dict:
    lat, lon = farm_coordinates(farm)
    row = latest_for(farm)
    window = get_settings().weather_fresh_minutes * 60
    if row and (now_utc() - row["fetched_at"]).total_seconds() <= (60 if force else window):
        return view(row, farm, "recent")
    try:
        new = fetch_and_store(farm)
    except WeatherProviderError as e:
        err = {"code": e.code, "message": e.message}
        if row:
            return view(row, farm, "cached", err)
        raise AppError(503, "weather_unavailable", "Weather isn't available right now and there is no earlier snapshot to show.", err)
    return view(new, farm, "live")


def history(farm: dict, limit: int = 20) -> list[dict]:
    rows = weather.recent(farm["id"], limit)
    return [{"snapshot_id": r["id"], "provider": r["provider"], "retrieved_at": iso(r["fetched_at"]), "temp_c": r["temp_c"], "humidity_pct": r["humidity_pct"],
             "rain_mm": r["rain_mm"], "wind_kmh": r["wind_kmh"], "risk_count": len(r["risks_json"] or [])} for r in rows]
