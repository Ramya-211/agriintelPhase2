"""Farm Health Indicator (rule-based summary — NOT an ML prediction and NOT a scientific diagnosis).

Formula health-v1 (documented in docs/phase6.md):
  overall = Σ(weight_i × score_i) / Σ(weight_i)   over the components that can be calculated, each score 0–100.

  component              weight  score
  nutrient_fit              40   mean of N, P, K scores for the profile's N/P/K against the current crop's reference band:
                                 100 inside the P25–P75 band; falls linearly to 50 at the crop's P10 (low side) / P90 (high side), reaching 0 at twice that distance.
                                 Needs: current_crop, nitrogen, phosphorus, potassium in the profile.
  weather_conditions        40   100 minus penalties for each forecast weather risk in a snapshot retrieved ≤ WEATHER_ALERT_MAX_AGE_MINUTES ago
                                 (critical 50, high 30, medium 15, low 5), floored at 0. Needs: coordinates + a fresh snapshot.
  profile_completeness      20   the profile completeness percentage (a data-confidence measure, not an agronomic one).
  yield_vs_baseline          0   NOT USED: the yield model gives a state-level reference, not a measurement for this farm, so comparing it
                                 with its own state baseline says nothing about farm health. Shown as unavailable by design.

Missing-data policy: a missing component is never scored as 0 or 100; it is left out and the remaining weights are re-normalised.
  status "complete"    – nutrient_fit and weather_conditions and profile_completeness all available
  status "partial"     – exactly one of nutrient_fit / weather_conditions available (score shown with coverage %, flagged as partial)
  status "unavailable" – neither agronomic component available: no score is produced and none is saved.
"""
import json
from hashlib import sha256

from ..db.repositories import health as health_repo
from ..farm import completeness
from ..ml import  registry
from ..ml.crop import InvalidInput
from ..weather import service as weather_service

FORMULA_VERSION = "health-v1"
LABEL = "Rule-based summary of your farm data. It is not a machine-learning prediction or a scientific diagnosis."
WEIGHTS =  {"weather_conditions": 40, "profile_completeness": 20}
PENALTY = {"critical": 50, "high": 30, "medium": 15, "low": 5, "info": 0}
SAVE_MIN_GAP_SECONDS = 3600


def nutrient_score(value: float, ref: dict) -> float:
    p10, p25, p75, p90 = ref["p10"], ref["p25"], ref["p75"], ref["p90"]
    if p25 <= value <= p75:
        return 100.0
    if value < p25:
        d, w = p25 - value, (p25 - p10)
    else:
        d, w = value - p75, (p90 - p75)
    w = w if w > 1e-9 else max(p75 - p25, 1.0)
    return round(max(0.0, 100.0 - 50.0 * d / w), 1)


def _unavailable(key, label, reason, needs):
    return {"key": key, "label": label, "weight": WEIGHTS[key], "available": False, "score": None, "reason": reason, "needs": needs}

 

def _weather_component(farm):
    label, needs = "Weather conditions", ["latitude", "longitude", "fresh weather snapshot"]
    if farm.get("latitude") is None or farm.get("longitude") is None:
        return _unavailable("weather_conditions", label, "Your profile has no location, so weather can't be assessed.", needs)
    row = weather_service.usable_for_alerts(farm)
    if row is None:
        return _unavailable("weather_conditions", label, "No weather snapshot from the last %d minutes is stored. Open the weather view to retrieve one; older data isn't used." % weather_service.get_settings().weather_alert_max_age_minutes, needs)
    risks = weather_service.risks_for(row["payload_json"], farm)
    pen = sum(PENALTY[r["severity"]] for r in risks)
    score = float(max(0, 100 - pen))
    return {"key": "weather_conditions", "label": label, "weight": WEIGHTS["weather_conditions"], "available": True, "score": score,
            "inputs": [{"risk": r["type"], "severity": r["severity"], "penalty": PENALTY[r["severity"]]} for r in risks],
            "explanation": (f"{len(risks)} weather risk(s) in the 7-day forecast cost {pen} points." if risks else "No weather risks against the documented thresholds in the 7-day forecast."),
            "source": {"type": "weather_snapshot", "id": row["id"], "retrieved_at": weather_service.iso(row["fetched_at"]), "kind": "forecast"}}


