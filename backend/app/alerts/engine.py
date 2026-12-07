"""Deterministic alert rules. Inputs are real stored data only: a fresh weather snapshot, the farm profile and the user's saved analyses.

Policy (documented in docs/phase6.md):
* No data → no alert. Missing/too-old data is reported under `skipped`; it never creates an alert and never resolves one
  (unknown is not the same as cleared).
* One open alert per dedupe key. Same condition re-evaluated → unchanged; content/severity changed → updated (escalated + marked unread if more severe).
* When a rule is evaluated on valid data and its condition no longer holds, the open alert is auto-resolved (reason `condition_cleared`).
* A manually resolved alert is not re-created for 24 h unless it comes back more severe.
* Advisory wording only: alerts suggest things to consider and never promise a crop outcome.
"""
from datetime import datetime, timezone

from mysql.connector import errors as mysql_errors

from ..db.repositories import alerts, analyses
from ..farm import completeness
from ..weather import service as weather_service

RULE_VERSION = "1"
ANALYSIS_MAX_AGE_DAYS = 90
PROFILE_INCOMPLETE_BELOW = 50
CROP_MISMATCH_MIN_PROB, CROP_MISMATCH_MAX_OWN_PROB = 0.6, 0.10

RISK_TEXT = {  # type -> (why it matters, what you could consider)
    "heavy_rain": ("Intense rain can waterlog fields, wash away topsoil and nutrients, and delay field work.",
                   "You could check drainage channels and consider postponing fertiliser application or spraying until after the rain. Follow local weather advisories."),
    "heat": ("Very hot days raise crop water demand and can stress sensitive crops, especially around flowering.",
             "You could consider adjusting irrigation timing and keeping an eye on crop stage; avoid heavy field work in the midday heat."),
    "frost": ("Frost can damage leaves and flowers of sensitive crops.",
              "You could consider protective measures where practical, such as covering young plants or irrigating ahead of a cold night, and check local frost advisories."),
    "wind": ("Strong gusts can flatten tall crops, damage supports and make spraying ineffective or unsafe.",
             "You could consider postponing spraying, and securing supports or covers. Follow local weather advisories."),
    "dry_spell": ("A farm without irrigation depends on rain; a very dry week can stress crops, particularly seedlings.",
                  "You could consider conserving soil moisture (for example mulching) and reviewing any irrigation options available to you."),
    "crop_temperature": ("Temperatures outside the range a crop is usually grown in can slow growth or stress the crop.",
                         "You could compare this with your crop's growth stage and consider local agronomy advice before changing practices."),
}
WEATHER_CAT = {"crop_temperature": "crop"}


def _source_weather(row):
    return {"type": "weather_snapshot", "id": row["id"], "provider": row["provider"], "retrieved_at": weather_service.iso(row["fetched_at"]),
            "kind": "forecast", "href": "/api/weather"}


def _weather_specs(farm, row):
    specs = []
    for r in weather_service.risks_for(row["payload_json"], farm):
        why, action = RISK_TEXT[r["type"]]
        specs.append({"rule_id": f"weather.{r['type']}", "dedupe_key": f"wx:{r['type']}", "category": WEATHER_CAT.get(r["type"], "weather"),
                      "priority": r["severity"], "title": r["title"], "what": r["explanation"], "why": why, "action": action,
                      "evidence": {"rule_id": f"weather.{r['type']}", "rule_version": RULE_VERSION, "evidence": r["evidence"], "threshold": r["threshold"],
                                   "data_basis": r["data_basis"], "data_basis_label": r["data_basis_label"],
                                   "source": _source_weather(row)}})
    return specs


