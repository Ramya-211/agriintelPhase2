# AgriIntel AI 2.0

> Latest: see docs/phase9.md (premium UI, multi-farm/crop lifecycle, Soil Health, Reports, Copilot).
Your Farm. Your Data. Your Intelligence.

React (JS/JSX) + FastAPI + MySQL 8. Status: **Phase 4 complete** (scaffold, design system, shell, MySQL, auth + farm APIs, trained models + explanations).

## Run
    cp .env.example .env            # fill in secrets locally; never commit .env
    cd backend && pip install -r requirements.txt && uvicorn app.main:app --reload
    cd frontend && npm install && npm run dev      # http://localhost:5173  (design reference: /design)

## Test
    cd backend && python -m pytest
    cd frontend && npm test

## Layout
backend/ (FastAPI) · frontend/ (React) · ml/ (training, artifacts, reports) · data/ (raw, processed, knowledge, demo) · docs/ · scripts/

## Database
    docker compose up -d mysql      # or use a local MySQL 8; create agriintel + agriintel_test DBs
    cd backend && python -m app.db.migrate
Tests run against the `agriintel_test` database (dropped and recreated each run). See docs/database.md.

## API
    cd backend && uvicorn app.main:app --reload      # interactive docs at http://localhost:8000/docs
Auth and profile endpoints: docs/security.md. The server refuses to start until `.env` has a strong `JWT_SECRET` and migrations are applied.

## Machine learning
    scripts/train_all.sh        # reproduces all artifacts and reports (~6-8 min); trained artifacts are also included
Methodology, real metrics and the fertilizer leakage finding: docs/ml.md.

## Phase 5 APIs
Crop Advisor, Yield Forecast, Fertilizer Analysis, history and model cards: see [docs/api.md](docs/api.md).

## Phase 6
Weather, alerts, farm intelligence and the Farm Health Indicator: see [docs/phase6.md](docs/phase6.md).

## Phase 7 — frontend integration
Every page is wired to the real API; see [docs/phase7.md](docs/phase7.md) for the page-to-endpoint map, run instructions and verification evidence.

## Phase 8 — Copilot (LLM + RAG)
A real generative Copilot: every message is sent to the LLM you configure (server-side env vars), with retrieved documents and your own farm records as cited context. See [docs/phase8.md](docs/phase8.md). The Copilot answers only when `LLM_PROVIDER`/`LLM_MODEL`/`LLM_API_KEY` are set; otherwise it says so and the rest of the app works as before.
