"""Farms (several per user), plots, crop cycles, calendar activities. Ids from the client are always checked against the signed-in user."""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Query

from ..db import pool
from ..db.repositories import farms
from ..deps import current_user
from ..errors import AppError
from ..farm import completeness
from ..farm.schemas import FarmIn
from . import guidance, store
from .schemas import ActivityIn, CycleIn, HarvestIn, PlotIn

router = APIRouter(prefix="/api", tags=["lifecycle"])


def _404(what):
    return AppError(404, "not_found", f"{what} not found.")


def _bad(field, msg):
    return AppError(422, "validation_error", msg, [{"field": field, "message": msg}])


def _farm(user, farm_id):
    f = farms.get_owned(user["id"], farm_id)
    if not f:
        raise _404("Farm")
    return f


# ───────────── farms ─────────────
def _farm_card(f):
    cyc = pool.fetch_one("SELECT COUNT(*) n, COUNT(DISTINCT crop) crops, SUM(status='active') active FROM crop_cycles WHERE farm_id = %s", (f["id"],))
    return {**f, "completeness": completeness.compute(f), "cycle_count": cyc["n"], "crop_count": cyc["crops"], "active_cycles": int(cyc["active"] or 0),
            "plot_count": pool.fetch_one("SELECT COUNT(*) n FROM plots WHERE farm_id = %s", (f["id"],))["n"]}


@router.get("/farms")
def list_farms(user: dict = Depends(current_user)):
    selected = farms.get_by_user(user["id"])
    return {"items": [_farm_card(store.ser(f)) for f in farms.list_for_user(user["id"])], "selected_id": selected["id"] if selected else None}


@router.post("/farms", status_code=201)
def create_farm(body: FarmIn, user: dict = Depends(current_user)):
    values = body.model_dump(exclude_unset=True)
    if not values.get("name"):
        raise _bad("name", "Give your farm a name.")
    if pool.fetch_one("SELECT COUNT(*) n FROM farm_profiles WHERE user_id = %s", (user["id"],))["n"] >= 25:
        raise AppError(409, "farm_limit", "You can have up to 25 farms.")
    return _farm_card(store.ser(farms.create(user["id"], values, completeness.compute(values)["pct"])))


@router.get("/farms/{farm_id}")
def get_farm(farm_id: int, user: dict = Depends(current_user)):
    f = _farm(user, farm_id)
    return {**_farm_card(store.ser(f)), "plots": store.plots_for(user["id"], farm_id), "cycles": store.cycles_for(user["id"], farm_id=farm_id)}


@router.patch("/farms/{farm_id}")
def update_farm(farm_id: int, body: FarmIn, user: dict = Depends(current_user)):
    f = _farm(user, farm_id)
    values = body.model_dump(exclude_unset=True)
    if "name" in values and not values["name"]:
        raise _bad("name", "Your farm needs a name.")
    pct = completeness.compute({**f, **values})["pct"]
    return _farm_card(store.ser(farms.update_owned(user["id"], farm_id, values, pct)))


@router.delete("/farms/{farm_id}")
def delete_farm(farm_id: int, user: dict = Depends(current_user)):
    _farm(user, farm_id)
    farms.delete_owned(user["id"], farm_id)           # plots, cycles, activities, analyses, weather and alerts of this farm cascade
    return {"deleted": True}


# ───────────── plots ─────────────
@router.get("/farms/{farm_id}/plots")
def list_plots(farm_id: int, user: dict = Depends(current_user)):
    _farm(user, farm_id)
    return {"items": store.plots_for(user["id"], farm_id)}


@router.post("/farms/{farm_id}/plots", status_code=201)
def create_plot(farm_id: int, body: PlotIn, user: dict = Depends(current_user)):
    _farm(user, farm_id)
    if not body.name:
        raise _bad("name", "Give the plot a name.")
    if pool.fetch_one("SELECT id FROM plots WHERE farm_id = %s AND name = %s", (farm_id, body.name)):
        raise _bad("name", "This farm already has a plot with that name.")
    pid, _ = pool.execute("INSERT INTO plots (farm_id, name, area_ha, soil_type, irrigation, notes) VALUES (%s,%s,%s,%s,%s,%s)",
                          (farm_id, body.name, body.area_ha, body.soil_type, body.irrigation, body.notes))
    return store.ser(store.plot_owned(user["id"], pid))


