"""Multi-farm / multi-crop / calendar / tips / dashboard / reports (real MySQL, no mocks of our own code)."""
import csv
import io
from datetime import date, timedelta

import pytest
from app.db import pool
from tests.helpers import register

TODAY = date.today()


@pytest.fixture
def c(client):
    register(client)
    return client


def farm(c, name="Green Valley", **kw):
    r = c.post("/api/farms", json={"name": name, "state": "Karnataka", "area_ha": 5.5, **kw}); assert r.status_code == 201, r.text
    return r.json()


def cycle(c, fid, crop="rice", sow=None, **kw):
    r = c.post("/api/crop-cycles", json={"farm_id": fid, "crop": crop, "sowing_date": (sow or TODAY - timedelta(days=30)).isoformat(), "area_ha": 2.0, **kw}); assert r.status_code == 201, r.text
    return r.json()


def test_several_farms_and_selection_header_drives_existing_endpoints(c):
    a, b = farm(c, "A"), farm(c, "B", state="Punjab")
    items = c.get("/api/farms").json()["items"]
    assert [f["name"] for f in items] == ["A", "B"] and c.get("/api/farms").json()["selected_id"] == a["id"]
    assert c.get("/api/farm").json()["profile"]["name"] == "A"
    assert c.get("/api/farm", headers={"X-Farm-Id": str(b["id"])}).json()["profile"]["name"] == "B"


def test_selection_header_for_someone_elses_farm_is_ignored(c, make_client):
    mine = farm(c, "Mine")
    other = make_client(); register(other, "o@example.com"); theirs = other.post("/api/farms", json={"name": "Theirs"}).json()
    assert c.get("/api/farm", headers={"X-Farm-Id": str(theirs["id"])}).json()["profile"]["name"] == "Mine"
    assert c.get(f"/api/farms/{theirs['id']}").status_code == 404 and mine["id"] != theirs["id"]


def test_multiple_crops_in_one_farm_persist_and_reload(c):
    f = farm(c)
    for crop in ("rice", "maize", "tomato"):
        cycle(c, f["id"], crop)
    cycle(c, f["id"], "rice", sow=TODAY - timedelta(days=5))          # same crop again, another cycle
    d = c.get(f"/api/farms/{f['id']}").json()
    assert sorted(x["crop"] for x in d["cycles"]) == ["maize", "rice", "rice", "tomato"]
    assert d["crop_count"] == 3 and d["cycle_count"] == 4 and d["active_cycles"] == 4
    assert len(c.get("/api/crop-cycles", params={"farm_id": f["id"], "crop": "rice"}).json()["items"]) == 2


def test_same_crop_in_two_plots(c):
    f = farm(c)
    p1 = c.post(f"/api/farms/{f['id']}/plots", json={"name": "North", "area_ha": 1.5}).json()
    p2 = c.post(f"/api/farms/{f['id']}/plots", json={"name": "South"}).json()
    assert c.post(f"/api/farms/{f['id']}/plots", json={"name": "North"}).status_code == 422          # duplicate name
    cycle(c, f["id"], "rice", plot_id=p1["id"]); cycle(c, f["id"], "rice", plot_id=p2["id"])
    assert {x["plot_name"] for x in c.get("/api/crop-cycles").json()["items"]} == {"North", "South"}
    c.delete(f"/api/plots/{p1['id']}")
    assert len(c.get("/api/crop-cycles").json()["items"]) == 2                                      # cycles survive plot deletion


def test_plot_must_belong_to_the_farm(c):
    a, b = farm(c, "A"), farm(c, "B")
    p = c.post(f"/api/farms/{b['id']}/plots", json={"name": "P"}).json()
    r = c.post("/api/crop-cycles", json={"farm_id": a["id"], "crop": "rice", "plot_id": p["id"]})
    assert r.status_code == 422 and r.json()["error"]["details"][0]["field"] == "plot_id"


