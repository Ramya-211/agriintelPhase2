"""Dashboard summary and today's tip. Everything comes from the signed-in farmer's own records; nothing is invented."""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Query

from ..db import pool
from ..db.repositories import farms
from ..deps import current_user
from ..weather import service as wx
from . import store, tips

router = APIRouter(prefix="/api", tags=["dashboard"])


def _day(today: date | None) -> date:
    """Client may pass its local calendar date; it must be within one day of the server's UTC date."""
    utc = store.today_utc()
    return today if today and abs((today - utc).days) <= 1 else utc


@router.get("/tips/today")
def tip_today(today: date | None = Query(None), user: dict = Depends(current_user)):
    return tips.today_tip(user, _day(today))


def _weather_block(farm):
    if not farm:
        return {"available": False, "reason": "no_farm"}
    if farm.get("latitude") is None or farm.get("longitude") is None:
        return {"available": False, "reason": "coordinates_required", "message": "Add your farm's location to see weather."}
    row = wx.latest_for(farm)
    if not row:
        return {"available": False, "reason": "no_snapshot", "message": "No weather has been fetched for this farm yet. Open Weather and press Refresh."}
    p = row["payload_json"]
    fr = wx.freshness(row)
    return {"available": True, "freshness": fr, "source": p["source"], "location": p["location"], "current": p["current"],
            "forecast": [{k: d.get(k) for k in ("date", "temperature_2m_max", "temperature_2m_min", "precipitation_sum", "precipitation_probability_max")} for d in p["daily"][:5]],
            "risks": [{"type": r["type"], "severity": r["severity"], "title": r["title"]} for r in wx.risks_for(p, farm)] if not fr["is_stale"] else []}


def _recent(user_id, today):
    ev = []
    for r in pool.fetch_all("SELECT kind, headline, created_at FROM analysis_runs WHERE user_id = %s ORDER BY created_at DESC LIMIT 8", (user_id,)):
        label = {"crop": "Crop recommendation", "yield": "Yield forecast", "fertilizer": "Soil analysis"}[r["kind"]]
        ev.append({"at": r["created_at"], "kind": r["kind"], "title": f"{label} completed", "detail": r["headline"]})
    for r in pool.fetch_all("SELECT a.title, a.completed_on, a.updated_at, c.crop FROM crop_activities a JOIN farm_profiles f ON f.id = a.farm_id LEFT JOIN crop_cycles c ON c.id = a.cycle_id "
                            "WHERE f.user_id = %s AND a.status = 'done' ORDER BY a.updated_at DESC LIMIT 8", (user_id,)):
        ev.append({"at": r["updated_at"], "kind": "activity", "title": f"Completed: {r['title']}", "detail": r["crop"] or ""})
    for r in pool.fetch_all("SELECT c.crop, c.created_at, f.name FROM crop_cycles c JOIN farm_profiles f ON f.id = c.farm_id WHERE f.user_id = %s ORDER BY c.created_at DESC LIMIT 8", (user_id,)):
        ev.append({"at": r["created_at"], "kind": "cycle", "title": f"Crop added: {r['crop'].title()}", "detail": r["name"]})
    ev.sort(key=lambda e: e["at"], reverse=True)
    return [store.ser(e) for e in ev[:8]]


@router.get("/dashboard")
def dashboard(today: date | None = Query(None), user: dict = Depends(current_user)):
    day = _day(today)
    uid = user["id"]
    farm = farms.get_by_user(uid)
    agg = pool.fetch_one("SELECT COUNT(*) farms, COALESCE(SUM(area_ha),0) area FROM farm_profiles WHERE user_id = %s", (uid,))
    cyc = pool.fetch_one("SELECT COUNT(DISTINCT c.crop) crops, COALESCE(SUM(c.status='active'),0) active, COALESCE(SUM(c.status='active' AND c.area_ha IS NOT NULL),0) a "
                         "FROM crop_cycles c JOIN farm_profiles f ON f.id = c.farm_id WHERE f.user_id = %s", (uid,))
    cultivated = pool.fetch_one("SELECT COALESCE(SUM(c.area_ha),0) a FROM crop_cycles c JOIN farm_profiles f ON f.id = c.farm_id WHERE f.user_id = %s AND c.status = 'active'", (uid,))["a"]
    pending = store.activities_for(uid, status="pending", date_to=day + timedelta(days=14))
    for a in pending:
        store.with_flags(a, day)
    harvests = pool.fetch_one("SELECT COUNT(*) n FROM crop_cycles c JOIN farm_profiles f ON f.id = c.farm_id WHERE f.user_id = %s AND c.status = 'active' AND c.expected_harvest_start <= %s AND c.expected_harvest_end >= %s",
                              (uid, day + timedelta(days=30), day))["n"]
    cycles = [c for c in store.cycles_for(uid, status="active")][:6]
    soil = pool.fetch_one("SELECT r.id, r.created_at, r.input_json, r.headline, fa.target_crop, fa.n_status, fa.p_status, fa.k_status FROM analysis_runs r JOIN fertilizer_analyses fa ON fa.run_id = r.id "
                          "WHERE r.user_id = %s ORDER BY r.created_at DESC, r.id DESC LIMIT 1", (uid,))
    yld = pool.fetch_one("SELECT r.id, r.created_at, y.crop, y.state, y.season, y.predicted_t_ha, y.interval_low, y.interval_high FROM analysis_runs r JOIN yield_predictions y ON y.run_id = r.id "
                         "WHERE r.user_id = %s ORDER BY r.created_at DESC, r.id DESC LIMIT 1", (uid,))
    alerts_open = pool.fetch_one("SELECT COUNT(*) n FROM alerts a JOIN farm_profiles f ON f.id = a.farm_id WHERE f.user_id = %s AND a.resolved_at IS NULL", (uid,))["n"]
    soil_out = None
    if soil:
        vals = pool.jload(soil["input_json"])
        st = [soil["n_status"], soil["p_status"], soil["k_status"]]
        soil_out = {"run_id": soil["id"], "at": store.ser({"d": soil["created_at"]})["d"], "crop": soil["target_crop"], "values": {k: vals.get(k) for k in ("N", "P", "K")},
                    "statuses": {"N": soil["n_status"], "P": soil["p_status"], "K": soil["k_status"]}, "optimal_count": st.count("optimal"),
                    "note": "Compared with the typical band for the crop in the crop dataset (rule-based; not a laboratory result)."}
    return {
        "today": day.isoformat(),
        "farm": store.ser(farm) if farm else None,
        "totals": {"farms": agg["farms"], "area_ha": float(agg["area"]), "cultivated_ha": float(cultivated), "crops": cyc["crops"], "active_cycles": int(cyc["active"]), "harvests_next_30_days": harvests},
        "upcoming": [a for a in pending if not a["is_overdue"]][:8],
        "overdue": [a for a in pending if a["is_overdue"]][:8],
        "overdue_total": sum(1 for a in pending if a["is_overdue"]),
        "tip": tips.today_tip(user, day),
        "weather": _weather_block(farm),
        "alerts_open": alerts_open,
        "soil": soil_out,
        "yield": store.ser(yld) if yld else None,
        "cycles": cycles,
        "recent": _recent(uid, day),
        "has_any_records": bool(agg["farms"]),
    }