@router.patch("/plots/{plot_id}")
def update_plot(plot_id: int, body: PlotIn, user: dict = Depends(current_user)):
    p = store.plot_owned(user["id"], plot_id)
    if not p:
        raise _404("Plot")
    v = body.model_dump(exclude_unset=True)
    if "name" in v and not v["name"]:
        raise _bad("name", "A plot needs a name.")
    if "name" in v and v["name"] != p["name"] and pool.fetch_one("SELECT id FROM plots WHERE farm_id = %s AND name = %s", (p["farm_id"], v["name"])):
        raise _bad("name", "This farm already has a plot with that name.")
    if v:
        pool.execute(f"UPDATE plots SET {', '.join(k + ' = %s' for k in v)} WHERE id = %s", [*v.values(), plot_id])
    return store.ser(store.plot_owned(user["id"], plot_id))


@router.delete("/plots/{plot_id}")
def delete_plot(plot_id: int, user: dict = Depends(current_user)):
    if not store.plot_owned(user["id"], plot_id):
        raise _404("Plot")
    pool.execute("DELETE FROM plots WHERE id = %s", (plot_id,))          # cycles keep existing (plot_id set NULL)
    return {"deleted": True}


# ───────────── crop cycles ─────────────
def _validate_cycle_refs(user, farm_id, plot_id):
    if plot_id is not None:
        p = store.plot_owned(user["id"], plot_id)
        if not p or p["farm_id"] != farm_id:
            raise _bad("plot_id", "Choose a plot that belongs to this farm.")


@router.get("/crop-cycles")
def list_cycles(farm_id: int | None = None, status: str | None = Query(None, pattern="^(planned|active|harvested|abandoned)$"), crop: str | None = None,
                user: dict = Depends(current_user)):
    if farm_id is not None:
        _farm(user, farm_id)
    return {"items": store.cycles_for(user["id"], farm_id=farm_id, status=status, crop=crop)}


@router.post("/crop-cycles", status_code=201)
def create_cycle(body: CycleIn, user: dict = Depends(current_user)):
    farm = farms.get_owned(user["id"], body.farm_id) if body.farm_id else farms.get_by_user(user["id"])
    if not farm:
        raise _bad("farm_id", "Choose one of your farms.") if body.farm_id else AppError(409, "farm_profile_required", "Create a farm first.", {"next": "/app/farms"})
    if not body.crop:
        raise _bad("crop", "Choose or type a crop.")
    _validate_cycle_refs(user, farm["id"], body.plot_id)
    today = store.today_utc()
    v = {"farm_id": farm["id"], **body.model_dump(exclude={"farm_id", "generate_schedule"}, exclude_unset=True)}
    v["status"] = body.status or ("planned" if body.sowing_date and body.sowing_date > today else "active" if body.sowing_date else "planned")
    sched = []
    if body.sowing_date and guidance.supported(body.crop):
        lo, hi = guidance.harvest_window(body.crop, body.sowing_date)
        if not body.expected_harvest_start and not body.expected_harvest_end:
            v["expected_harvest_start"], v["expected_harvest_end"], v["expected_is_estimate"] = lo, hi, 1
        if body.generate_schedule:
            # Only upcoming estimates are generated: for a crop already in the ground we don't know what the farmer did on past dates,
            # and inventing overdue tasks would be noise. They can add or backfill real activities themselves.
            sched = [a for a in guidance.schedule(body.crop, body.sowing_date) if a["due_date"] >= today]
    if body.sowing_date:
        done = body.sowing_date <= today
        sched.insert(0, {"kind": "sowing", "title": f"Sow {body.crop}", "due_date": body.sowing_date, "is_estimate": 0, "source": "user",
                         "status": "done" if done else "pending", "completed_on": body.sowing_date if done else None})
    cid = store.insert_cycle(v, sched)
    return store.cycle_owned(user["id"], cid)


@router.get("/crop-cycles/{cycle_id}")
def get_cycle(cycle_id: int, user: dict = Depends(current_user)):
    c = store.cycle_owned(user["id"], cycle_id)
    if not c:
        raise _404("Crop cycle")
    runs = pool.fetch_all("SELECT id, kind, headline, created_at FROM analysis_runs WHERE crop_cycle_id = %s AND user_id = %s ORDER BY created_at DESC LIMIT 20", (cycle_id, user["id"]))
    return {**c, "activities": store.activities_for(user["id"], cycle_id=cycle_id), "analyses": [store.ser(r) for r in runs],
            "guidance_note": guidance.GUIDE_NOTE if c["expected_is_estimate"] else None}


@router.patch("/crop-cycles/{cycle_id}")
def update_cycle(cycle_id: int, body: CycleIn, user: dict = Depends(current_user)):
    c = store.cycle_owned(user["id"], cycle_id)
    if not c:
        raise _404("Crop cycle")
    v = body.model_dump(exclude={"farm_id", "generate_schedule"}, exclude_unset=True)
    if "crop" in v and not v["crop"]:
        raise _bad("crop", "A crop is required.")
    _validate_cycle_refs(user, c["farm_id"], v.get("plot_id"))
    if ("expected_harvest_start" in v or "expected_harvest_end" in v):
        v["expected_is_estimate"] = 0                      # the farmer set the window themselves
    store.update_cycle(cycle_id, v)
    return store.cycle_owned(user["id"], cycle_id)