def _fresh_run(user_id, kind, now):
    run = analyses.latest(user_id, kind)
    if not run:
        return None, "no_analysis"
    age = (now - run["created_at"]).days
    return (run, None) if age <= ANALYSIS_MAX_AGE_DAYS else (None, f"latest_analysis_older_than_{ANALYSIS_MAX_AGE_DAYS}_days")



    run, why_not = _fresh_run(user["id"], "fertilizer", now)
    if not run:
        return None, why_not
    out = run["output_json"]
    specs = []
    for n in out["nutrients"]:
        if n["status"] == "optimal":
            continue
        lo10, hi90 = n["reference_p10_p90"]
        extreme = n["value"] < lo10 or n["value"] > hi90
        word = "below" if n["status"] == "low" else "above"
        specs.append({"rule_id": "fertilizer.nutrient_outside_band", "dedupe_key": f"fert:{n['nutrient']}", "category": "fertilizer",
                      "priority": "high" if extreme else "medium", "title": f"{n['label']} {word} the typical band for {out['crop']}",
                      "what": n["sentence"],
                      "why": ("Low levels of a nutrient can limit crop growth." if n["status"] == "low" else "A level above the typical band is unlikely to help and can create imbalance.")
                             + " This compares your reading with typical values for the crop in a reference dataset, not a lab diagnosis.",
                      "action": "You could consider confirming with a soil test and local agronomy advice before changing your fertiliser plan.",
                      "evidence": {"rule_id": "fertilizer.nutrient_outside_band", "rule_version": RULE_VERSION,
                                   "evidence": [{"nutrient": n["nutrient"], "value": n["value"], "status": n["status"], "typical_band": n["typical_band"],
                                                 "reference_p10_p90": n["reference_p10_p90"], "reference_rows": n["reference_rows"]}],
                                   "threshold": {"rule": "outside P25–P75 = medium; outside P10–P90 = high"},
                                   "source": {"type": "analysis", "id": run["id"], "kind": "fertilizer", "method": "rule_based", "created_at": weather_service.iso(run["created_at"]),
                                              "href": f"/api/history/{run['id']}"}}})
    return (specs, run), None


def _crop_specs(user, farm, now):
    if not farm.get("current_crop"):
        return None, "no_current_crop"
    run, why_not = _fresh_run(user["id"], "crop", now)
    if not run:
        return None, why_not
    out = run["output_json"]
    ranked = [out["recommended"], *out["alternatives"]]
    own = next((r["probability"] for r in ranked if r["crop"] == farm["current_crop"]), 0.0)
    top = out["recommended"]
    if top["crop"] == farm["current_crop"] or top["probability"] < CROP_MISMATCH_MIN_PROB or own > CROP_MISMATCH_MAX_OWN_PROB:
        return ([], run), None
    spec = {"rule_id": "crop.model_prefers_other_crop", "dedupe_key": "crop:mismatch", "category": "crop", "priority": "info",
            "title": f"The Crop Advisor leans towards {top['crop']} over {farm['current_crop']}",
            "what": f"For the soil and climate values you entered, the model's vote share is {top['probability'] * 100:.0f}% for {top['crop']} and {own * 100:.0f}% for {farm['current_crop']}.",
            "why": "The advisor compares your values with conditions typical for each crop in a reference dataset. The percentages are the share of trees voting for a crop, not a calibrated likelihood of success.",
            "action": "You could treat this as one input among many (market, water, experience, local advice) when planning your next season.",
            "evidence": {"rule_id": "crop.model_prefers_other_crop", "rule_version": RULE_VERSION,
                         "evidence": [{"recommended": top, "current_crop": farm["current_crop"], "current_crop_probability": own}],
                         "threshold": {"top_probability_at_least": CROP_MISMATCH_MIN_PROB, "current_crop_probability_at_most": CROP_MISMATCH_MAX_OWN_PROB,
                                       "probability_semantics": "random_forest_vote_share (not calibrated)"},
                         "source": {"type": "analysis", "id": run["id"], "kind": "crop", "created_at": weather_service.iso(run["created_at"]), "href": f"/api/history/{run['id']}"}}}
    return ([spec], run), None


