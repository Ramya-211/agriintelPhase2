# Phase 6 — Weather, Alerts, Farm Intelligence, Farm Health

All routes need the session cookie and use the signed-in user's own farm (`current_farm`); no farm id is ever read from the client. Errors use the standard `{"error": {code, message, details}}` shape.

## Endpoints
| Method | Path | Notes |
|---|---|---|
| GET | `/api/weather` | Current conditions + 7-day forecast. Refreshes when the stored snapshot is older than `WEATHER_FRESH_MINUTES` (30). |
| POST | `/api/weather/refresh` | Forces a provider call (once per minute at most). |
| GET | `/api/weather/history` | Stored snapshots (summary). |
| GET | `/api/weather/thresholds` | The documented risk thresholds (public). |
| GET | `/api/alerts?state=open\|resolved\|all&category=&severity=&unread=&sort=severity\|newest\|oldest\|updated&limit=&offset=` | Filter / sort / history (`state=resolved`). |
| GET | `/api/alerts/{id}` | Full alert + audit trail. |
| POST | `/api/alerts/{id}/read`, `/resolve` | Idempotent. Another farm's id → 404. |
| POST | `/api/alerts/evaluate` | Run the rules now on stored data (never calls the weather provider). |
| GET | `/api/intelligence` | Dashboard overview: insight cards, data state, alerts, health summary, recent history. Never calls the provider. |
| GET | `/api/farm-health` | Health indicator computed now (not saved). |
| POST | `/api/farm-health/snapshots` | Save a snapshot — only for a valid score; 409 `health_unavailable` otherwise. |
| GET | `/api/farm-health/history?days=` | Saved snapshots only. |

## Database changes
Migration `003_alert_evidence.sql` (additive): `alerts.rule_id`, `evidence_json`, `updated_at`, `resolved_reason`; new table `alert_events` (created / updated / escalated / read / resolved). Existing `weather_records` and `farm_health_snapshots` are reused unchanged. Existing repository functions keep their signatures. Apply with `python -m app.db.migrate`.

## Weather behaviour
* Provider interface `WeatherProvider`; implementation `OpenMeteoProvider` (no API key). Errors → `WeatherProviderError` with code `timeout | network | http_error | rate_limited | malformed | unsupported_provider`.
* Response is validated, never repaired: wrong column lengths, non-numbers, implausible values (e.g. humidity 240) → `malformed`. `null` stays `null`.
* `current` is Open-Meteo's **model-analysed** current conditions (labelled so; not a station reading). `daily` rows are **forecasts** and labelled `kind: forecast`.
* Every successful fetch is stored with provider, retrieval time (UTC) and the validated payload.
* `freshness.state`: `live` (fetched now), `recent` (stored, < 30 min), `cached` (provider failed; previous snapshot shown with `age_seconds`, `is_stale: true` and a note). With no snapshot and a failing provider → 503 `weather_unavailable`. Nothing is invented.
* A snapshot taken for different coordinates is never reused. Missing coordinates → 409 `coordinates_required`.
* Alerts and health use only snapshots ≤ `WEATHER_ALERT_MAX_AGE_MINUTES` (360) old.

## Weather risk thresholds (advisory)
| Risk | medium | high | critical | Basis |
|---|---|---|---|---|
| Heavy rain (mm/day) | ≥ 64.5 | ≥ 115.6 | ≥ 204.5 | IMD 24-h rainfall classes |
| Heat (daily max °C) | ≥ 40 | ≥ 45 | – | IMD heat-wave thresholds (absolute only; IMD also uses departure from normal, which we don't have) |
| Frost (daily min °C) | ≤ 2 | ≤ 0 | – | freezing point; 2 °C rule of thumb |
| Wind gust (km/h) | ≥ 62 | ≥ 75 | ≥ 89 | Beaufort 8 / 9 / 10 |
| Dry spell | < 2 mm in 7 days | | | design rule; **rainfed farms only**; needs 7 days of data |
| Crop temperature | daily mean outside crop's P10–P90 | > 3 °C outside | | crop dataset; only when `current_crop` is set |
Each risk returns the forecast values, the threshold, its basis, severity and an explanation. I chose the dry-spell and crop-temperature rules myself; they are not external standards.

## Alert rules
One open alert per `dedupe_key`. Missing or too-old data → no alert is created **and none is resolved** (reported under `skipped`).
| Key | Rule | Severity |
|---|---|---|
| `wx:<risk>` | risk present in a fresh snapshot | per risk table (crop temperature → category `crop`) |
| `fert:<N/P/K>` | latest fertilizer analysis (≤ 90 days) has the nutrient outside P25–P75 | medium; high if outside P10–P90 |
| `crop:mismatch` | latest crop analysis (≤ 90 days): top vote share ≥ 0.60 for another crop and the farm's crop ≤ 0.10 | info |
| `farm:no_coordinates` | latitude/longitude missing | info |
| `farm:profile_incomplete` | completeness < 50 % | low |
Lifecycle: same content → unchanged; changed → updated; more severe → escalated and marked unread; condition gone on valid data → auto-resolved (`condition_cleared`); user-resolved → not re-created for 24 h unless more severe. Triggered by weather fetches, new crop/fertilizer analyses and `POST /api/alerts/evaluate`. There is no yield alert rule (the yield model gives a state-level reference only). All wording is advisory ("you could consider…").

## Farm Health Indicator (`health-v1`) — rule-based, not ML
`overall = Σ(weight × score) / Σ(weight)` over the components that can be calculated (scores 0–100).
| Component | Weight | Score |
|---|---|---|
| nutrient_fit | 40 | mean of N, P, K: 100 inside the crop's P25–P75 band, 50 at P10 / P90, 0 at twice that distance. Needs current crop + N + P + K |
| weather_conditions | 40 | 100 − penalties (critical 50, high 30, medium 15, low 5), floor 0. Needs coordinates + a snapshot ≤ 6 h old |
| profile_completeness | 20 | completeness % (a data-confidence measure) |
| yield_vs_baseline | 0 | **not used**: the yield output is a state-level reference, not a measurement of this farm |
Missing-data policy: a missing component is never 0 or 100; it is omitted and the remaining weights re-normalised. `complete` = nutrient + weather + completeness; `partial` = only one agronomic component (shown with coverage %); `unavailable` = none (no score, nothing saved). Snapshots are saved only for complete/partial scores and skipped if identical within an hour. History returns saved points only; `latest_change` is given only when the last two points have the same status.
**Note:** the architecture named four components (nutrient fit, weather risk, yield vs baseline, completeness) but I had no numeric weights on record; the weights above are my choice and are easy to change in `app/intelligence/health.py`.

## Limitations
Weather comes from one provider's model; the 7-day forecast is uncertain. Nutrient bands are in dataset units, not lab units. Thresholds are advisories, not predictions of crop outcomes. The real provider was **not** reachable from the build sandbox; see `scripts/smoke_weather_live.py` to verify it on your machine.

## Run locally
```
scripts/start_mysql_sandbox.sh        # or: docker compose up -d db
cd backend && python -m app.db.migrate && python -m app.ml.registry
uvicorn app.main:app --port 8000
python -m pytest -q                   # mock weather; uses the agriintel_test database
python ../scripts/smoke_weather_live.py 30.9 75.85   # REAL Open-Meteo, on a machine with internet
```