def _completeness_component(farm):
    c = completeness.compute(farm)
    return {"key": "profile_completeness", "label": "Profile completeness", "weight": WEIGHTS["profile_completeness"], "available": True, "score": float(c["pct"]),
            "inputs": {"missing": [m["key"] for m in c["missing"]]},
            "explanation": f"Your profile is {c['pct']}% complete. This reflects how much of your own data the analyses can use, not how healthy the farm is.",
            "source": {"type": "profile", "href": "/api/farm"}}


def compute(farm: dict) -> dict:
    comps = [_weather_component(farm), _completeness_component(farm)]
    comps.append({"key": "yield_vs_baseline", "label": "Yield vs baseline", "weight": 0, "available": False, "score": None,
                  "reason": "Not used: the yield forecast is a state-level reference, not a measurement of this farm, so it can't be scored as farm health.", "needs": []})
    live = [c for c in comps if c["available"]]
    agronomic = [c for c in live if c["key"] in ("nutrient_fit", "weather_conditions")]
    total_w = sum(c["weight"] for c in live)
    missing = [{"component": c["key"], "reason": c["reason"]} for c in comps if not c["available"] and c["key"] != "yield_vs_baseline"]
    base = {"formula_version": FORMULA_VERSION, "label": LABEL, "weights": WEIGHTS, "components": comps, "missing": missing, "is_ml": False}
    if not agronomic:
        return {**base, "status": "unavailable", "score": None, "coverage_pct": 0,
                "message": "There isn't enough data for a health score yet. It needs your soil N/P/K with a current crop, or a recent weather snapshot."}
    score = round(sum(c["weight"] * c["score"] for c in live) / total_w, 1)
    for c in live:
        share = c["weight"] / total_w
        c["weight_in_score_pct"] = round(share * 100, 1)
        c["points_contributed"] = round(share * c["score"], 1)
        c["points_lost"] = round(share * (100 - c["score"]), 1)
    status = "complete" if len(agronomic) == 2 else "partial"
    return {**base, "status": status, "score": score, "coverage_pct": round(sum(WEIGHTS[c["key"]] for c in live) / sum(WEIGHTS.values()) * 100),
            "message": ("All components could be calculated." if status == "complete" else "Partial score: " + "; ".join(m["reason"] for m in missing))}


def _fingerprint(result) -> str:
    return sha256(json.dumps([(c["key"], c["score"]) for c in result["components"]], sort_keys=True).encode()).hexdigest()


def save_snapshot(farm: dict, result: dict | None = None) -> dict:
    """Persist a snapshot only for a valid (complete/partial) score; skip exact repeats within an hour."""
    result = result or compute(farm)
    if result["score"] is None:
        return {"saved": False, "reason": "unavailable", "message": result["message"]}
    last = health_repo.latest(farm["id"])
    fp = _fingerprint(result)
    if last and last["components_json"].get("fingerprint") == fp and (weather_service.now_utc() - last["created_at"]).total_seconds() < SAVE_MIN_GAP_SECONDS:
        return {"saved": False, "reason": "unchanged_recently", "snapshot_id": last["id"]}
    payload = {"status": result["status"], "coverage_pct": result["coverage_pct"], "fingerprint": fp, "components": result["components"], "missing": result["missing"]}
    sid = health_repo.add(farm["id"], result["score"], payload, FORMULA_VERSION)
    return {"saved": True, "snapshot_id": sid}


def history(farm: dict, since=None) -> dict:
    pts = [{"id": r["id"], "created_at": weather_service.iso(r["created_at"]), "score": r["score"], "status": r["components_json"].get("status"),
            "coverage_pct": r["components_json"].get("coverage_pct"), "formula_version": r["formula_version"]} for r in health_repo.series(farm["id"], since)]
    delta = None
    if len(pts) >= 2 and pts[-1]["status"] == pts[-2]["status"] and pts[-1]["formula_version"] == pts[-2]["formula_version"]:
        delta = round(pts[-1]["score"] - pts[-2]["score"], 1)
    return {"points": pts, "latest_change": delta,
            "note": "Only saved snapshots are shown; nothing is interpolated or back-filled. Partial and complete scores use different inputs and are not directly comparable.",
            "label": LABEL}
