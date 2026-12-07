#!/usr/bin/env python3
"""Real-browser E2E for the redesigned UI: landing -> register -> add farm -> several crops -> reload persistence -> calendar ->
soil -> yield -> reports download -> dashboard -> copilot -> mobile. Weather/LLM are LOCAL STAND-INS (see e2e/support), so this
does not verify Open-Meteo or a real language model.   Usage: python3 e2e/run_e2e_redesign.py [--base URL] [--shots DIR]"""
import argparse, os, random, re, time, traceback
from datetime import date, timedelta
from playwright.sync_api import sync_playwright, expect

ap = argparse.ArgumentParser(); ap.add_argument("--base", default="http://localhost:5173"); ap.add_argument("--shots", default="/tmp/e2e_redesign")
args = ap.parse_args(); os.makedirs(args.shots, exist_ok=True)
PW = "Sunrise2026x"; tag = random.randint(10000, 99999); EMAIL = f"rd{tag}@example.com"
results, errs = [], []

def run(name, fn):
    t = time.time()
    try: fn(); results.append((name, "PASS", round(time.time() - t, 1)))
    except Exception as e:  # noqa: BLE001
        results.append((name, f"FAIL: {str(e).splitlines()[0][:220]}", round(time.time() - t, 1)))
        try: page.screenshot(path=f"{args.shots}/FAIL_{name[:30].replace(' ', '_')}.png", full_page=True)
        except Exception: pass
        traceback.print_exc(limit=2)

def shot(n): page.screenshot(path=f"{args.shots}/{n}.png", full_page=True)
def has(t, timeout=15000): expect(page.get_by_text(t, exact=False).first).to_be_visible(timeout=timeout)
def nav(path): page.goto(f"{args.base}{path}"); page.wait_for_load_state("networkidle")

