"""PDF and CSV reports built from the signed-in farmer's own records. Filters: farm, crop, crop cycle, date range."""
import csv
import io
from datetime import date, datetime

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response, StreamingResponse

from ..db import pool
from ..db.repositories import farms
from ..deps import current_user
from ..errors import AppError
from . import store

router = APIRouter(prefix="/api/reports", tags=["reports"])
MAX_ROWS = 50_000
PDF_MAX_ROWS = 3_000

CATALOG = [
    {"key": "farm_summary", "title": "Farm Summary", "description": "Overview of all farms and crops"},
    {"key": "crop_cycles", "title": "Crop Cycles", "description": "Growth stages, dates and crop-cycle history"},
    {"key": "calendar", "title": "Crop Calendar & Activities", "description": "Planned, estimated and completed activities"},
    {"key": "soil_health", "title": "Soil Health Report", "description": "Soil analyses and recommendations"},
    {"key": "yield_forecasts", "title": "Yield Forecast Report", "description": "Predictions, input context and model details"},
    {"key": "harvests", "title": "Harvest Records", "description": "Actual harvests, expenses and losses"},
    {"key": "tips_alerts", "title": "Recommendations & Alerts", "description": "Daily tips and alert history"},
]
KEYS = {c["key"] for c in CATALOG}


class Filters:
    def __init__(self, user, farm_id, crop, cycle_id, date_from, date_to):
        self.user_id = user["id"]
        if farm_id is not None and not farms.get_owned(user["id"], farm_id):
            raise AppError(404, "not_found", "Farm not found.")
        if cycle_id is not None and not store.cycle_owned(user["id"], cycle_id):
            raise AppError(404, "not_found", "Crop cycle not found.")
        if date_from and date_to and date_to < date_from:
            raise AppError(422, "validation_error", "The end date is before the start date.", [{"field": "date_to", "message": "Must not be before the start date."}])
        self.farm_id, self.crop, self.cycle_id, self.date_from, self.date_to = farm_id, (crop or "").strip().lower() or None, cycle_id, date_from, date_to

    def where(self, farm_col, date_col=None, crop_col=None, cycle_col=None):
        w, p = ["f.user_id = %s"], [self.user_id]
        if self.farm_id is not None: w.append(f"{farm_col} = %s"); p.append(self.farm_id)
        if self.crop and crop_col: w.append(f"LOWER({crop_col}) = %s"); p.append(self.crop)
        if self.cycle_id is not None and cycle_col: w.append(f"{cycle_col} = %s"); p.append(self.cycle_id)
        if date_col and self.date_from: w.append(f"DATE({date_col}) >= %s"); p.append(self.date_from)
        if date_col and self.date_to: w.append(f"DATE({date_col}) <= %s"); p.append(self.date_to)
        return " AND ".join(w), p

    def describe(self):
        d = []
        if self.farm_id is not None: d.append(f"Farm #{self.farm_id}")
        if self.crop: d.append(f"Crop: {self.crop}")
        if self.cycle_id is not None: d.append(f"Cycle #{self.cycle_id}")
        if self.date_from or self.date_to: d.append(f"Dates: {self.date_from or '…'} to {self.date_to or '…'}")
        return " · ".join(d) or "All farms, crops and dates"


def _f(v, nd=2):
    return "" if v is None else (f"{float(v):.{nd}f}".rstrip("0").rstrip(".") if not isinstance(v, str) else v)


def _d(v):
    return "" if v is None else (v.date().isoformat() if isinstance(v, datetime) else v.isoformat() if isinstance(v, date) else str(v))


def _farm_summary(fl):
    w, p = fl.where("f.id")
    rows = pool.fetch_all(f"SELECT f.id, f.name, f.state, f.area_ha, f.soil_type, f.irrigation, f.latitude, f.longitude, "
                          "(SELECT COUNT(*) FROM plots WHERE farm_id = f.id) plots, (SELECT COUNT(*) FROM crop_cycles WHERE farm_id = f.id) cycles, "
                          "(SELECT COUNT(*) FROM crop_cycles WHERE farm_id = f.id AND status='active') active, "
                          "(SELECT GROUP_CONCAT(DISTINCT crop ORDER BY crop SEPARATOR ', ') FROM crop_cycles WHERE farm_id = f.id) crops "
                          f"FROM farm_profiles f WHERE {w} ORDER BY f.id LIMIT {MAX_ROWS}", p)
    cols = ["Farm", "State", "Area (ha)", "Soil type", "Irrigation", "Latitude", "Longitude", "Plots", "Crop cycles", "Active cycles", "Crops"]
    return cols, [[r["name"], r["state"] or "", _f(r["area_ha"]), r["soil_type"] or "", r["irrigation"] or "", _f(r["latitude"], 5), _f(r["longitude"], 5), r["plots"], r["cycles"], r["active"] or 0, r["crops"] or ""] for r in rows]