def test_guided_crop_gets_labelled_estimates_and_unguided_crop_gets_none(c):
    f = farm(c)
    sow = TODAY - timedelta(days=3)
    r = cycle(c, f["id"], "rice", sow=sow)
    assert r["expected_is_estimate"] == 1 and r["expected_harvest_start"] == (sow + timedelta(days=110)).isoformat()
    acts = c.get("/api/activities", params={"cycle_id": r["id"]}).json()["items"]
    assert acts[0]["kind"] == "sowing" and acts[0]["is_estimate"] == 0 and acts[0]["status"] == "done"
    assert all(a["is_estimate"] == 1 and a["date_label"] == "Estimated date" for a in acts[1:]) and len(acts) > 5
    t = cycle(c, f["id"], "tomato")
    assert t["expected_harvest_start"] is None and t["has_calendar_guidance"] is False and t["model_supported_crop"] is False
    assert [a["kind"] for a in c.get("/api/activities", params={"cycle_id": t["id"]}).json()["items"]] == ["sowing"]       # nothing invented


def test_past_estimates_are_not_generated_as_overdue_tasks(c):
    f = farm(c); r = cycle(c, f["id"], "rice", sow=TODAY - timedelta(days=60))
    acts = c.get("/api/activities", params={"cycle_id": r["id"]}).json()
    assert acts["overdue"] == 0 and all(a["due_date"] >= TODAY.isoformat() or a["kind"] == "sowing" for a in acts["items"])


def test_future_sowing_is_planned_and_not_marked_done(c):
    f = farm(c)
    r = cycle(c, f["id"], "maize", sow=TODAY + timedelta(days=10))
    assert r["status"] == "planned" and c.get("/api/activities", params={"cycle_id": r["id"]}).json()["items"][0]["status"] == "pending"


@pytest.mark.parametrize("body,field", [
    ({"crop": ""}, "crop"), ({"crop": "rice", "area_ha": 0}, "area_ha"), ({"crop": "rice", "sowing_date": "1990-01-01"}, "sowing_date"),
    ({"crop": "rice", "sowing_date": "2099-01-01"}, "sowing_date"), ({"crop": "rice", "season": "Monsoon-ish"}, "season"),
])
def test_cycle_validation(c, body, field):
    f = farm(c)
    r = c.post("/api/crop-cycles", json={"farm_id": f["id"], **body})
    assert r.status_code == 422 and field in str(r.json()["error"]["details"])


def test_edit_and_delete_cycle(c):
    f = farm(c); cy = cycle(c, f["id"], "rice")
    r = c.patch(f"/api/crop-cycles/{cy['id']}", json={"variety": "BPT 5204", "expected_harvest_start": "2027-01-01", "expected_harvest_end": "2027-01-20"}).json()
    assert r["variety"] == "BPT 5204" and r["expected_is_estimate"] == 0
    assert c.patch(f"/api/crop-cycles/{cy['id']}", json={"expected_harvest_start": "2027-02-01", "expected_harvest_end": "2027-01-01"}).status_code == 422
    assert c.delete(f"/api/crop-cycles/{cy['id']}").status_code == 200
    assert c.get(f"/api/crop-cycles/{cy['id']}").status_code == 404
    assert pool.fetch_one("SELECT COUNT(*) n FROM crop_activities")["n"] == 0                      # activities cascade


def test_activity_complete_reschedule_overdue(c):
    f = farm(c); cy = cycle(c, f["id"], "tomato")
    a = c.post("/api/activities", json={"cycle_id": cy["id"], "kind": "irrigation", "title": "Drip check", "due_date": (TODAY - timedelta(days=3)).isoformat()}).json()
    assert a["is_overdue"] is True and c.get("/api/activities").json()["overdue"] == 1
    moved = c.patch(f"/api/activities/{a['id']}", json={"due_date": (TODAY + timedelta(days=2)).isoformat()}).json()
    assert moved["is_overdue"] is False
    done = c.patch(f"/api/activities/{a['id']}", json={"status": "done"}).json()
    assert done["status"] == "done" and done["completed_on"] == TODAY.isoformat()
    assert c.patch(f"/api/activities/{a['id']}", json={"status": "pending"}).json()["completed_on"] is None
    assert c.post("/api/activities", json={"title": "x"}).status_code == 422


