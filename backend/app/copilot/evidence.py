"""Builds the evidence the model may use. EVERY query here is scoped by the authenticated user / their farm in SQL; ids from the browser are never used.

Each Evidence item has a stable label and provenance so the answer can cite it ([S1], [S2] …) and the UI can show a "Sources & context used" panel.
Nothing is computed by the LLM and nothing is invented: if a record doesn't exist we say so via `missing`."""
from dataclasses import dataclass, field

from ..db.repositories import alerts as alerts_repo, analyses
from ..farm import completeness
from ..intelligence import insights
from ..weather import service as ws
from ..weather.risks import THRESHOLDS

PROFILE_KEYS = ("name", "state", "latitude", "longitude", "area_ha", "soil_type", "soil_ph", "nitrogen", "phosphorus", "potassium", "irrigation", "current_crop", "season")


@dataclass
class Evidence:
    kind: str              # document | farm_profile | crop_analysis | yield_analysis | fertilizer_analysis | weather_snapshot | alert | history | health | farm_summary
    label: str             # human label shown in the panel
    text: str              # what the model sees
    meta: dict = field(default_factory=dict)   # what the UI may show (never secrets)
    excerpt: str = ""      # short supporting passage for the UI
    id: str = ""


def _n(v, d=2):
    return "not recorded" if v is None else (f"{v:.{d}f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v))


def _cap(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def farm_profile(farm: dict) -> Evidence:
    comp = completeness.compute(farm)
    lines = [f"{k}: {_n(farm.get(k))}" for k in PROFILE_KEYS]
    lines.append(f"profile completeness: {comp['pct']}%" + (f" (missing: {', '.join(m['key'] for m in comp['missing'])})" if comp["missing"] else ""))
    return Evidence("farm_profile", "Farm profile", "\n".join(lines), {"updated_at": ws.iso(farm.get("updated_at"))}, excerpt=f"{farm['name']} · {farm.get('state') or 'state not set'} · {comp['pct']}% complete")


def _when(run) -> str:
    return ws.iso(run["created_at"])


def crop_analysis(user) -> tuple[list[Evidence], list[str]]:
    run = analyses.latest(user["id"], "crop")
    if not run:
        return [], ["No saved crop recommendation exists for this user."]
    o, ex = run["output_json"], run["explanation_json"] or {}
    rec, alts = o["recommended"], o.get("alternatives", [])
    t = ((run.get("model") or {}).get("metrics_json") or {}).get("test") or {}
    lines = [f"Saved crop analysis #{run['id']} created {_when(run)} (is_demo={bool(run['is_demo'])}).",
             f"Model recommended: {rec['crop']} with a Random Forest vote share of {rec['probability'] * 100:.1f}%.",
             "Alternatives (vote shares): " + ", ".join(f"{a['crop']} {a['probability'] * 100:.1f}%" for a in alts[:4]) if alts else "No alternatives stored.",
             f"IMPORTANT: {o.get('probability_semantics', {}).get('text', 'Vote shares are not calibrated probabilities.')}",
             "Inputs used: " + ", ".join(f"{k}={v}" for k, v in (o.get("input") or {}).items())]
    if o.get("warnings"):
        lines.append("Model warnings: " + "; ".join(str(w.get("message", w)) if isinstance(w, dict) else str(w) for w in o["warnings"]))
    factors = ex.get("factors") or []
    if factors:
        lines.append(f"SHAP explanation (method: {ex.get('method', 'TreeSHAP')}; target class: {ex.get('target_crop')}; base rate {ex.get('base_rate_pct')}%). Contributions in percentage points of the vote share:")
        lines += [f"  - {f.get('label')}: {f.get('contribution_pts'):+.1f} pts. {f.get('sentence', '')}" for f in factors[:8]]
    else:
        lines.append("No SHAP explanation is stored with this analysis.")
    if t:
        lines.append(f"Held-out model metrics: accuracy {t.get('accuracy')}, log-loss {t.get('log_loss')}, top-1 expected calibration error {t.get('ece_top1')}.")
    ev = Evidence("crop_analysis", f"Latest crop analysis (#{run['id']})", "\n".join(lines),
                  {"run_id": run["id"], "created_at": _when(run), "href": f"/app/history/{run['id']}", "has_shap": bool(factors), "is_demo": bool(run["is_demo"]), "model_version": (run.get("model") or {}).get("version")},
                  excerpt=f"{rec['crop']} — {rec['probability'] * 100:.1f}% vote share (uncalibrated)")
    return [ev], []


def yield_analysis(user) -> tuple[list[Evidence], list[str]]:
    run = analyses.latest(user["id"], "yield")
    if not run:
        return [], ["No saved yield estimate exists for this user (unavailable crop/state combinations are not saved)."]
    o = run["output_json"]
    iv = o.get("interval")
    m = (((run.get("model") or {}).get("metrics_json") or {}).get("test_app_supported_crops")) or {}
    lines = [f"Saved yield analysis #{run['id']} created {_when(run)}.",
             f"Scope: STATE-LEVEL REFERENCE estimate for {o.get('crop')} in {o.get('state')} ({o.get('season')}). Not a measured or guaranteed yield for an individual farm.",
             f"Estimate: {o.get('estimate_t_ha')} t/ha.",
             (f"Prediction interval: {iv['low']} to {iv['high']} t/ha (nominal {iv.get('nominal')}). {iv.get('note', '')}" if iv else "No prediction interval is available for this estimate."),
             f"Scope warning shown to the user: {o.get('scope_warning')}"]
    ex = run["explanation_json"] or {}
    if ex.get("factors"):
        lines.append("Model factor effects: " + "; ".join(f"{f.get('sentence')}" for f in ex["factors"][:6]))
    if m:
        mm = m.get("model") or {}
        lines.append(f"Held-out validation (app-supported crops, n={m.get('n')}): model MAE {mm.get('mae')} t/ha, median APE {mm.get('median_ape_pct')}%; baseline (crop-state mean) MAE {(m.get('baseline_crop_state_mean') or {}).get('mae')}.")
    return [Evidence("yield_analysis", f"Latest yield estimate (#{run['id']}) — state-level reference", "\n".join(lines),
                     {"run_id": run["id"], "created_at": _when(run), "href": f"/app/history/{run['id']}", "scope": "state_level_reference"},
                     excerpt=f"{o.get('crop')} in {o.get('state')}: {o.get('estimate_t_ha')} t/ha (state-level reference)")], []


def fertilizer_analysis(user) -> tuple[list[Evidence], list[str]]:
    run = analyses.latest(user["id"], "fertilizer")
    if not run:
        return [], ["No saved nutrient/fertilizer assessment exists for this user."]
    o = run["output_json"]
    g = o.get("guidance") or {}
    lines = [f"Saved fertilizer analysis #{run['id']} created {_when(run)}. Method: RULE-BASED (not machine learning). {o.get('method_note', '')}",
             f"Crop: {o.get('crop')}. Headline: {o.get('headline')}"]
    lines += [f"  - {n.get('label')}: value {n.get('value')}, status {n.get('status')}, typical band {n.get('typical_band')}. {n.get('sentence', '')}" for n in o.get("nutrients", [])]
    if g.get("products"):
        lines.append(f"Product ranking ({g.get('method', 'composition rule')}): " + "; ".join(f"{p['product']} ({p.get('reason', '')})" for p in g["products"][:4]))
    lines.append("NO application quantity, rate or dosage exists in this analysis and none may be stated. " + str(o.get("caveat", "")))
    return [Evidence("fertilizer_analysis", f"Latest nutrient assessment (#{run['id']}) — rule-based", "\n".join(lines),
                     {"run_id": run["id"], "created_at": _when(run), "href": f"/app/history/{run['id']}", "method": "rule_based"}, excerpt=str(o.get("headline", ""))[:160])], []


def weather_snapshot(farm) -> tuple[list[Evidence], list[str]]:
    row = ws.latest_for(farm)   # stored snapshot only: chatting never triggers a hidden provider call
    if farm.get("latitude") is None or farm.get("longitude") is None:
        return [], ["The farm has no coordinates, so no weather is available."]
    if not row:
        return [], ["No stored weather snapshot exists for the farm's current location. Opening the Weather page retrieves one."]
    v = ws.view(row, farm)
    f, c = v["freshness"], v["current"]
    lines = [f"Weather snapshot #{v['snapshot_id']} from {v['source'].get('name')}, retrieved {f['retrieved_at']} — freshness: {f['state'].upper()} ({f['label']}, age {f['age_seconds'] // 60} min)."
             + (" THIS IS CACHED DATA, NOT CURRENT WEATHER." if f["is_stale"] else ""),
             f"Current block is a MODEL ANALYSIS for the location (not a station observation): temperature {c.get('temperature_2m')}, humidity {c.get('relative_humidity_2m')}, precipitation {c.get('precipitation')}, wind {c.get('wind_speed_10m')}.",
             "Forecast days are PREDICTIONS, not observations: " + "; ".join(
                 f"{d.get('date')}: max {d.get('temperature_2m_max')}, min {d.get('temperature_2m_min')}, rain {d.get('precipitation_sum')} mm" for d in v["forecast"][:7])]
    if v["risks"]:
        lines.append("Risks flagged by documented thresholds:")
        lines += [f"  - [{r['severity']}] {r['title']}: {r['explanation']} (threshold {r['threshold'].get('value')} {r['threshold'].get('unit')}; basis: {r['threshold'].get('basis')})" for r in v["risks"]]
    else:
        lines.append("No weather risks crossed the documented thresholds in this snapshot.")
    return [Evidence("weather_snapshot", f"Weather snapshot ({f['label']})", "\n".join(lines),
                     {"snapshot_id": v["snapshot_id"], "retrieved_at": f["retrieved_at"], "age_seconds": f["age_seconds"], "freshness": f["state"], "is_stale": f["is_stale"], "href": "/app/weather"},
                     excerpt=f"{v['source'].get('name')} · {f['label']}" + (" · not current" if f["is_stale"] else ""))], []


def open_alerts(farm, limit=8) -> tuple[list[Evidence], list[str]]:
    rows = alerts_repo.search(farm["id"], "open", sort="priority", limit=limit)
    if not rows:
        return [], []   # an empty alert list is a fact, reported through the status block, not a missing record
    out = []
    for a in rows:
        ev = a.get("evidence_json") or {}
        text = (f"Alert #{a['id']} [{a['priority']}] {a['title']} (category {a['category']}, created {ws.iso(a['created_at'])}, read={a['read_at'] is not None}).\n"
                f"What happened: {a['what_text']}\nWhy it matters: {a['why_text']}\nWhat you could consider: {a['action_text']}\n"
                f"Evidence: {ev.get('evidence')}\nThreshold: {ev.get('threshold')}\nSource: {ev.get('source')}")
        out.append(Evidence("alert", f"Alert #{a['id']}: {a['title']}", text, {"alert_id": a["id"], "severity": a["priority"], "href": f"/app/alerts?id={a['id']}"}, excerpt=a["what_text"][:160]))
    return out, []


def history(user, limit=8) -> tuple[list[Evidence], list[str]]:
    rows = analyses.list_for_user(user["id"], limit=limit)
    if not rows:
        return [], ["No saved analyses exist yet."]
    text = "Most recent saved analyses (newest first):\n" + "\n".join(f"  - #{r['id']} {r['kind']} · {ws.iso(r['created_at'])} · {r['headline']}" for r in rows)
    return [Evidence("history", "Recent analysis history", text, {"count": len(rows), "href": "/app/history"}, excerpt=f"{len(rows)} most recent saved analyses")], []


def farm_summary(user, farm) -> tuple[list[Evidence], list[str]]:
    d = insights.build(user, farm)
    lines = [f"Data completeness state: {d['data_state']}; gaps: {', '.join(d['incomplete']) or 'none'}.",
             f"Open alerts: {d['alerts']['counts']}.", f"Farm Health Indicator ({d['health']['formula_version']}): status {d['health']['status']}, score {d['health']['score']}, coverage {d['health']['coverage_pct']}%. {d['health']['label']} "
             "(weights 40/40/20 are a design choice, not scientifically validated)."]
    for c in d["insights"][:6]:
        lines.append(f"  - [{c['priority']}] {c['finding']} Why: {c['why_it_matters']} Suggested: {c['suggested_action']}")
    return [Evidence("farm_summary", "Farm intelligence summary", "\n".join(lines), {"generated_at": d["generated_at"], "href": "/app/overview"}, excerpt=f"Health: {d['health']['status']} · {len(d['insights'])} insight(s)")], []


def thresholds_note() -> Evidence:
    t = "; ".join(f"{k}: levels {v['levels']} {v['unit']} ({v['basis']})" for k, v in THRESHOLDS.items())
    return Evidence("document", "Weather risk thresholds (application configuration)", t, {}, excerpt="Documented thresholds used by the alert engine")


def crop_calendar(user) -> tuple[list[Evidence], list[str]]:
    """The farmer's own crop cycles, calendar and harvest records (all of THEIR farms; ownership enforced in SQL). Includes today's date so elapsed time can be computed."""
    from datetime import timedelta
    from ..lifecycle import guidance, store
    today = store.today_utc()
    cycles = store.cycles_for(user["id"])
    if not cycles:
        return [], ["No crop cycles are saved for this user. They can add crops under My Farms; any sowing date the user states in chat is unsaved, user-supplied information."]
    lines = [f"Today's date: {today.isoformat()}.", "Crop cycles saved by the farmer (dates marked 'estimate' were generated from general crop guidance, not recorded by the farmer):"]
    for c in cycles[:15]:
        bits = [f"#{c['id']} {c['crop']}" + (f" ({c['variety']})" if c.get("variety") else ""), f"farm {c['farm_name']}" + (f", plot {c['plot_name']}" if c.get("plot_name") else ""), f"status {c['status']}"]
        if c.get("sowing_date"):
            bits.append(f"sowing date {c['sowing_date']} (farmer-entered)")
        if c.get("days_since_sowing") is not None and c["status"] == "active":
            bits.append(f"{c['days_since_sowing']} days since sowing")
        if c.get("estimated_stage"):
            bits.append(f"estimated stage: {c['estimated_stage']}")
        if c.get("expected_harvest_start"):
            bits.append(f"expected harvest {c['expected_harvest_start']} to {c['expected_harvest_end']} ({'ESTIMATE from general guidance' if c['expected_is_estimate'] else 'set by farmer'})")
        if c["status"] == "harvested":
            bits.append(f"ACTUAL harvest {c.get('actual_harvest_date')}: {c.get('harvest_quantity')} {c.get('harvest_unit')}" + (f" = {c['actual_yield_t_ha']} t/ha" if c.get("actual_yield_t_ha") else ""))
        if c.get("area_ha"):
            bits.append(f"area {c['area_ha']} ha")
        lines.append("  - " + "; ".join(bits))
    acts = store.activities_for(user["id"], status="pending", date_to=today + timedelta(days=30), limit=25)
    over = [a for a in acts if a["is_overdue"]]
    soon = [a for a in acts if not a["is_overdue"]]
    lines.append("Overdue activities: " + ("; ".join(f"{a['due_date']} {a['title']}" + (f" ({a['crop']})" if a.get("crop") else "") for a in over[:8]) if over else "none"))
    lines.append("Upcoming activities in the next 30 days: " + ("; ".join(f"{a['due_date']} {a['title']}" + (f" ({a['crop']})" if a.get("crop") else "") + (" [estimate]" if a["is_estimate"] else "") for a in soon[:12]) if soon else "none saved"))
    lines.append("Calendar guidance coverage: " + ", ".join(sorted(guidance.DURATIONS)) + ". Other crops have no generated estimates. " + guidance.GUIDE_NOTE)
    n_active = sum(1 for c in cycles if c["status"] == "active")
    return [Evidence("crop_calendar", "Your crop cycles and calendar", "\n".join(lines), {"href": "/app/farms", "cycles": len(cycles), "active": n_active},
                     excerpt=f"{len(cycles)} crop cycle(s), {n_active} active · {len(over)} overdue · {len(soon)} upcoming")], []