def _crop_cycles(fl):
    w, p = fl.where("c.farm_id", "c.sowing_date", "c.crop", "c.id")
    rows = pool.fetch_all("SELECT c.*, f.name farm_name, pl.name plot_name FROM crop_cycles c JOIN farm_profiles f ON f.id = c.farm_id LEFT JOIN plots pl ON pl.id = c.plot_id "
                          f"WHERE {w} ORDER BY c.sowing_date, c.id LIMIT {MAX_ROWS}", p)
    cols = ["Farm", "Plot", "Crop", "Variety", "Season", "Area (ha)", "Sowing date", "Status", "Expected harvest window", "Window type", "Actual harvest date"]
    return cols, [[r["farm_name"], r["plot_name"] or "", r["crop"], r["variety"] or "", r["season"] or "", _f(r["area_ha"]), _d(r["sowing_date"]), r["status"],
                   (f"{_d(r['expected_harvest_start'])} to {_d(r['expected_harvest_end'])}" if r["expected_harvest_start"] else ""),
                   ("Estimate" if r["expected_is_estimate"] else "Set by farmer") if r["expected_harvest_start"] else "", _d(r["actual_harvest_date"])] for r in rows]


def _calendar(fl):
    w, p = fl.where("a.farm_id", "a.due_date", "c.crop", "a.cycle_id")
    rows = pool.fetch_all("SELECT a.*, f.name farm_name, c.crop FROM crop_activities a JOIN farm_profiles f ON f.id = a.farm_id LEFT JOIN crop_cycles c ON c.id = a.cycle_id "
                          f"WHERE {w} ORDER BY a.due_date, a.id LIMIT {MAX_ROWS}", p)
    cols = ["Date", "Date type", "Farm", "Crop", "Activity type", "Activity", "Status", "Completed on", "Notes"]
    return cols, [[_d(r["due_date"]), "Estimate" if r["is_estimate"] else "Planned", r["farm_name"], r["crop"] or "", r["kind"].replace("_", " "), r["title"], r["status"], _d(r["completed_on"]), r["notes"] or ""] for r in rows]


def _soil(fl):
    w, p = fl.where("r.farm_id", "r.created_at", "fa.target_crop", "r.crop_cycle_id")
    rows = pool.fetch_all("SELECT r.created_at, r.input_json, r.output_json, f.name farm_name, fa.* FROM analysis_runs r JOIN fertilizer_analyses fa ON fa.run_id = r.id JOIN farm_profiles f ON f.id = r.farm_id "
                          f"WHERE {w} ORDER BY r.created_at DESC LIMIT {MAX_ROWS}", p)
    cols = ["Analysis date", "Soil test date", "Farm", "Crop", "N (dataset units)", "P (dataset units)", "K (dataset units)", "N status", "P status", "K status", "Suggested product", "Value source", "Method"]
    out = []
    for r in rows:
        i = pool.jload(r["input_json"]) or {}
        out.append([_d(r["created_at"]), i.get("test_date") or "", r["farm_name"], r["target_crop"] or "", _f(i.get("N")), _f(i.get("P")), _f(i.get("K")), r["n_status"], r["p_status"], r["k_status"], r["product"] or "",
                    "Laboratory (reported by farmer)" if i.get("value_source") == "laboratory" else "Farmer-entered", "Status is a rule-based comparison with the crop dataset band, not a lab result"])
    return cols, out


