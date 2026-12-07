# Phase 5 API (analysis, history, models)

All routes use the session cookie (`agriintel_session`) except `/api/models*` and `GET /api/yield/options`. Errors: `{"error":{"code","message","details"}}`. Writes need a farm profile (otherwise 409 `farm_profile_required`).

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/crops/analyze` | Crop Advisor (7 inputs) — saved |
| POST | `/api/yield/analyze` | State-level yield reference estimate — saved when `available: true` |
| GET | `/api/yield/options` | Supported crops / unsupported crops with reasons / crop×state×season combinations |
| POST | `/api/fertilizer/analyze` | Rule-based nutrient status + product guidance (no ML) — saved |
| GET | `/api/history?kind=&limit=&offset=&since=` | Your saved analyses, newest first, with `total` |
| GET | `/api/history/{id}` | Full saved record (input, output, explanation, model, timestamps, demo flag). Another user's id → 404 |
| GET | `/api/models`, `/api/models/{task}` | Model cards from registered metadata + evaluation reports, with verification flags |

History is read-only: PUT/DELETE return 405.

## Semantics
* **Crop probability** = random-forest vote share, `probability_semantics.calibrated = false`. SHAP: base rate + factor contributions (percentage points) = displayed probability. Never a suitability percentage.
* **Yield** is a state-level reference estimate (state-average rainfall/temperature/fertilizer/pesticide unless you override them); `scope_warning` is always present. `interval` is null when not justified. Unsupported combinations return HTTP 200 `{"available": false, "code": "crop_unsupported|crop_unknown|state_unsupported|no_history", "message", "saved": false}`.
* **Fertilizer** is `method: "rule_based"`, `is_machine_learning: false`; no quantities or dosages.
* **`use_profile: true`** fills only omitted fields from the profile (N/P/K/ph ← nitrogen/phosphorus/potassium/soil_ph; crop/state/season ← current_crop/state/season). Fields still missing → 422 naming each one. `input_sources` records where every value came from.
* Hard limits → 422 (e.g. pH 0–14, humidity 0–100); values outside the training range → 200 with `warnings`.
* Missing model artifacts → 503 `model_unavailable`.

## Examples (from a live run, values abridged)
```
POST /api/crops/analyze {"use_profile":true,"temperature":21,"humidity":82,"rainfall":203}
→ 200 {"id":1,"headline":"Rice — 95.0% model probability","recommended":{"crop":"rice","probability":0.95},
       "alternatives":[{"crop":"jute","probability":0.05},...],"probability_semantics":{"calibrated":false,...},
       "input_sources":{"N":"farm_profile.nitrogen",...,"rainfall":"request"},"explanation":{...},"model":{"version":"crop-v1",...}}

POST /api/yield/analyze {"use_profile":true}
→ 200 {"id":2,"available":true,"estimate_t_ha":4.01,"interval":{"low":2.318,"high":6.923,"nominal":0.9},"kind_of_estimate":"state_level_reference",...}

POST /api/yield/analyze {"crop":"cotton","state":"Punjab","season":"Kharif"}
→ 200 {"available":false,"code":"crop_unsupported","message":"Yield forecast unavailable for this crop: dataset reports cotton in bales, not tonnes.","saved":false}

POST /api/crops/analyze {"N":-5,"ph":20,"x":1}
→ 422 {"error":{"code":"validation_error","details":[{"field":"N","message":"Nitrogen must be at least 0."},{"field":"ph","message":"Soil pH must be at most 14."},{"field":"x","message":"Unknown field."}]}}

GET /api/history/1 as another user → 404 {"error":{"code":"not_found",...}}
```

## Run locally
```
scripts/start_mysql_sandbox.sh        # or docker compose up -d db
cd backend && python -m app.db.migrate && python -m app.ml.registry
uvicorn app.main:app --port 8000      # docs at /docs
python -m pytest -q                   # uses the agriintel_test database
```

## Copilot (Phase 8) — all routes require login
| Route | Purpose |
|---|---|
| `GET /api/copilot/status` | LLM configured? (provider/model/reason, never secrets), retrieval mode + corpus size, limits, `has_farm_profile` |
| `GET /api/copilot/knowledge` | Read-only list of indexed documents (there is no write endpoint; ingestion is a CLI) |
| `POST /api/copilot/conversations` `{title?}` / `GET` | Create / list the caller's conversations |
| `GET /api/copilot/conversations/{id}` / `DELETE` | Messages with sources / delete (cascade). Another user's id → 404 |
| `POST /api/copilot/conversations/{id}/messages` `{content ≤2000, client_message_id: UUID}` | Generate an answer. Idempotent per `client_message_id`. Errors: 503 `llm_not_configured`/`llm_auth_failed`/`llm_unavailable`, 504 `llm_timeout`, 429 `llm_rate_limited`/`copilot_rate_limited`, 502 `llm_bad_response`, 409 `conversation_busy`; failures never save an assistant message |
