# Phase 9 — Premium UI redesign, farms/crops lifecycle, Soil Health, Reports, Copilot

## What changed
- **UI**: forest-green sidebar app shell, public landing page (`/`), dashboard, My Farms & Crops, Crop Calendar, Soil Health, Yield Forecast, Weather & Alerts, AI Copilot, Reports, Settings. Mobile tab bar + drawer. No Market, Satellite or IoT module.
- **Data model** (migration `005_lifecycle.sql`): several farms per user, `plots`, `crop_cycles`, `crop_activities`, `daily_tips`, `analysis_runs.crop_cycle_id`. Existing data is kept; the one-farm-per-user key is replaced by an index.
- **Multi-farm selection**: `X-Farm-Id` header (verified for ownership server-side); all existing farm-scoped endpoints follow the selected farm.
- **Estimates are labelled**: lifecycle estimates exist only for 10 crops with project-authored durations; actual harvests are stored separately.
- **Soil Health**: crop-cycle link, test date, farmer-entered vs laboratory source, history. Still a rule-based comparison (no ML, no SHAP, dataset units).
- **Yield Forecast**: optional crop-cycle link; recorded harvest is shown beside, never mixed with, the state-level estimate.
- **Daily tip**: one per user per day, stable on refresh, labelled personalised vs general with its source.
- **Reports**: 7 categories, PDF + CSV, filters farm/crop cycle/date, preview, authorised, CSV formula-injection guard.
- **Copilot**: opens straight into the latest (or a new) conversation, grounded in crops/calendar/soil/weather records, "Sources & references", green user bubbles, retry without duplicates.

## New APIs
`GET/POST /api/farms`, `GET/PATCH/DELETE /api/farms/{id}`, `GET/POST /api/farms/{id}/plots`, `PATCH/DELETE /api/plots/{id}`, `GET/POST /api/crop-cycles`, `GET/PATCH/DELETE /api/crop-cycles/{id}`, `POST /api/crop-cycles/{id}/harvest`, `GET/POST /api/activities`, `PATCH/DELETE /api/activities/{id}`, `GET /api/tips/today`, `GET /api/dashboard`, `GET /api/reports`, `GET /api/reports/preview/{category}`, `GET /api/reports/{category}.{csv|pdf}`. `POST /api/fertilizer/analyze` gained `test_date`, `value_source`, `crop_cycle_id`; yield analyze gained `crop_cycle_id`.

## Tests actually run (this sandbox)
| Suite | Result |
|---|---|
| Backend pytest (MySQL 8) | 418 passed, 4 skipped (live-provider tests), 1 outdated test rewritten and re-run: passes |
| Frontend vitest | 74 passed |
| `vite build` | succeeds |
| Browser E2E `e2e/run_e2e_redesign.py` (Chromium → Vite → FastAPI → MySQL) | 12/12 flows pass: landing, register, 2 farms, 3 crops + reload, crop detail, calendar, dashboard, soil, yield, reports CSV+PDF download, copilot, mobile 390px |
Screenshots: `docs/phase9-screenshots/`.

## Not verified / limitations
- **Real LLM provider: not verified** (needs your `LLM_MODEL`/`LLM_API_KEY`; E2E used a local stand-in, so it proves wiring only).
- **Live Open-Meteo: not verified** from the sandbox (egress blocked). Run `scripts/smoke_weather_live.py`.
- The older `e2e/run_e2e.py` targets the previous UI labels and was not updated; use `run_e2e_redesign.py`.
- Landing hero is an SVG illustration (drop a photo at `frontend/public/images/hero.jpg` to use one); no Pricing/Contact sections (no invented content). Weather/yield figures on the landing are labelled sample values.
- Calendar estimates cover 10 crops only; other crops are tracked with manual activities.
- Images in your reference set were matched by layout/colour/structure, not pixel-for-pixel.
