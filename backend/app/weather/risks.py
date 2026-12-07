"""Documented, deterministic weather-risk rules. Every risk carries its evidence: the forecast values, the threshold and why.

Thresholds (also served at GET /api/weather/thresholds):
* Heavy rain — India Meteorological Department 24-h rainfall classes: heavy >= 64.5 mm, very heavy >= 115.6 mm, extremely heavy >= 204.5 mm.
* Heat — daily maximum >= 40 C (IMD heat-wave threshold for plains; IMD also needs a departure from normal, which we don't have, so this is advisory)
  and >= 45 C (IMD declares a heat wave at this level regardless of departure).
* Frost — forecast daily minimum <= 0 C (frost) / <= 2 C (frost possible: ground can be colder than 2 m air; widely used rule of thumb).
* Wind — forecast gusts on the Beaufort scale: >= 62 km/h (gale, force 8), >= 75 km/h (strong gale, force 9), >= 89 km/h (storm, force 10).
* Dry spell — total 7-day forecast rain < 2 mm, reported ONLY for farms whose profile irrigation is "Rainfed".
* Crop temperature fit — forecast daily mean temperature outside the P10-P90 range of the farm's current crop in the crop dataset
  (data-derived, only when current_crop is set and in the dataset). medium when up to 3 C outside, high beyond that.
Open-Meteo's weather forecast is probabilistic model output: these are advisories, not predictions of crop outcomes.
"""
RANK = {"info": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}

THRESHOLDS = {
    "heavy_rain": {"unit": "mm/day", "levels": [("medium", 64.5), ("high", 115.6), ("critical", 204.5)], "basis": "IMD 24-hour rainfall classes (heavy / very heavy / extremely heavy)"},
    "heat": {"unit": "°C daily max", "levels": [("medium", 40.0), ("high", 45.0)], "basis": "IMD heat-wave thresholds for plains (absolute values only)"},
    "frost": {"unit": "°C daily min (at or below)", "levels": [("medium", 2.0), ("high", 0.0)], "basis": "Freezing point; 2 °C as the common 'frost possible' rule of thumb"},
    "wind": {"unit": "km/h gust", "levels": [("medium", 62.0), ("high", 75.0), ("critical", 89.0)], "basis": "Beaufort scale force 8 / 9 / 10"},
    "dry_spell": {"unit": "mm over 7 days (below)", "levels": [("medium", 2.0)], "basis": "Design rule: <2 mm forecast rain in 7 days; rainfed farms only"},
    "crop_temperature": {"unit": "°C beyond crop's P10–P90 daily mean", "levels": [("medium", 0.0), ("high", 3.0)], "basis": "Crop dataset P10–P90 of temperature for the farm's current crop; high when more than 3 °C outside"},
}


def _level_up(levels, value):
    """Highest level whose threshold is met (value >= threshold)."""
    hit = None
    for sev, t in levels:
        if value >= t:
            hit = (sev, t)
    return hit


def _level_down(levels, value):
    hit = None
    for sev, t in levels:               # frost levels are listed loosest -> strictest
        if value <= t:
            hit = (sev, t)
    return hit


def _fmt(d): return d


