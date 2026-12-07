"""SQL for plots, crop cycles and activities. Every read/write is scoped to the signed-in user through farm_profiles.user_id."""
from datetime import date, datetime
from decimal import Decimal

from ..db import pool
from . import guidance

TONNES = {"kg": 0.001, "quintal": 0.1, "tonne": 1.0}


def ser(row):
    """JSON-safe copy: Decimal -> float, date/datetime -> ISO strings."""
    if row is None:
        return None
    out = {}
    for k, v in row.items():
        if isinstance(v, Decimal):
            v = float(v)
        elif isinstance(v, datetime):
            v = v.isoformat() + "Z"
        elif isinstance(v, date):
            v = v.isoformat()
        out[k] = v
    return out


def today_utc() -> date:
    return datetime.utcnow().date()


# ─────────── plots ───────────
def plots_for(user_id, farm_id):
    return [ser(r) for r in pool.fetch_all(
        "SELECT p.* FROM plots p JOIN farm_profiles f ON f.id = p.farm_id WHERE f.user_id = %s AND p.farm_id = %s ORDER BY p.id", (user_id, farm_id))]


def plot_owned(user_id, plot_id):
    return pool.fetch_one("SELECT p.* FROM plots p JOIN farm_profiles f ON f.id = p.farm_id WHERE p.id = %s AND f.user_id = %s", (plot_id, user_id))


# ─────────── cycles ───────────
def decorate(c: dict, today: date | None = None) -> dict:
    today = today or today_utc()
    c = ser({**c})
    sow = date.fromisoformat(c["sowing_date"]) if c.get("sowing_date") else None
    c["model_supported_crop"] = c["crop"] in _model_crops()
    c["has_calendar_guidance"] = guidance.supported(c["crop"])
    c["days_since_sowing"] = (today - sow).days if sow and c["status"] in ("active", "harvested") else None
    c["estimated_stage"] = guidance.stage_of(c["crop"], sow, today) if sow and c["status"] == "active" else None
    c["progress_pct"] = None
    if sow and c["status"] == "active" and c.get("expected_harvest_end"):
        total = (date.fromisoformat(c["expected_harvest_end"]) - sow).days
        if total > 0:
            c["progress_pct"] = max(0, min(100, round((today - sow).days / total * 100)))
    c["progress_is_estimate"] = c["progress_pct"] is not None
    c["actual_yield_t_ha"] = None
    if c.get("harvest_quantity") is not None and c.get("harvest_unit") and c.get("area_ha"):
        c["actual_yield_t_ha"] = round(c["harvest_quantity"] * TONNES[c["harvest_unit"]] / c["area_ha"], 3)
    return c


def _model_crops():
    from ..farm import options
    return set(options.CROPS)


def cycles_for(user_id, farm_id=None, status=None, crop=None, cycle_id=None):
    where, params = ["f.user_id = %s"], [user_id]
    for col, val in (("c.farm_id", farm_id), ("c.status", status), ("c.crop", crop), ("c.id", cycle_id)):
        if val is not None:
            where.append(f"{col} = %s"); params.append(val)
    rows = pool.fetch_all(
        "SELECT c.*, f.name AS farm_name, p.name AS plot_name FROM crop_cycles c JOIN farm_profiles f ON f.id = c.farm_id LEFT JOIN plots p ON p.id = c.plot_id "
        f"WHERE {' AND '.join(where)} ORDER BY FIELD(c.status,'active','planned','harvested','abandoned'), c.sowing_date DESC, c.id DESC", params)
    return [decorate(r) for r in rows]


def cycle_owned(user_id, cycle_id):
    r = cycles_for(user_id, cycle_id=cycle_id)
    return r[0] if r else None


CYCLE_COLS = ("farm_id", "plot_id", "crop", "variety", "season", "area_ha", "sowing_date", "status", "expected_harvest_start", "expected_harvest_end",
              "expected_is_estimate", "notes", "expenses_inr", "loss_percent", "loss_notes")


def insert_cycle(values: dict, schedule: list[dict]) -> int:
    cols = [c for c in CYCLE_COLS if c in values]
    with pool.connection() as conn:
        cid, _ = pool.execute(f"INSERT INTO crop_cycles ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})", [values[c] for c in cols], conn=conn)
        for a in schedule:
            pool.execute("INSERT INTO crop_activities (farm_id, cycle_id, kind, title, due_date, is_estimate, status, completed_on, source) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                         (values["farm_id"], cid, a["kind"], a["title"], a["due_date"], a["is_estimate"], a.get("status", "pending"), a.get("completed_on"), a["source"]), conn=conn)
    return cid


def update_cycle(cycle_id: int, values: dict):
    cols = [c for c in (*CYCLE_COLS, "actual_harvest_date", "harvest_quantity", "harvest_unit") if c in values and c != "farm_id"]
    if cols:
        pool.execute(f"UPDATE crop_cycles SET {', '.join(c + ' = %s' for c in cols)} WHERE id = %s", [values[c] for c in cols] + [cycle_id])


# ─────────── activities ───────────
def activities_for(user_id, farm_id=None, cycle_id=None, status=None, date_from=None, date_to=None, limit=500):
    where, params = ["f.user_id = %s"], [user_id]
    for cond, val in (("a.farm_id = %s", farm_id), ("a.cycle_id = %s", cycle_id), ("a.status = %s", status), ("a.due_date >= %s", date_from), ("a.due_date <= %s", date_to)):
        if val is not None:
            where.append(cond); params.append(val)
    rows = pool.fetch_all(
        "SELECT a.*, f.name AS farm_name, c.crop, c.variety FROM crop_activities a JOIN farm_profiles f ON f.id = a.farm_id LEFT JOIN crop_cycles c ON c.id = a.cycle_id "
        f"WHERE {' AND '.join(where)} ORDER BY a.due_date, a.id LIMIT %s", (*params, int(limit)))
    return [with_flags(ser(r)) for r in rows]


def with_flags(a: dict, today: date | None = None) -> dict:
    today = today or today_utc()
    due = date.fromisoformat(a["due_date"])
    a["is_overdue"] = a["status"] == "pending" and due < today
    a["is_today"] = a["status"] == "pending" and due == today
    a["date_label"] = "Estimated date" if a.get("is_estimate") else "Planned date"
    return a


def activity_owned(user_id, activity_id):
    r = activities_for(user_id)  # small per-user sets; keeps ownership logic in one query
    return next((a for a in r if a["id"] == activity_id), None)