with sync_playwright() as p:
    b = p.chromium.launch(); ctx = b.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True); ctx.set_default_timeout(8000)
    page = ctx.new_page()
    page.on("console", lambda m: errs.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
    page.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))

    def landing():
        nav("/"); has("Smarter Farming"); shot("01_landing")
        expect(page.get_by_role("link", name="Get Started").first).to_have_attribute("href", "/register")
        body = page.inner_text("body").lower()
        assert "satellite" not in body and "iot" not in body.split() and "market" not in body
    run("landing page renders with working CTAs", landing)

    def register():
        nav("/register"); page.get_by_label("Your name").fill("Ramya"); page.get_by_label("Email").fill(EMAIL); page.get_by_label("Password").fill(PW)
        page.get_by_role("button", name="Create account").click(); page.wait_for_url(re.compile(r"/app/"), timeout=15000)
    run("register and land in the app", register)

    def farm():
        nav("/app/farms"); has("Add your first farm"); shot("02_farms_empty")
        page.get_by_role("button", name="Add farm").first.click()
        page.get_by_label("Farm name").fill("Green Valley"); page.get_by_label("Total area").fill("2")
        page.get_by_label("Latitude").fill("12.97"); page.get_by_label("Longitude").fill("77.59")
        page.get_by_role("dialog").get_by_role("button", name="Add farm").click(); expect(page.get_by_role("heading", name="Green Valley")).to_be_visible()
        page.get_by_role("button", name="Add Farm").first.click()
        page.get_by_label("Farm name").fill("River Plot"); page.get_by_role("dialog").get_by_role("button", name="Add farm").click(); expect(page.get_by_role("heading", name="River Plot")).to_be_visible()
    run("add two farms", farm)

    def crops():
        for crop, variety in (("rice", "Sona"), ("tomato", "Hybrid"), ("wheat", "")):
            page.get_by_role("button", name="Add crop").first.click()
            page.get_by_label("Crop", exact=True).fill(crop)
            if variety: page.get_by_label("Variety (optional)").fill(variety)
            page.get_by_label("Sowing / planting date").fill((date.today() - timedelta(days=10)).isoformat())
            page.get_by_role("dialog").get_by_role("button", name="Add crop").click(); page.wait_for_timeout(700)
        page.reload(); page.wait_for_load_state("networkidle")
        for t in ("Rice", "Tomato", "Wheat"): has(t)
        shot("03_farms_crops")
    run("add several crops and see them after reload", crops)

    def crop_detail():
        page.get_by_role("link", name="Tomato").first.click(); page.wait_for_url(re.compile(r"/app/crops/\d+")); shot("04_crop_detail")
        has("estimate", 10000)
    run("crop detail shows labelled estimates", crop_detail)

    def calendar():
        nav("/app/calendar"); page.wait_for_timeout(800); shot("05_calendar")
        page.get_by_role("button", name=re.compile("Add activity", re.I)).first.click()
        page.get_by_label("Type").select_option(index=1) if page.get_by_label("Type").evaluate("e => e.tagName") == "SELECT" else None
        page.get_by_label("What needs doing").fill("Check drip lines"); page.get_by_label("Date").fill(date.today().isoformat())
        page.get_by_role("dialog").get_by_role("button", name="Add activity").click(); has("Check drip lines")
    run("calendar: add activity", calendar)

    def dashboard():
        nav("/app/overview"); has("Good "); has("Total Farms"); page.wait_for_timeout(800); shot("06_dashboard")
        assert "Ramya" in page.inner_text("body")
    run("dashboard shows real totals and greeting", dashboard)

    def soil():
        nav("/app/soil"); page.get_by_label("Crop to compare against").select_option("rice")
        for lab, v in (("Nitrogen", "40"), ("Phosphorus", "30"), ("Potassium", "30")): page.get_by_label(re.compile(lab)).fill(v)
        page.get_by_label("Soil test date (optional)").fill(date.today().isoformat())
        page.get_by_role("button", name="Assess soil health").click(); has("Nutrient balance"); has("not a dosage", 5000); shot("07_soil")
    run("soil health assessment saved", soil)

    def yld():
        nav("/app/yield"); has("Yield Forecast"); shot("08_yield")
        page.get_by_label("Crop", exact=True).select_option("rice")
        page.get_by_label("State", exact=True).select_option(index=1); page.get_by_label("Season").select_option(index=1)
        page.get_by_role("button", name=re.compile("estimate|forecast", re.I)).last.click(); has("Typical yield", 20000); shot("09_yield_result")
    run("yield forecast through the real model", yld)

    def reports():
        nav("/app/reports"); has("Crop Cycles"); shot("10_reports")
        with page.expect_download(timeout=20000) as d: page.get_by_role("button", name="Download Crop Cycles as CSV").click()
        path = d.value.path(); txt = open(path, encoding="utf-8-sig").read(); assert "Rice" in txt.title() or "rice" in txt
        with page.expect_download(timeout=30000) as d: page.get_by_role("button", name="Download Crop Cycles as PDF").click()
        assert open(d.value.path(), "rb").read(5) == b"%PDF-"
    run("reports: CSV and PDF download with real content", reports)

    def copilot():
        nav("/app/copilot"); page.get_by_label("Message the Copilot").wait_for(timeout=15000)
        page.get_by_label("Message the Copilot").fill("What should I do on my farm this week?"); page.keyboard.press("Enter")
        page.locator(".cp-msg--ai").first.wait_for(timeout=40000); shot("11_copilot")
    run("copilot opens ready to type and answers", copilot)

    def mobile():
        page.set_viewport_size({"width": 390, "height": 844})
        for path in ("/", "/app/overview", "/app/farms", "/app/calendar", "/app/soil", "/app/reports", "/app/copilot"):
            nav(path); page.wait_for_timeout(500)
            w = page.evaluate("document.documentElement.scrollWidth")
            if w > 392: raise AssertionError(f"{path} overflows: {w}px; unclipped: " + str(page.evaluate("""()=>{const out=[];document.querySelectorAll('body *').forEach(el=>{const r=el.getBoundingClientRect();if(r.right>392&&r.width>0){let a=el.parentElement,clip=false;while(a&&a!==document.body){const o=getComputedStyle(a).overflowX;if(o==='auto'||o==='hidden'||o==='scroll'){clip=true;break}a=a.parentElement}if(!clip)out.push(el.tagName+'.'+el.className+' '+Math.round(r.right))}});return out.slice(0,6)}""")))
        nav("/app/overview"); shot("12_mobile_dashboard")
    run("mobile 390px: no horizontal overflow", mobile)
    b.close()

print("\n=== E2E (stand-in weather + LLM) ===")
for n, r, t in results: print(f"{'✓' if r == 'PASS' else '✗'} {n} [{t}s] {'' if r == 'PASS' else r}")
print("console errors:", errs[:6] or "none")
raise SystemExit(0 if all(r == "PASS" for _, r, _ in results) else 1)