def evaluate(daily: list[dict], farm: dict, crop_ref: dict | None = None) -> list[dict]:
    """daily: forecast rows from the provider. farm: profile dict. crop_ref: {'temperature': {'p10','p90'}} for the current crop, if known."""
    out = []

    def risk(kind, severity, threshold, rows, title, explanation, extra=None):
        out.append({"type": kind, "severity": severity, "title": title, "explanation": explanation,
                    "threshold": {"value": threshold, "unit": THRESHOLDS[kind]["unit"], "basis": THRESHOLDS[kind]["basis"]},
                    "evidence": rows, "crop_aware": kind == "crop_temperature",
                    "data_basis": "forecast", "data_basis_label": "Based on the daily FORECAST, not on current conditions", **(extra or {})})

    # heavy rain
    rain = [(d["date"], d["precipitation_sum"]) for d in daily if d.get("precipitation_sum") is not None]
    hit = [(dt, v) for dt, v in rain if _level_up(THRESHOLDS["heavy_rain"]["levels"], v)]
    if hit:
        dt, v = max(hit, key=lambda x: x[1]); sev, th = _level_up(THRESHOLDS["heavy_rain"]["levels"], v)
        risk("heavy_rain", sev, th, [{"date": a, "precipitation_sum_mm": b} for a, b in hit], "Heavy rain forecast",
             f"Up to {v:g} mm of rain is forecast on {dt}, at or above the {th:g} mm/day class threshold.")
    # heat
    tmax = [(d["date"], d["temperature_2m_max"]) for d in daily if d.get("temperature_2m_max") is not None]
    hit = [(dt, v) for dt, v in tmax if _level_up(THRESHOLDS["heat"]["levels"], v)]
    if hit:
        dt, v = max(hit, key=lambda x: x[1]); sev, th = _level_up(THRESHOLDS["heat"]["levels"], v)
        risk("heat", sev, th, [{"date": a, "temperature_max_c": b} for a, b in hit], "High temperatures forecast",
             f"A daily maximum of {v:g} °C is forecast on {dt}, at or above {th:g} °C.")
    # frost
    tmin = [(d["date"], d["temperature_2m_min"]) for d in daily if d.get("temperature_2m_min") is not None]
    hit = [(dt, v) for dt, v in tmin if _level_down(THRESHOLDS["frost"]["levels"], v)]
    if hit:
        dt, v = min(hit, key=lambda x: x[1]); sev, th = _level_down(THRESHOLDS["frost"]["levels"], v)
        risk("frost", sev, th, [{"date": a, "temperature_min_c": b} for a, b in hit], "Frost forecast" if sev == "high" else "Frost possible",
             f"A daily minimum of {v:g} °C is forecast on {dt}, at or below {th:g} °C.")
    # wind
    gust = [(d["date"], d["wind_gusts_10m_max"]) for d in daily if d.get("wind_gusts_10m_max") is not None]
    hit = [(dt, v) for dt, v in gust if _level_up(THRESHOLDS["wind"]["levels"], v)]
    if hit:
        dt, v = max(hit, key=lambda x: x[1]); sev, th = _level_up(THRESHOLDS["wind"]["levels"], v)
        risk("wind", sev, th, [{"date": a, "wind_gusts_max_kmh": b} for a, b in hit], "Strong winds forecast",
             f"Gusts of up to {v:g} km/h are forecast on {dt}, at or above {th:g} km/h.")
    # dry spell (rainfed farms only; needs a complete 7-day rain forecast)
    if (farm.get("irrigation") or "").lower() == "rainfed" and len(rain) >= 7 and len(rain) == len(daily):
        total = round(sum(v for _, v in rain), 1)
        if total < THRESHOLDS["dry_spell"]["levels"][0][1]:
            risk("dry_spell", "medium", THRESHOLDS["dry_spell"]["levels"][0][1], [{"days": len(rain), "precipitation_total_mm": total}], "Dry week ahead for a rainfed farm",
                 f"Only {total:g} mm of rain is forecast over the next {len(rain)} days and your profile says the farm is rainfed.")
    # crop temperature fit
    if crop_ref and farm.get("current_crop"):
        lo, hi = crop_ref["p10"], crop_ref["p90"]
        means = [(d["date"], d["temperature_2m_mean"]) for d in daily if d.get("temperature_2m_mean") is not None]
        off = [(dt, v, (lo - v) if v < lo else (v - hi)) for dt, v in means if v < lo or v > hi]
        if off:
            dt, v, gap = max(off, key=lambda x: x[2])
            sev = "high" if gap > THRESHOLDS["crop_temperature"]["levels"][1][1] else "medium"
            side = "below" if v < lo else "above"
            risk("crop_temperature", sev, THRESHOLDS["crop_temperature"]["levels"][1][1] if sev == "high" else 0.0,
                 [{"date": a, "temperature_mean_c": b, "degrees_outside_range": round(c, 1)} for a, b, c in off],
                 f"Temperatures outside {farm['current_crop']}'s typical range",
                 f"Forecast daily mean of {v:g} °C on {dt} is {gap:.1f} °C {side} the typical range for {farm['current_crop']} in the crop dataset ({lo:g}–{hi:g} °C).",
                 {"crop": farm["current_crop"], "crop_range_c": [lo, hi]})
    out.sort(key=lambda r: -RANK[r["severity"]])
    return out