@router.post("/crop-cycles/{cycle_id}/harvest")
def record_harvest(cycle_id: int, body: HarvestIn, user: dict = Depends(current_user)):
    c = store.cycle_owned(user["id"], cycle_id)
    if not c:
        raise _404("Crop cycle")
    if c.get("sowing_date") and body.actual_harvest_date < date.fromisoformat(c["sowing_date"]):
        raise _bad("actual_harvest_date", "Harvest can't be before the sowing date.")
    store.update_cycle(cycle_id, {**body.model_dump(exclude_none=True), "status": "harvested"})
    pool.execute("UPDATE crop_activities SET status = 'done', completed_on = %s WHERE cycle_id = %s AND kind = 'harvest' AND status = 'pending'", (body.actual_harvest_date, cycle_id))
    return store.cycle_owned(user["id"], cycle_id)


@router.delete("/crop-cycles/{cycle_id}")
def delete_cycle(cycle_id: int, user: dict = Depends(current_user)):
    if not store.cycle_owned(user["id"], cycle_id):
        raise _404("Crop cycle")
    pool.execute("DELETE FROM crop_cycles WHERE id = %s", (cycle_id,))
    return {"deleted": True}


# ───────────── activities / calendar ─────────────
@router.get("/activities")
def list_activities(farm_id: int | None = None, cycle_id: int | None = None, status: str | None = Query(None, pattern="^(pending|done|skipped)$"),
                    date_from: date | None = None, date_to: date | None = None, user: dict = Depends(current_user)):
    if farm_id is not None:
        _farm(user, farm_id)
    items = store.activities_for(user["id"], farm_id, cycle_id, status, date_from, date_to)
    return {"items": items, "overdue": sum(1 for a in items if a["is_overdue"]), "today": store.today_utc().isoformat()}


@router.post("/activities", status_code=201)
def create_activity(body: ActivityIn, user: dict = Depends(current_user)):
    if not body.title or not body.kind or not body.due_date:
        raise AppError(422, "validation_error", "Activity type, title and date are required.",
                       [{"field": f, "message": "Required."} for f, v in (("kind", body.kind), ("title", body.title), ("due_date", body.due_date)) if not v])
    cycle = store.cycle_owned(user["id"], body.cycle_id) if body.cycle_id else None
    if body.cycle_id and not cycle:
        raise _bad("cycle_id", "Choose one of your crop cycles.")
    farm = farms.get_owned(user["id"], cycle["farm_id"]) if cycle else (farms.get_owned(user["id"], body.farm_id) if body.farm_id else farms.get_by_user(user["id"]))
    if not farm:
        raise _bad("farm_id", "Choose one of your farms.")
    aid, _ = pool.execute("INSERT INTO crop_activities (farm_id, cycle_id, kind, title, due_date, is_estimate, notes, source) VALUES (%s,%s,%s,%s,%s,0,%s,'user')",
                          (farm["id"], body.cycle_id, body.kind, body.title.strip(), body.due_date, body.notes))
    return store.activity_owned(user["id"], aid)


@router.patch("/activities/{activity_id}")
def update_activity(activity_id: int, body: ActivityIn, user: dict = Depends(current_user)):
    a = store.activity_owned(user["id"], activity_id)
    if not a:
        raise _404("Activity")
    v = body.model_dump(exclude={"cycle_id", "farm_id"}, exclude_unset=True)
    for k in ("title", "kind", "due_date"):
        if k in v and not v[k]:
            raise _bad(k, "This can't be empty.")
    if v.get("status") == "done" and "completed_on" not in v:
        v["completed_on"] = store.today_utc()
    if v.get("status") in ("pending", "skipped"):
        v["completed_on"] = None
    if "due_date" in v and v["due_date"].isoformat() != a["due_date"]:
        v["is_estimate"] = 0                                 # the farmer chose this date: no longer an estimate
    if v:
        pool.execute(f"UPDATE crop_activities SET {', '.join(k + ' = %s' for k in v)} WHERE id = %s", [*v.values(), activity_id])
    return store.activity_owned(user["id"], activity_id)


@router.delete("/activities/{activity_id}")
def delete_activity(activity_id: int, user: dict = Depends(current_user)):
    if not store.activity_owned(user["id"], activity_id):
        raise _404("Activity")
    pool.execute("DELETE FROM crop_activities WHERE id = %s", (activity_id,))
    return {"deleted": True}
