"""Daily farming tip: one per user per calendar day, stored so refreshing the page never changes it.

Priority: (1) the farmer's own activity that is due today or overdue, (2) a weather advisory from the latest usable Open-Meteo snapshot,
(3) a growth-stage reminder for an active crop that has calendar guidance, (4) a clearly labelled GENERAL tip. Within a class, the choice rotates by date
and skips tips shown in the last 14 days when alternatives exist. General tips are project-authored agronomy reminders, not official advisories.
"""
import hashlib
from datetime import date, timedelta

from ..db import pool
from . import guidance, store

GENERAL_SRC = "AgriIntel general guidance (project-authored, not an official advisory)"
STAGE_SRC = "AgriIntel growth-stage guidance (project-authored general agronomy) applied to your own sowing date"

GENERAL = [
    ("g-soil-test", "soil", "Test your soil before you plan fertiliser", "A soil test every season or two shows pH and nutrient levels, so you can apply what the field needs instead of guessing.", "Fertiliser decisions are better when they start from a measurement."),
    ("g-mulch", "soil", "Mulch to hold soil moisture", "A layer of straw or crop residue around plants reduces evaporation and suppresses weeds, especially in dry, warm spells.", "Moisture loss and weed pressure both rise in dry weather."),
    ("g-organic", "soil", "Feed the soil with organic matter", "Compost, farmyard manure or green manure improve structure and water holding over time.", "Soil organic matter supports water retention and nutrient supply."),
    ("g-rotation", "planning", "Plan a crop rotation", "Following a cereal with a legume, or rotating plant families, helps break pest and disease cycles and spreads nutrient demand.", "Growing the same crop repeatedly in one plot lets its pests and diseases build up."),
    ("g-seed", "sowing", "Use clean, tested seed", "Choose certified or well-stored seed and check germination on a small sample before you sow the whole plot.", "Poor germination wastes inputs and leaves gaps that weeds fill."),
    ("g-spacing", "sowing", "Keep recommended spacing", "Follow the row and plant spacing advised for your crop and variety; crowding raises disease and competition.", "Spacing sets airflow, light and the water each plant can use."),
    ("g-irrig-morning", "irrigation", "Irrigate in the cooler part of the day", "Early morning or evening watering loses less to evaporation than midday watering.", "Less water is lost, so more reaches the roots."),
    ("g-irrig-check", "irrigation", "Check soil moisture before irrigating", "Dig a few centimetres down and feel the soil in several spots; water when the root zone, not only the surface, is dry.", "Surface dryness can hide moisture below."),
    ("g-drain", "irrigation", "Keep drainage channels clear", "Clear field drains before the rainy period so water does not stand on crops that dislike waterlogging.", "Standing water starves roots of oxygen."),
    ("g-weed-early", "weeds", "Weed early", "Weeds compete most with young crops; removing them in the first weeks protects yield most.", "Early competition for light, water and nutrients costs the most."),
    ("g-scout", "pests", "Walk your fields to scout", "Look at leaf undersides and a few plants per plot every week; catching a problem early keeps control simple.", "Early detection allows targeted, cheaper control."),
    ("g-ipm", "pests", "Use the least harmful control first", "Remove affected plants, use traps and encourage beneficial insects before turning to pesticides; always follow the label.", "Integrated pest management reduces cost and resistance."),
    ("g-label", "pests", "Read the pesticide label every time", "Check dose, waiting period before harvest and protective equipment; never mix products unless the label allows it.", "Label instructions protect you, your crop and buyers."),
    ("g-storage", "harvest", "Dry produce well before storing", "Grain and pulses stored at high moisture spoil and attract pests; dry to the safe level for the crop and keep stores clean and ventilated.", "Storage losses are often avoidable."),
    ("g-harvest-timing", "harvest", "Harvest at the right maturity", "Check the maturity signs of your crop rather than the calendar alone; early or late harvest lowers quality and yield.", "Maturity varies with season and variety."),
    ("g-records", "planning", "Keep simple farm records", "Note sowing dates, inputs, costs and harvest quantities for each plot; next season's decisions get easier and better.", "Records turn experience into evidence."),
    ("g-weather", "weather", "Check the forecast before spraying", "Spraying before rain or in strong wind wastes product and can drift; pick a calm, dry window.", "Wind and rain reduce effectiveness and raise drift risk."),
    ("g-water-save", "irrigation", "Fix leaks and bunds", "Check channels, pipes and bunds for leaks; small losses add up over a season.", "Water saved early is available when crops need it."),
    ("g-nitrogen-split", "fertilizer", "Split nitrogen applications", "Applying nitrogen in parts, matched to crop growth, loses less to leaching than one large dose. Follow your soil test and local recommendations for amounts.", "Nitrogen moves easily with water."),
    ("g-pH", "soil", "Know your soil pH", "Most crops do best in a moderate pH range; if tests show strongly acid or alkaline soil, ask your extension office about corrections.", "pH controls how available nutrients are."),
    ("g-seedbed", "sowing", "Prepare a level seedbed", "A fine, level seedbed gives even germination and even irrigation.", "Uneven fields water unevenly."),
    ("g-safety", "safety", "Protect yourself when spraying", "Wear gloves, a mask and long sleeves; wash well afterwards and store chemicals locked and away from food.", "Pesticide exposure is a real health risk."),
]
STAGE_TIPS = {
    "Establishment": ("Check establishment and fill gaps", "Walk the plot to check germination and gaps; keep the seedbed moist and remove early weeds."),
    "Vegetative growth": ("Vegetative stage: scout and feed on schedule", "Scout for pests and weeds weekly, and use your soil test to time any top-dress."),
    "Flowering / grain or pod set": ("Protect the flowering and filling stage", "Avoid water stress now and keep a close watch for pests and disease; this stage strongly affects yield."),
    "Maturity": ("Maturity: plan harvest and storage", "Check maturity signs, line up labour and equipment, and clean and dry storage space."),
    "Past typical maturity": ("Past the typical maturity window", "Check whether the crop is ready and harvest promptly if so; late harvest raises losses."),
}


