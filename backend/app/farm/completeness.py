"""Farm-profile completeness: a transparent weighted checklist (not a model). Weights sum to 100."""

# (key, label, weight, fields that must all be present, what filling it unlocks)
CHECKS = [
    ("name", "Farm name", 10, ("name",), "Personalises your dashboard and Copilot."),
    ("state", "State", 5, ("state",), "Selects the state used for yield reference forecasts."),
    ("coordinates", "Farm location", 15, ("latitude", "longitude"), "Enables weather intelligence for your farm."),
    ("area", "Farm area", 10, ("area_ha",), "Puts yield forecasts in the context of your farm size."),
    ("soil_type", "Soil type", 10, ("soil_type",), "Improves fertilizer and crop context."),
    ("soil_ph", "Soil pH", 10, ("soil_ph",), "Pre-fills the Crop Advisor."),
    ("npk", "Soil N, P and K", 15, ("nitrogen", "phosphorus", "potassium"), "Enables nutrient-status analysis."),
    ("irrigation", "Irrigation", 5, ("irrigation",), "Adds water-management context."),
    ("current_crop", "Current crop", 10, ("current_crop",), "Enables crop-specific weather risk and yield forecasts."),
    ("season", "Season", 10, ("season",), "Required for seasonal yield forecasts."),
]
assert sum(c[2] for c in CHECKS) == 100


def _present(profile: dict, fields) -> bool:
    return all(profile.get(f) not in (None, "") for f in fields)


def compute(profile: dict) -> dict:
    """Returns {"pct": int, "items": [{key,label,weight,done,unlocks}], "missing": [...]}."""
    items = [
        {"key": k, "label": label, "weight": w, "done": _present(profile, fields), "unlocks": unlocks}
        for k, label, w, fields, unlocks in CHECKS
    ]
    pct = sum(i["weight"] for i in items if i["done"])
    return {"pct": pct, "items": items, "missing": [i for i in items if not i["done"]]}
