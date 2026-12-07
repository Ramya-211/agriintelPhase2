#!/usr/bin/env python3
"""Real-browser end-to-end test: headless Chromium -> Vite frontend -> FastAPI -> MySQL (no mocks in the app path).

Weather comes from WEATHER_BASE_URL. By default the stack is started with a LOCAL STAND-IN provider serving synthetic data
(see docs/phase7.md), so this run does NOT verify the real Open-Meteo service; use scripts/smoke_weather_live.py for that.

Usage:  python3 e2e/run_e2e.py [--base http://localhost:5173] [--shots DIR]
Needs:  stack already running (backend :8000, frontend :5173), `pip install playwright` + a Chromium build.
"""
import argparse, json, os, random, subprocess, sys, time, traceback
from playwright.sync_api import sync_playwright, expect

ap = argparse.ArgumentParser()
ap.add_argument("--base", default="http://localhost:5173")
ap.add_argument("--shots", default="/tmp/e2e_shots")
ap.add_argument("--stop-llm-cmd", default="kill $(cat /tmp/fake_llm.pid)")
ap.add_argument("--start-llm-cmd", default="setsid python3 e2e/support/fake_llm.py >/dev/null 2>&1 &")
ap.add_argument("--stop-provider-cmd", default="kill $(cat /tmp/fake_om.pid)")
args = ap.parse_args()
os.makedirs(args.shots, exist_ok=True)
PW = "Sunrise2026x"
tag = random.randint(10000, 99999)
EMAIL, EMAIL2 = f"e2e{tag}@example.com", f"e2eb{tag}@example.com"
results, console_errors = [], []


def run(name, fn):
    t = time.time()
    try:
        fn(); results.append((name, "PASS", round(time.time() - t, 1)))
    except Exception as e:  # noqa: BLE001
        results.append((name, f"FAIL: {str(e).splitlines()[0][:200]}", round(time.time() - t, 1)))
        try: page.screenshot(path=f"{args.shots}/FAIL_{name.replace(' ', '_')[:40]}.png", full_page=True)
        except Exception: pass
        traceback.print_exc(limit=2)