def test_rescheduling_clears_estimate_flag(c):
    f = farm(c); cy = cycle(c, f["id"], "rice")
    est = next(a for a in c.get("/api/activities", params={"cycle_id": cy["id"]}).json()["items"] if a["is_estimate"])
    assert c.patch(f"/api/activities/{est['id']}", json={"due_date": (TODAY + timedelta(days=9)).isoformat()}).json()["is_estimate"] == 0


def test_harvest_record_keeps_actual_separate_from_expected(c):
    f = farm(c); cy = cycle(c, f["id"], "rice", sow=TODAY - timedelta(days=130))
    r = c.post(f"/api/crop-cycles/{cy['id']}/harvest", json={"actual_harvest_date": TODAY.isoformat(), "harvest_quantity": 9000, "harvest_unit": "kg", "expenses_inr": 40000, "loss_percent": 4}).json()
    assert r["status"] == "harvested" and r["actual_yield_t_ha"] == 4.5 and r["expected_is_estimate"] == 1        # 9 t / 2 ha; estimate stays labelled
    bad = c.post(f"/api/crop-cycles/{cy['id']}/harvest", json={"actual_harvest_date": (TODAY - timedelta(days=200)).isoformat(), "harvest_quantity": 1, "harvest_unit": "kg"})
    assert bad.status_code == 422
    assert c.post(f"/api/crop-cycles/{cy['id']}/harvest", json={"actual_harvest_date": (TODAY + timedelta(days=30)).isoformat(), "harvest_quantity": 1, "harvest_unit": "kg"}).status_code == 422


def test_cross_user_access_is_blocked_everywhere(c, make_client):
    f = farm(c); cy = cycle(c, f["id"]); act = c.get("/api/activities").json()["items"][0]
    o = make_client(); register(o, "o@example.com")
    for method, url, body in [("get", f"/api/farms/{f['id']}", None), ("patch", f"/api/farms/{f['id']}", {"name": "x"}), ("delete", f"/api/farms/{f['id']}", None),
                              ("get", f"/api/crop-cycles/{cy['id']}", None), ("patch", f"/api/crop-cycles/{cy['id']}", {"variety": "x"}), ("delete", f"/api/crop-cycles/{cy['id']}", None),
                              ("patch", f"/api/activities/{act['id']}", {"status": "done"}), ("delete", f"/api/activities/{act['id']}", None),
                              ("get", f"/api/farms/{f['id']}/plots", None), ("post", f"/api/crop-cycles/{cy['id']}/harvest", {"actual_harvest_date": TODAY.isoformat(), "harvest_quantity": 1, "harvest_unit": "kg"})]:
        r = getattr(o, method)(url, **({"json": body} if body is not None else {}))
        assert r.status_code == 404, (method, url, r.status_code)
    assert o.post("/api/crop-cycles", json={"farm_id": f["id"], "crop": "rice"}).status_code == 422
    assert o.get("/api/crop-cycles").json()["items"] == [] and o.get("/api/activities").json()["items"] == []
    assert c.get(f"/api/crop-cycles/{cy['id']}").status_code == 200


def test_requires_login(client):
    for url in ("/api/farms", "/api/crop-cycles", "/api/activities", "/api/dashboard", "/api/tips/today", "/api/reports", "/api/reports/crop_cycles.csv"):
        assert client.get(url).status_code == 401, url


def test_delete_farm_cascades(c):
    f = farm(c); cycle(c, f["id"]); assert c.delete(f"/api/farms/{f['id']}").status_code == 200
    assert pool.fetch_one("SELECT COUNT(*) n FROM crop_cycles")["n"] == 0 and c.get("/api/farms").json()["items"] == []