def _yield(fl):
    w, p = fl.where("r.farm_id", "r.created_at", "y.crop", "r.crop_cycle_id")
    rows = pool.fetch_all("SELECT r.created_at, r.crop_cycle_id, f.name farm_name, y.* FROM analysis_runs r JOIN yield_predictions y ON y.run_id = r.id JOIN farm_profiles f ON f.id = r.farm_id "
                          f"WHERE {w} ORDER BY r.created_at DESC LIMIT {MAX_ROWS}", p)
    cols = ["Date", "Farm", "Crop", "State", "Season", "Predicted yield (t/ha)", "Range low (t/ha)", "Range high (t/ha)", "Crop cycle", "Type"]
    return cols, [[_d(r["created_at"]), r["farm_name"], r["crop"], r["state"], r["season"], _f(r["predicted_t_ha"], 3), _f(r["interval_low"], 3), _f(r["interval_high"], 3),
                   f"#{r['crop_cycle_id']}" if r["crop_cycle_id"] else "", "State-level reference estimate (a prediction, not a harvest)"] for r in rows]


def _harvests(fl):
    w, p = fl.where("c.farm_id", "c.actual_harvest_date", "c.crop", "c.id")
    rows = pool.fetch_all("SELECT c.*, f.name farm_name FROM crop_cycles c JOIN farm_profiles f ON f.id = c.farm_id "
                          f"WHERE c.status = 'harvested' AND {w} ORDER BY c.actual_harvest_date, c.id LIMIT {MAX_ROWS}", p)
    cols = ["Harvest date", "Farm", "Crop", "Variety", "Area (ha)", "Quantity", "Unit", "Actual yield (t/ha)", "Expenses (INR)", "Loss (%)", "Loss notes"]
    out = []
    for r in rows:
        c = store.decorate(r)
        out.append([_d(r["actual_harvest_date"]), r["farm_name"], r["crop"], r["variety"] or "", _f(r["area_ha"]), _f(r["harvest_quantity"]), r["harvest_unit"] or "",
                    _f(c["actual_yield_t_ha"], 3), _f(r["expenses_inr"]), _f(r["loss_percent"]), r["loss_notes"] or ""])
    return cols, out


def _tips_alerts(fl):
    cols = ["Date", "Type", "Farm", "Title", "Detail", "Source / priority"]
    out = []
    wd, pd_ = [], [fl.user_id]
    q = "SELECT * FROM daily_tips WHERE user_id = %s"
    if fl.date_from: q += " AND tip_date >= %s"; pd_.append(fl.date_from)
    if fl.date_to: q += " AND tip_date <= %s"; pd_.append(fl.date_to)
    for t in pool.fetch_all(q + f" ORDER BY tip_date DESC LIMIT {MAX_ROWS}", pd_):
        out.append([_d(t["tip_date"]), "Daily tip (" + t["scope"] + ")", "", t["title"], t["body"], t["source"]])
    w, p = fl.where("a.farm_id", "a.created_at")
    for a in pool.fetch_all("SELECT a.*, f.name farm_name FROM alerts a JOIN farm_profiles f ON f.id = a.farm_id "
                            f"WHERE {w} ORDER BY a.created_at DESC LIMIT {MAX_ROWS}", p):
        out.append([_d(a["created_at"]), "Alert (" + ("resolved" if a["resolved_at"] else "open") + ")", a["farm_name"], a["title"], a["what_text"], a["priority"]])
    out.sort(key=lambda r: r[0], reverse=True)
    return cols, out


BUILDERS = {"farm_summary": _farm_summary, "crop_cycles": _crop_cycles, "calendar": _calendar, "soil_health": _soil, "yield_forecasts": _yield, "harvests": _harvests, "tips_alerts": _tips_alerts}


def _safe(v):
    """CSV formula-injection guard: cells starting with = + - @ are prefixed so spreadsheets treat them as text."""
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "@") or (s[:1] == "-" and not s[1:2].replace(".", "").isdigit()) else s


def _csv_stream(cols, rows):
    def gen():
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\r\n")
        buf.write("﻿")                                   # BOM so Excel reads UTF-8
        w.writerow(cols)
        yield buf.getvalue(); buf.seek(0); buf.truncate()
        for i, r in enumerate(rows):
            w.writerow([_safe(c) for c in r])
            if i % 500 == 499:
                yield buf.getvalue(); buf.seek(0); buf.truncate()
        yield buf.getvalue()
    return gen()