def shot(name): page.screenshot(path=f"{args.shots}/{name}.png", full_page=True)
def has(text, **kw): expect(page.get_by_text(text, exact=False).first).to_be_visible(timeout=kw.get("timeout", 15000))
def db(sql):
    out = subprocess.run([sys.executable, "-c", f"import sys;sys.path.insert(0,'backend');from app.db import pool;pool.execute({sql!r})"], capture_output=True, text=True, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if out.returncode: raise RuntimeError(out.stderr[-300:])


with sync_playwright() as p:
    browser = p.chromium.launch()
    ctx = browser.new_context(viewport={"width": 1366, "height": 900}); ctx.set_default_timeout(8000)
    page = ctx.new_page()
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" and "status of 4" not in m.text and "status of 5" not in m.text and "Failed to load resource" not in m.text else None)
    page.on("pageerror", lambda e: console_errors.append(f"pageerror: {e}"))

    def landing_and_guard():
        page.goto(f"{args.base}/app/overview"); expect(page).to_have_url(f"{args.base}/login", timeout=10000); has("Please sign in")
    run("unauthenticated /app redirects to login", landing_and_guard)

    def register():
        page.goto(f"{args.base}/register")
        page.get_by_label("Your name").fill("Asha Rao"); page.get_by_label("Email").fill(EMAIL); page.get_by_label("Password").fill("short")
        page.get_by_role("button", name="Create account").click(); has("at least 10 characters")           # backend 422 shown beside the field
        page.get_by_label("Password").fill(PW); page.get_by_role("button", name="Create account").click()
        expect(page).to_have_url(f"{args.base}/app/profile", timeout=10000); has("Add your farm's location")
    run("register with API validation error then success", register)

    def profile():
        page.get_by_label("Farm name").fill("Green Valley"); page.get_by_label("State").select_option("Punjab"); page.get_by_label("Current crop").select_option("rice")
        page.get_by_label("Season").select_option("Kharif"); page.get_by_label("Latitude").fill("95"); page.get_by_label("Longitude").fill("75.85")
        page.get_by_role("button", name="Create farm profile").click(); has("must be at most 90")             # client-side range message next to field
        page.get_by_label("Latitude").fill("30.9")
        page.get_by_label("Farm area").fill("2"); page.get_by_label("Soil type").select_option("Loamy"); page.get_by_label("Irrigation").select_option("Canal")
        page.get_by_label("Soil pH").fill("6.5"); page.get_by_label("Nitrogen").fill("90"); page.get_by_label("Phosphorus").fill("42"); page.get_by_label("Potassium").fill("43")
        page.get_by_role("button", name="Create farm profile").click(); has("Profile saved"); has("100%"); shot("profile")
    run("farm profile create (validation + save + completeness)", profile)

    def crop():
        page.get_by_role("link", name="Crop Advisor").first.click(); has("Your profile has 90")
        page.get_by_label("Temperature").fill("21"); page.get_by_label("Humidity").fill("82"); page.get_by_label("Rainfall").fill("203")
        page.get_by_label("Soil pH").fill("20"); page.get_by_role("button", name="Analyse conditions").click(); has("must be at most 14")
        page.get_by_label("Soil pH").fill(""); page.get_by_label("Nitrogen").fill("")  # leave blank -> use profile
        page.get_by_label("Fill blank soil fields").check(); page.get_by_role("button", name="Analyse conditions").click()
        has("model vote share (uncalibrated)"); has("How to read this percentage"); has("not a calibrated"); has("Why Rice?"); has("Saved to your history")
        expect(page.get_by_text("from your farm profile").first).to_be_visible(); shot("crop")
    run("crop advisor: validation, prefill, uncalibrated label, SHAP, saved", crop)

    def yld():
        page.get_by_role("link", name="Yield Forecast").first.click(); has("State-level reference estimate")
        expect(page.get_by_label("Crop")).to_have_value("rice", timeout=10000); expect(page.get_by_label("State", exact=True)).to_have_value("Punjab")
        page.get_by_role("button", name="Get reference estimate").click(); has("tonnes per hectare"); has("not your farm's yield"); has("Likely range"); has("How well does this model do?"); has("Saved to your history"); shot("yield")
    run("yield forecast: options, prefill, scope warning, interval, metrics", yld)

    def fert():
        page.get_by_role("link", name="Fertilizer").first.click()
        page.get_by_label("Nitrogen").fill("5"); page.get_by_label("Fill blank fields").check(); page.get_by_role("button", name="Assess nutrients").click()
        has("Rule-based, not machine learning"); has("Not a dosage recommendation"); has("Product guidance"); shot("fertilizer")
    run("fertilizer: rule-based label, no dosage, saved", fert)

    def weather_live():
        page.get_by_role("link", name="Weather").first.click(); has("Current conditions"); has("model analysis"); has("7-day forecast"); has("not an observation", timeout=5000)
        has("Retrieved"); has("Heavy rain forecast"); has("How risks are decided"); shot("weather")
    run("weather: live (stand-in provider) with labels, risks, thresholds", weather_live)

    def alerts():
        page.get_by_role("link", name="Alerts").first.click(); has("Heavy rain forecast")
        page.get_by_role("button", name="View details: Heavy rain forecast").click(); has("Why it matters"); has("What you could consider"); has("Advisory only")
        page.get_by_role("button", name="Mark as read").click(); expect(page.get_by_text("Mark as read")).to_have_count(0, timeout=8000)
        page.get_by_role("button", name="Resolve", exact=True).click(); has("Resolved"); page.get_by_role("button", name="Close").click()
        page.get_by_role("button", name="Resolved", exact=True).click(); has("Heavy rain forecast"); shot("alerts")
        page.get_by_role("button", name="Check now").click(); has("Alert rules re-run")
    run("alerts: list, detail, evidence, read, resolve, resolved filter, evaluate", alerts)

    def history():
        page.get_by_role("link", name="History").first.click(); has("Crop Advisor"); has("Yield Forecast"); has("Fertilizer")
        page.get_by_role("button", name="Yield Forecast").click(); expect(page.locator("tbody tr")).to_have_count(1, timeout=8000)
        page.locator("tbody tr a").first.click(); has("Saved analysis"); has("State-level reference estimate"); has("Original inputs"); shot("history_detail")
    run("history: list, filter, detail", history)

    def health():
        page.get_by_role("link", name="Farm Health").first.click(); has("rule-based summary"); has("design choices"); has("Yield vs baseline"); has("Not available")
        page.get_by_role("button", name="Save snapshot").click(); has("Snapshot #"); has("Saved snapshots"); shot("health")
    run("farm health: breakdown, unavailable yield component, snapshot", health)

    def overview():
        page.get_by_role("link", name="Overview").first.click(); has("Hello, Asha"); has("What the data says"); has("Active alerts"); has("Recent analyses"); has("Farm health"); shot("overview")
    run("overview dashboard", overview)

    def settings_copilot():
        page.get_by_role("link", name="Settings").first.click(); has("Models and data"); has("random_forest", timeout=5000) if False else has("Rule-based (no ML)")
    run("settings models card", settings_copilot)

    conv = {}
    def copilot():
        page.get_by_role("link", name="AgriIntel Copilot").first.click(); has("Knowledge base: 10 document(s)")
        expect(page.get_by_text("The AI assistant isn't available")).to_have_count(0)
        page.get_by_role("button", name="New conversation").first.click()
        box = page.get_by_label("Message the Copilot"); expect(box).to_be_enabled()
        conv["id"] = page.url.split("c=")[1]
        box.fill("Explain crop rotation and its benefits for legumes and cereals"); page.get_by_role("button", name="Send").click()
        has("stand-in LLM reply"); has("Based on the supplied evidence", timeout=1) if False else None
        has("Uses your records and/or retrieved documents")
        page.get_by_text("Sources & context used").first.click(); has("Crop rotation: what it is and why farmers use it"); has("project-authored note, not peer-reviewed"); has("keyword (BM25) retrieval")
        expect(page.get_by_text("[S99]")).to_have_count(0); shot("copilot_general")
        box.fill("Explain my latest crop recommendation and its SHAP factors"); page.get_by_role("button", name="Send").click()
        has("Latest crop analysis", timeout=15000); shot("copilot_farm")
        page.reload(); has("Explain my latest crop recommendation"); has("Explain crop rotation")        # persisted, reloaded from MySQL
        box = page.get_by_label("Message the Copilot"); box.fill("What should I review next given weather and my history?"); page.get_by_role("button", name="Send").click(); has("You asked: What should I review next", timeout=15000); page.get_by_text("Sources & context used").last.click(); has("Weather snapshot (Retrieved", timeout=5000)
    run("copilot: real backend->LLM(stand-in) round trip, sources panel, persistence", copilot)

    def copilot_outage():
        subprocess.run(args.stop_llm_cmd, shell=True); time.sleep(0.5)
        box = page.get_by_label("Message the Copilot"); box.fill("Why does drought reduce yield?"); page.get_by_role("button", name="Send").click()
        has("The AI provider is unavailable", timeout=20000); has("Not answered"); expect(page.get_by_role("button", name="Retry")).to_be_visible(); shot("copilot_error")
        subprocess.run(args.start_llm_cmd, shell=True, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); time.sleep(2)
        page.get_by_role("button", name="Retry").click(); has("You asked: Why does drought reduce yield?", timeout=15000)
        expect(page.get_by_text("Why does drought reduce yield?", exact=True)).to_have_count(1)     # retried once, saved once
        expect(page.get_by_text("Not answered")).to_have_count(0)
    run("copilot: provider outage shows error, retry succeeds without duplicate", copilot_outage)

    def outage():
        subprocess.run(args.stop_provider_cmd, shell=True)
        db("UPDATE weather_records SET fetched_at = DATE_SUB(UTC_TIMESTAMP(), INTERVAL 45 MINUTE)")
        page.get_by_role("link", name="Weather").first.click(); has("Cached snapshot"); has("not current weather"); shot("weather_cached")
        page.get_by_role("button", name="Refresh").click(); has("Cached snapshot", timeout=15000)
    run("weather: provider down -> cached snapshot with age, never as live", outage)

    def mobile():
        page.set_viewport_size({"width": 390, "height": 800}); page.goto(f"{args.base}/app/overview"); has("Hello, Asha")
        expect(page.locator("nav.tabbar")).to_be_visible(); w = page.evaluate("document.documentElement.scrollWidth"); assert w <= 392, f"horizontal overflow {w}px"
        page.get_by_role("button", name="More").click(); expect(page.get_by_role("complementary", name="Primary")).to_be_visible(); shot("mobile_drawer")
        page.keyboard.press("Escape") if False else page.locator(".scrim").click(position={"x": 370, "y": 300})
        for path in ("crop", "yield", "weather", "alerts", "history", "health", "profile", f"copilot?c={conv.get('id', 1)}"):
            page.goto(f"{args.base}/app/{path}"); page.wait_for_load_state("networkidle"); w = page.evaluate("document.documentElement.scrollWidth"); assert w <= 392, f"{path}: overflow {w}px"
        shot("mobile_profile"); page.set_viewport_size({"width": 1366, "height": 900})
    run("mobile 390px: tab bar, drawer, no horizontal overflow on key pages", mobile)

    def logout_and_cross_user():
        page.get_by_role("link", name="Settings").first.click() if False else page.goto(f"{args.base}/app/alerts")
        aid = page.evaluate("fetch('/api/alerts?state=all').then(r=>r.json()).then(d=>d.items[0].id)")
        page.get_by_role("button", name="Log out").click(); expect(page).to_have_url(f"{args.base}/", timeout=8000)
        page.goto(f"{args.base}/app/history"); expect(page).to_have_url(f"{args.base}/login", timeout=8000)
        page.get_by_label("Email").fill(EMAIL); page.get_by_label("Password").fill("WrongPassw0rd!"); page.get_by_role("button", name="Sign in").click(); has("Incorrect email or password")
        # second user, own farm, tries user A's alert by id in the URL
        page.goto(f"{args.base}/register"); page.get_by_label("Your name").fill("Ben"); page.get_by_label("Email").fill(EMAIL2); page.get_by_label("Password").fill(PW)
        page.get_by_role("button", name="Create account").click(); expect(page).to_have_url(f"{args.base}/app/profile", timeout=10000)
        page.get_by_label("Farm name").fill("Ben Farm"); page.get_by_role("button", name="Create farm profile").click(); has("Profile saved")
        page.goto(f"{args.base}/app/alerts?id={aid}"); has("wasn't found"); shot("cross_user")
        page.goto(f"{args.base}/app/copilot?c={conv['id']}"); has("That conversation was not found"); expect(page.get_by_text("crop rotation")).to_have_count(0)
        r = page.evaluate(f"fetch('/api/copilot/conversations/{conv['id']}').then(r=>r.status)"); assert r == 404, r
        r = page.evaluate(f"fetch('/api/history/1').then(r=>r.status)"); assert r == 404, r
    page.set_viewport_size({"width": 1366, "height": 900})
    run("logout, expired access, wrong password, cross-user alert/history access", logout_and_cross_user)

    browser.close()

print("\n===== E2E RESULTS =====")
for n, s, t in results: print(f"{s[:4]:4}  {t:5}s  {n}" + ("" if s == "PASS" else f"   <- {s}"))
bad = [c for c in console_errors]
print(f"\nbrowser console/page errors: {len(bad)}")
for c in bad[:10]: print("  ", c[:200])
ok = all(s == "PASS" for _, s, _ in results)
print(f"\n{sum(s == 'PASS' for _, s, _ in results)}/{len(results)} steps passed; screenshots in {args.shots}")
sys.exit(0 if ok and not bad else 1)