def _farm_specs(farm):
    comp = completeness.compute(farm)
    specs = []
    if farm.get("latitude") is None or farm.get("longitude") is None:
        specs.append({"rule_id": "farm.no_coordinates", "dedupe_key": "farm:no_coordinates", "category": "farm", "priority": "info",
                      "title": "Add your farm's location to get weather insight", "what": "Your profile has no coordinates, so weather and weather alerts are unavailable.",
                      "why": "Weather risks are calculated for the exact location of your farm.", "action": "You could add latitude and longitude in your farm profile.",
                      "evidence": {"rule_id": "farm.no_coordinates", "rule_version": RULE_VERSION, "evidence": [{"missing": ["latitude", "longitude"]}],
                                   "threshold": {"rule": "latitude or longitude missing"}, "source": {"type": "profile", "href": "/api/farm"}}})
    if comp["pct"] < PROFILE_INCOMPLETE_BELOW:
        specs.append({"rule_id": "farm.profile_incomplete", "dedupe_key": "farm:profile_incomplete", "category": "farm", "priority": "low",
                      "title": "Your farm profile is mostly empty", "what": f"Your profile is {comp['pct']}% complete.",
                      "why": "Analyses and alerts can only use what the profile contains; nothing is assumed for missing fields.",
                      "action": "You could fill in the missing items: " + ", ".join(m["label"] for m in comp["missing"][:5]) + ".",
                      "evidence": {"rule_id": "farm.profile_incomplete", "rule_version": RULE_VERSION, "evidence": [{"completeness_pct": comp["pct"], "missing": [m["key"] for m in comp["missing"]]}],
                                   "threshold": {"completeness_below_pct": PROFILE_INCOMPLETE_BELOW}, "source": {"type": "profile", "href": "/api/farm"}}})
    return specs


def _apply(farm, user, specs, prefix_scopes, source_run=None, source_wx=None, report=None):
    wanted = {s["dedupe_key"] for s in specs}
    for s in specs:
        try:
            aid, outcome = alerts.sync_open(farm["id"], s, source_run, source_wx, bool(user.get("is_demo")))
        except mysql_errors.IntegrityError:           # two evaluations raced to create the same alert: the second becomes an update
            aid, outcome = alerts.sync_open(farm["id"], s, source_run, source_wx, bool(user.get("is_demo")))
        report[outcome].append({"key": s["dedupe_key"], "id": aid, "priority": s["priority"]})
    for prefix in prefix_scopes:
        for key in alerts.open_keys(farm["id"], prefix):
            if key not in wanted and alerts.auto_resolve(farm["id"], key):
                report["resolved"].append({"key": key})


def evaluate(user: dict, farm: dict) -> dict:
    now = weather_service.now_utc()
    report = {k: [] for k in ("created", "updated", "escalated", "unchanged", "suppressed", "resolved")}
    skipped = []

    row = weather_service.usable_for_alerts(farm)
    if row:
        _apply(farm, user, _weather_specs(farm, row), ["wx:"], source_wx=row["id"], report=report)
    else:
        latest = weather_service.latest_for(farm)
        skipped.append({"scope": "weather", "reason": "no_coordinates" if farm.get("latitude") is None else "no_weather_snapshot" if not latest else "weather_snapshot_too_old",
                        "detail": "Weather alerts need a snapshot retrieved within the last %d minutes; existing weather alerts were left unchanged." % weather_service.get_settings().weather_alert_max_age_minutes})

    for scope, fn, prefix in (("fertilizer", _fertilizer_specs, "fert:"), ("crop", _crop_specs, "crop:")):
        res, why = fn(user, farm, now)
        if res is None:
            skipped.append({"scope": scope, "reason": why})
        else:
            specs, run = res
            _apply(farm, user, specs, [prefix], source_run=run["id"], report=report)

    _apply(farm, user, _farm_specs(farm), ["farm:"], report=report)
    return {"evaluated_at": weather_service.iso(now), "rule_version": RULE_VERSION, **{k: v for k, v in report.items()},
            "counts": {k: len(v) for k, v in report.items()}, "skipped": skipped}