def _pick(options, user_id, day: date, recent: set[str]):
    pool_ = [o for o in options if o["key"] not in recent] or options
    h = int(hashlib.sha256(f"{user_id}:{day.isoformat()}".encode()).hexdigest(), 16)
    return pool_[h % len(pool_)]


def _candidates(user, farm_ids: list[int], day: date):
    today = day
    acts = [a for a in store.activities_for(user["id"], status="pending", date_to=today) if a["farm_id"] in farm_ids]
    if acts:
        a = sorted(acts, key=lambda x: x["due_date"])[0]
        late = a["is_overdue"]
        crop = a.get("crop")
        return "personal", [{"key": f"due:{a['id']}", "topic": a["kind"], "title": f"{'Overdue' if late else 'Due today'}: {a['title']}" + (f" ({crop})" if crop else ""),
                             "body": f"{a['title']} was {'planned for ' + a['due_date'] + ' and is still open' if late else 'scheduled for today'}" + (f" for your {crop} crop" if crop else "") + ". Mark it done in your calendar once finished, or move it to a new date.",
                             "why": "It comes from your own farm calendar.", "source": "Your farm calendar", "link": "/app/calendar", "cycle_id": a.get("cycle_id")}]
    try:
        from ..alerts.engine import RISK_TEXT
        from ..weather import service as wx
        f = next((x for x in [__import__("app.db.repositories.farms", fromlist=["x"]).get_owned(user["id"], i) for i in farm_ids] if x), None)
        row = wx.usable_for_alerts(f) if f else None
        if row:
            risks = [r for r in wx.risks_for(row["payload_json"], f) if r["severity"] in ("medium", "high", "critical") and r["type"] in RISK_TEXT]
            if risks:
                r = risks[0]
                why, action = RISK_TEXT[r["type"]]
                return "personal", [{"key": f"wx:{r['type']}:{day.isoformat()}", "topic": "weather", "title": r["title"], "body": f"{r['explanation']} {action}", "why": why,
                                     "source": "Latest Open-Meteo forecast snapshot for your farm", "link": "/app/weather", "cycle_id": None}]
    except Exception:  # noqa: BLE001  (a weather problem must never break the dashboard)
        pass
    cycles = [c for c in store.cycles_for(user["id"], status="active") if c["farm_id"] in farm_ids and c.get("estimated_stage") in STAGE_TIPS]
    if cycles:
        return "personal", [{"key": f"stage:{c['id']}:{c['estimated_stage']}", "topic": "growth_stage", "title": f"{c['crop'].title()}: {STAGE_TIPS[c['estimated_stage']][0]}",
                             "body": STAGE_TIPS[c["estimated_stage"]][1], "why": f"Your {c['crop']} was sown on {c['sowing_date']}, which puts it at an estimated {c['estimated_stage'].lower()} stage.",
                             "source": STAGE_SRC, "link": f"/app/farms?cycle={c['id']}", "cycle_id": c["id"]} for c in cycles]
    return "general", [{"key": k, "topic": t, "title": ti, "body": b, "why": w, "source": GENERAL_SRC, "link": None, "cycle_id": None} for k, t, ti, b, w in GENERAL]


def today_tip(user: dict, day: date | None = None) -> dict:
    day = day or store.today_utc()
    row = pool.fetch_one("SELECT * FROM daily_tips WHERE user_id = %s AND tip_date = %s", (user["id"], day))
    if not row:
        farm_ids = [r["id"] for r in pool.fetch_all("SELECT id FROM farm_profiles WHERE user_id = %s", (user["id"],))]
        recent = {r["tip_key"] for r in pool.fetch_all("SELECT tip_key FROM daily_tips WHERE user_id = %s AND tip_date >= %s", (user["id"], day - timedelta(days=14)))}
        scope, options = _candidates(user, farm_ids, day)
        t = _pick(options, user["id"], day, recent)
        pool.execute("INSERT IGNORE INTO daily_tips (user_id, tip_date, tip_key, topic, scope, title, body, why, source, link, cycle_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                     (user["id"], day, t["key"], t["topic"], scope, t["title"], t["body"][:800], t["why"][:500], t["source"], t["link"], t["cycle_id"]))
        row = pool.fetch_one("SELECT * FROM daily_tips WHERE user_id = %s AND tip_date = %s", (user["id"], day))
    out = store.ser(row)
    out["label"] = "Personalised from your farm records" if out["scope"] == "personal" else "General farming tip (not specific to your crops)"
    return out