# ───────── tips ─────────
def test_tip_is_stable_within_a_day_and_labelled_general_without_data(c):
    t1 = c.get("/api/tips/today").json(); t2 = c.get("/api/tips/today").json()
    assert t1 == t2 and t1["scope"] == "general" and "not specific" in t1["label"] and "not an official advisory" in t1["source"]
    assert pool.fetch_one("SELECT COUNT(*) n FROM daily_tips")["n"] == 1


def test_tip_changes_next_day_and_avoids_recent_repeats(c):
    seen = set()
    users = pool.fetch_one("SELECT id FROM users")["id"]
    for i in range(10):
        day = TODAY - timedelta(days=9 - i)
        pool.execute("DELETE FROM daily_tips WHERE tip_date = %s", (day,))
    from app.lifecycle import tips
    user = {"id": users, "name": "x"}
    for i in range(10):
        seen.add(tips.today_tip(user, TODAY - timedelta(days=9 - i))["tip_key"])
    assert len(seen) == 10                                          # ten consecutive days, ten different tips


def test_personal_tip_from_overdue_activity(c):
    f = farm(c); cy = cycle(c, f["id"], "tomato")
    c.post("/api/activities", json={"cycle_id": cy["id"], "kind": "fertilizer", "title": "Top-dress", "due_date": (TODAY - timedelta(days=2)).isoformat()})
    t = c.get("/api/tips/today").json()
    assert t["scope"] == "personal" and "Overdue" in t["title"] and t["link"] == "/app/calendar" and t["source"] == "Your farm calendar"


def test_stage_tip_personalised_from_sowing_date(c):
    f = farm(c); cycle(c, f["id"], "rice", sow=TODAY - timedelta(days=15))
    t = c.get("/api/tips/today").json()
    assert t["scope"] == "personal" and t["topic"] == "growth_stage" and "establishment" in t["why"].lower()


# ───────── dashboard ─────────
def test_dashboard_empty_state_is_honest(c):
    d = c.get("/api/dashboard").json()
    assert d["totals"]["farms"] == 0 and d["has_any_records"] is False and d["upcoming"] == [] and d["weather"]["available"] is False and d["soil"] is None and d["yield"] is None


def test_dashboard_reflects_real_records(c):
    f = farm(c, latitude=12.97, longitude=77.59); farm(c, "Second")
    cycle(c, f["id"], "rice", sow=TODAY - timedelta(days=20)); cycle(c, f["id"], "tomato")
    c.post("/api/activities", json={"cycle_id": None, "farm_id": f["id"], "kind": "other", "title": "Late task", "due_date": (TODAY - timedelta(days=1)).isoformat()})
    d = c.get("/api/dashboard").json()
    assert d["totals"]["farms"] == 2 and d["totals"]["crops"] == 2 and d["totals"]["active_cycles"] == 2 and d["totals"]["area_ha"] == 11.0
    assert d["overdue_total"] == 1 and d["weather"]["reason"] == "no_snapshot" and len(d["cycles"]) == 2 and any(r["kind"] == "cycle" for r in d["recent"])


# ───────── reports ─────────
def rows(resp):
    return list(csv.reader(io.StringIO(resp.content.decode("utf-8-sig"))))


def test_csv_report_filters_and_units(c):
    f = farm(c); g = farm(c, "Other farm")
    cycle(c, f["id"], "rice"); cycle(c, f["id"], "maize"); cycle(c, g["id"], "rice")
    all_ = rows(c.get("/api/reports/crop_cycles.csv")); assert len(all_) == 4 and "Area (ha)" in all_[0]
    assert len(rows(c.get("/api/reports/crop_cycles.csv", params={"farm_id": f["id"]}))) == 3
    assert len(rows(c.get("/api/reports/crop_cycles.csv", params={"crop": "maize"}))) == 2
    one = c.get("/api/reports/crop_cycles.csv", params={"cycle_id": c.get("/api/crop-cycles").json()["items"][0]["id"]})
    assert len(rows(one)) == 2 and one.headers["content-disposition"].startswith("attachment") and one.headers["content-type"].startswith("text/csv")
    assert len(rows(c.get("/api/reports/crop_cycles.csv", params={"date_from": (TODAY + timedelta(days=5)).isoformat()}))) == 1       # header only


