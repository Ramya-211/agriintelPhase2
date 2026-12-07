"""Evidence-backed insight cards from deterministic rules over real application data. No LLM; nothing invented.
If data is missing the card says so (an honest incomplete-data state) instead of guessing."""
from ..alerts import engine as alert_engine
from ..db.repositories import alerts, analyses
from ..farm import completeness
from ..weather import service as ws
from ..weather.risks import RANK
from . import health

PRIORITY_NOTE = "priority: critical > high > medium > low > info"


def card(cid, category, priority, finding, why, action, evidence, reference, **extra):
    return {"id": cid, "category": category, "priority": priority, "finding": finding, "why_it_matters": why, "suggested_action": action,
            "evidence": evidence, "reference": reference, "advisory": True, **extra}


def _weather_cards(farm):
    if farm.get("latitude") is None or farm.get("longitude") is None:
        return [card("weather.no_location", "weather", "info", "Weather is unavailable because your farm has no location.", "Weather risks are calculated for your exact coordinates.",
                     "Add latitude and longitude to your farm profile.", [{"missing": ["latitude", "longitude"]}], {"type": "profile", "href": "/api/farm"})], {"state": "no_coordinates"}
    row = ws.latest_for(farm)
    if row is None:
        return [card("weather.none_retrieved", "weather", "info", "No weather has been retrieved for this location yet.", "Weather insight needs a stored provider snapshot.",
                     "Open the weather view (GET /api/weather) to retrieve it.", [], {"type": "weather", "href": "/api/weather"})], {"state": "none"}
    fr = ws.freshness(row)
    ref = {"type": "weather_snapshot", "id": row["id"], "href": "/api/weather"}
    usable = ws.usable_for_alerts(farm) is not None
    if not usable:
        return [card("weather.stale", "weather", "low", f"The latest weather snapshot is {fr['label'].lower()} and is too old to assess risks.", "Stale forecasts are not treated as current.",
                     "Retrieve fresh weather when you are online.", [{"retrieved_at": fr["retrieved_at"], "age_seconds": fr["age_seconds"]}], ref, data_freshness=fr)], {"state": "cached", **fr}
    cards = []
    for r in ws.risks_for(row["payload_json"], farm):
        cards.append(card(f"weather.{r['type']}", "crop" if r["crop_aware"] else "weather", r["severity"], r["explanation"],
                          "Forecast conditions beyond the documented threshold can affect field work and crops.", "See the linked alert for what you could consider.",
                          [{"threshold": r["threshold"], "values": r["evidence"]}], ref, data_freshness=fr))
    if not cards:
        cards.append(card("weather.clear", "weather", "info", "No weather risks against the documented thresholds in the next 7 days.", "Thresholds cover heavy rain, heat, frost, wind and, where your profile allows, dry spells and crop temperature fit.",
                          "No action suggested.", [{"checked_days": len(row["payload_json"]["daily"])}], ref, data_freshness=fr))
    return cards, {"state": fr["state"], **fr}


 


def _crop_card(user, now):
    run, why = alert_engine._fresh_run(user["id"], "crop", now)
    if not run:
        return [card("crop.not_run", "crop", "info", "You haven't run the Crop Advisor yet.", "It compares your soil and climate values with conditions typical for 22 crops.",
                     "Run the Crop Advisor (POST /api/crops/analyze).", [], {"type": "analysis", "href": "/api/crops/analyze"})], None
    o = run["output_json"]
    return [card("crop.latest", "crop", "info", f"Latest Crop Advisor result: {o['recommended']['crop']} ({o['recommended']['probability'] * 100:.0f}% model vote share).",
                 "The percentage is the share of trees voting for the crop; it is not a calibrated likelihood of success.", "Use it as one input alongside local knowledge.",
                 [{"recommended": o["recommended"], "alternatives": o["alternatives"][:2], "probability_semantics": o["probability_semantics"]["type"]}],
                 {"type": "analysis", "id": run["id"], "kind": "crop", "href": f"/api/history/{run['id']}"})], run


