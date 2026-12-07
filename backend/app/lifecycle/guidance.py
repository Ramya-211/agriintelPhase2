"""Crop-calendar guidance used to ESTIMATE dates. Everything generated from this table is stored with is_estimate=1 and shown as an estimate.

Honest scope: the day ranges are typical sowing-to-harvest durations from general agronomy, project-authored (not an official ICAR/state advisory) and they vary with
variety, season and region. Only crops listed here get generated estimates; for any other crop the farmer enters dates themselves (nothing is invented).
Activity timing is proportional to the crop's minimum duration and contains no doses or product advice.
"""
GUIDE_NOTE = ("Estimated from typical sowing-to-harvest durations in general agronomy (project-authored, not an official advisory). "
              "Actual timing depends on variety, season and local conditions: confirm with your local agriculture extension office.")

# crop: (min_days, max_days, is_legume)
DURATIONS = {
    "rice": (110, 150, False), "maize": (90, 120, False), "cotton": (150, 180, False), "jute": (100, 130, False),
    "chickpea": (95, 120, True), "lentil": (100, 130, True), "mungbean": (60, 75, True), "blackgram": (70, 90, True),
    "kidneybeans": (90, 120, True), "pigeonpeas": (150, 180, True),
}
# (kind, title, fraction of min duration, applies_to_non_legume_only)
TEMPLATE = [
    ("fertilizer", "Plan basal nutrients (use your soil test)", 0.0, False),
    ("irrigation", "Irrigation check", 0.15, False),
    ("weeding", "Weed scouting and weeding", 0.2, False),
    ("fertilizer", "Plan top-dress nutrients (use your soil test)", 0.3, True),
    ("pest_monitoring", "Pest and disease scouting", 0.3, False),
    ("irrigation", "Irrigation check", 0.4, False),
    ("weeding", "Second weed scouting", 0.4, False),
    ("pest_monitoring", "Pest and disease scouting", 0.55, False),
    ("irrigation", "Irrigation check", 0.65, False),
    ("pest_monitoring", "Pest and disease scouting", 0.8, False),
    ("harvest", "Prepare for harvest: check maturity", 0.9, False),
]
STAGES = [(0.2, "Establishment"), (0.5, "Vegetative growth"), (0.75, "Flowering / grain or pod set"), (1.01, "Maturity")]


def supported(crop: str | None) -> bool:
    return (crop or "").lower() in DURATIONS


def harvest_window(crop: str, sowing):
    from datetime import timedelta
    lo, hi, _ = DURATIONS[crop.lower()]
    return sowing + timedelta(days=lo), sowing + timedelta(days=hi)


def schedule(crop: str, sowing) -> list[dict]:
    """Estimated activities for a crop sown on `sowing` (date). [] for crops without guidance."""
    from datetime import timedelta
    if not supported(crop):
        return []
    lo, _, legume = DURATIONS[crop.lower()]
    out = []
    for kind, title, frac, non_legume_only in TEMPLATE:
        if non_legume_only and legume:
            continue
        out.append({"kind": kind, "title": title, "due_date": sowing + timedelta(days=round(lo * frac)), "is_estimate": 1, "source": "crop_guidance"})
    return out


def stage_of(crop: str, sowing, today) -> str | None:
    """Estimated growth stage from elapsed time (only for crops with guidance)."""
    if not supported(crop) or sowing is None:
        return None
    lo, hi, _ = DURATIONS[crop.lower()]
    frac = (today - sowing).days / ((lo + hi) / 2)
    if frac < 0:
        return "Not sown yet"
    return next(name for limit, name in STAGES if frac < limit) if frac < 1.01 else "Past typical maturity"