def test_csv_escapes_commas_quotes_and_formulas(c):
    f = farm(c); cycle(c, f["id"], "rice", variety='=HYPERLINK("x"), "quoted", comma')
    out = rows(c.get("/api/reports/crop_cycles.csv"))
    assert out[1][3] == "'=HYPERLINK(\"x\"), \"quoted\", comma"


def test_pdf_reports_and_empty_report(c):
    assert c.get("/api/reports/harvests.pdf").content[:5] == b"%PDF-"                    # empty dataset still yields a useful document
    f = farm(c); cycle(c, f["id"], "rice")
    r = c.get("/api/reports/farm_summary.pdf"); assert r.status_code == 200 and r.content[:5] == b"%PDF-" and r.headers["x-report-rows"] == "1"
    for cat in ("farm_summary", "crop_cycles", "calendar", "soil_health", "yield_forecasts", "harvests", "tips_alerts"):
        assert c.get(f"/api/reports/{cat}.csv").status_code == 200 and c.get(f"/api/reports/{cat}.pdf").status_code == 200, cat


def test_report_authorization_and_validation(c, make_client):
    f = farm(c); cy = cycle(c, f["id"])
    o = make_client(); register(o, "o@example.com")
    assert o.get("/api/reports/crop_cycles.csv", params={"farm_id": f["id"]}).status_code == 404
    assert o.get("/api/reports/crop_cycles.csv", params={"cycle_id": cy["id"]}).status_code == 404
    assert len(rows(o.get("/api/reports/crop_cycles.csv"))) == 1                     # other user's export has none of my data
    assert c.get("/api/reports/nope.csv").status_code == 404 and c.get("/api/reports/crop_cycles.xml").status_code == 404
    assert c.get("/api/reports/crop_cycles.csv", params={"date_from": "2026-05-01", "date_to": "2026-01-01"}).status_code == 422


def test_harvest_report_contains_actual_yield(c):
    f = farm(c); cy = cycle(c, f["id"], "rice", sow=TODAY - timedelta(days=130))
    c.post(f"/api/crop-cycles/{cy['id']}/harvest", json={"actual_harvest_date": TODAY.isoformat(), "harvest_quantity": 18, "harvest_unit": "quintal"})
    out = rows(c.get("/api/reports/harvests.csv")); assert out[1][5:8] == ["18", "quintal", "0.9"]            # 1.8 t / 2 ha


# ───────── analysis linked to a crop cycle ─────────
def test_soil_analysis_can_be_linked_to_own_cycle_only(c, make_client):
    f = farm(c); cy = cycle(c, f["id"], "rice")
    r = c.post("/api/fertilizer/analyze", json={"crop_cycle_id": cy["id"], "N": 80, "P": 40, "K": 40}); assert r.status_code == 200, r.text
    assert r.json()["crop"] == "rice" and r.json()["crop_cycle_id"] == cy["id"]
    assert pool.fetch_one("SELECT crop_cycle_id FROM analysis_runs WHERE id = %s", (r.json()["id"],))["crop_cycle_id"] == cy["id"]
    assert len(rows(c.get("/api/reports/soil_health.csv", params={"cycle_id": cy["id"]}))) == 2
    o = make_client(); register(o, "o@example.com"); farm(o, "Z")
    assert o.post("/api/fertilizer/analyze", json={"crop_cycle_id": cy["id"], "crop": "rice", "N": 1, "P": 1, "K": 1}).status_code == 422