def _yield_card(user, farm):
    run = analyses.latest(user["id"], "yield")
    if not run:
        have = all(farm.get(f) for f in ("current_crop", "state", "season"))
        return ([card("yield.not_run", "yield", "info", "No yield reference estimate yet.", "It shows typical yield for your crop in your state, not a prediction for your farm.",
                      "Run the Yield Forecast (POST /api/yield/analyze with use_profile)." if have else "Add crop, state and season to your profile first.", [], {"type": "profile", "href": "/api/farm"})], None)
    o = run["output_json"]
    iv = o.get("interval")
    return [card("yield.latest", "yield", "info", f"Latest state-level reference: {o['crop']} in {o['state']} ≈ {o['estimate_t_ha']:.2f} t/ha.",
                 "This is typical yield for the crop in the state (state-average weather and inputs), not a measurement or forecast for your own farm.", "Compare it with your own records rather than treating it as a target.",
                 [{"estimate_t_ha": o["estimate_t_ha"], "interval": iv, "scope_warning": o["scope_warning"]}],
                 {"type": "analysis", "id": run["id"], "kind": "yield", "href": f"/api/history/{run['id']}"})], run


def build(user: dict, farm: dict) -> dict:
    now = ws.now_utc()
    comp = completeness.compute(farm)
    cards, data_state = [], {"profile_pct": comp["pct"]}

    if comp["pct"] < 100:
        top = max(comp["missing"], key=lambda m: m["weight"])
        cards.append(card("profile.incomplete", "farm", "medium" if comp["pct"] < 50 else "low", f"Your farm profile is {comp['pct']}% complete.",
                          "Analyses only use what the profile contains; nothing is assumed for missing fields.", f"Add {top['label'].lower()} next: {top['unlocks']}",
                          [{"missing": [{"key": m["key"], "label": m["label"], "unlocks": m["unlocks"]} for m in comp["missing"]]}], {"type": "profile", "href": "/api/farm"}))
    wcards, wstate = _weather_cards(farm); cards += wcards; data_state["weather"] = wstate
    ncards, nrun = _nutrient_cards(user, farm, now); cards += ncards; data_state["nutrient_analysis"] = bool(nrun)
    ccards, crun = _crop_card(user, now); cards += ccards; data_state["crop_analysis"] = bool(crun)
    ycards, yrun = _yield_card(user, farm); cards += ycards; data_state["yield_forecast"] = bool(yrun)

    counts = alerts.counts(farm["id"])
    top_alerts = alerts.search(farm["id"], "open", sort="priority", limit=3)
    serious = [a for a in top_alerts if RANK[a["priority"]] >= RANK["high"]]
    if serious:
        cards.append(card("alerts.attention", "farm", serious[0]["priority"], f"{counts['by_priority'].get('critical', 0) + counts['by_priority'].get('high', 0)} open alert(s) need attention.",
                          "High and critical alerts come from fresh data crossing documented thresholds.", "Review them and resolve those you've dealt with.",
                          [{"alert_id": a["id"], "title": a["title"], "severity": a["priority"]} for a in serious], {"type": "alerts", "href": "/api/alerts"}))

    hres = health.compute(farm)
    cards.sort(key=lambda c: -RANK[c["priority"]])
    recent = [{"id": r["id"], "kind": r["kind"], "headline": r["headline"], "is_demo": bool(r["is_demo"]), "created_at": ws.iso(r["created_at"]), "href": f"/api/history/{r['id']}"}
              for r in analyses.list_for_user(user["id"], limit=5)]
    gaps = [k for k, v in {"farm profile": comp["pct"] >= 100, "weather": wstate["state"] in ("live", "recent"), "nutrient analysis": data_state["nutrient_analysis"],
                           "crop analysis": data_state["crop_analysis"], "yield forecast": data_state["yield_forecast"]}.items() if not v]
    return {"generated_at": ws.iso(now), "farm": {"id": farm["id"], "name": farm["name"], "state": farm.get("state"), "current_crop": farm.get("current_crop")},
            "completeness": {"pct": comp["pct"], "missing": [m["key"] for m in comp["missing"]]},
            "data_state": data_state, "is_complete": not gaps, "incomplete": gaps,
            "insights": cards, "priority_order": PRIORITY_NOTE,
            "alerts": {"counts": counts, "top": [{"id": a["id"], "title": a["title"], "severity": a["priority"], "category": a["category"]} for a in top_alerts]},
            "health": {k: hres[k] for k in ("status", "score", "coverage_pct", "formula_version", "label", "message")},
            "recent_history": recent, "is_demo": bool(user.get("is_demo"))}