def _pdf(title, user, flt, cols, rows) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=14 * mm, rightMargin=14 * mm, topMargin=16 * mm, bottomMargin=16 * mm, title=title, author="AgriIntel AI")
    ss = getSampleStyleSheet()
    green = colors.HexColor("#0f5a36")
    h = ParagraphStyle("h", parent=ss["Title"], textColor=green, alignment=0, fontSize=20, spaceAfter=4)
    small = ParagraphStyle("s", parent=ss["Normal"], fontSize=8.5, textColor=colors.HexColor("#4b5563"))
    cell = ParagraphStyle("c", parent=ss["Normal"], fontSize=7.5, leading=9.5)
    head = ParagraphStyle("hd", parent=cell, textColor=colors.white, fontName="Helvetica-Bold")
    story = [Paragraph("AgriIntel AI", ParagraphStyle("b", parent=small, textColor=green, fontName="Helvetica-Bold")), Paragraph(title, h),
             Paragraph(f"Prepared for {user['name']} · generated {datetime.utcnow():%d %b %Y %H:%M} UTC · {flt.describe()}", small), Spacer(1, 6 * mm)]
    esc = lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    if not rows:
        story.append(Paragraph("No records match these filters yet. Add data in the app and generate the report again.", ss["Normal"]))
    else:
        shown = rows[:PDF_MAX_ROWS]
        data = [[Paragraph(esc(c), head) for c in cols]] + [[Paragraph(esc(c), cell) for c in r] for r in shown]
        t = Table(data, repeatRows=1, colWidths=[(doc.width) / len(cols)] * len(cols))
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), green), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f1f7f3")]),
                               ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#d7e3db")), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
        story.append(t)
        story.append(Spacer(1, 4 * mm))
        story.append(Paragraph(f"{len(rows)} record(s)." + (f" Showing the first {PDF_MAX_ROWS}; download the CSV for the full list." if len(rows) > PDF_MAX_ROWS else ""), small))
    story.append(Spacer(1, 3 * mm))
    story.append(Paragraph("Predictions are estimates, not guaranteed outcomes. Dates marked Estimate come from general crop guidance and should be confirmed locally.", small))

    def footer(c, d):
        c.saveState(); c.setFont("Helvetica", 7.5); c.setFillColor(colors.HexColor("#6b7280"))
        c.drawString(14 * mm, 8 * mm, "AgriIntel AI · Your Farm. Your Data. Your Intelligence."); c.drawRightString(landscape(A4)[0] - 14 * mm, 8 * mm, f"Page {d.page}"); c.restoreState()
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


@router.get("")
def catalog(user: dict = Depends(current_user)):
    return {"reports": CATALOG, "formats": ["pdf", "csv"], "limits": {"csv_rows": MAX_ROWS, "pdf_rows": PDF_MAX_ROWS}}


@router.get("/preview/{category}")
def preview(category: str, farm_id: int | None = None, crop: str | None = None, cycle_id: int | None = None, date_from: date | None = None, date_to: date | None = None,
            user: dict = Depends(current_user)):
    if category not in KEYS:
        raise AppError(404, "not_found", "Unknown report.")
    cols, rows = BUILDERS[category](Filters(user, farm_id, crop, cycle_id, date_from, date_to))
    return {"category": category, "columns": cols, "rows": rows[:10], "total": len(rows)}


@router.get("/{category}.{fmt}")
def download(category: str, fmt: str, farm_id: int | None = None, crop: str | None = None, cycle_id: int | None = None,
             date_from: date | None = None, date_to: date | None = None, user: dict = Depends(current_user)):
    if category not in KEYS or fmt not in ("csv", "pdf"):
        raise AppError(404, "not_found", "Unknown report or format.")
    flt = Filters(user, farm_id, crop, cycle_id, date_from, date_to)
    cols, rows = BUILDERS[category](flt)
    title = next(c["title"] for c in CATALOG if c["key"] == category)
    name = f"agriintel-{category}-{date.today().isoformat()}.{fmt}"
    headers = {"Content-Disposition": f'attachment; filename="{name}"', "X-Report-Rows": str(len(rows)), "Cache-Control": "no-store"}
    if fmt == "csv":
        return StreamingResponse(_csv_stream(cols, rows), media_type="text/csv; charset=utf-8", headers=headers)
    return Response(_pdf(title, user, flt, cols, rows), media_type="application/pdf", headers=headers)
