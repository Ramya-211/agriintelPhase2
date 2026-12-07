# Phase 7 — Frontend integration and end-to-end verification

Scope: connect the existing React frontend to the existing FastAPI backend and verify it end to end. The backend was **not** replaced; Phase 8 (Copilot) was **not** started.

## 1. Audit (start state → end state)
| Area | Before | Now |
|---|---|---|
| Pages | Phase placeholders (`PhasePlaceholder.jsx`), design-system demo only | All pages call the real API; placeholder component deleted |
| API client | Basic fetch wrapper | Rewritten, same API (`api.get/post/put/patch/del`): timeout, error normalisation, 401 hook |
| Auth | None in UI | `AuthProvider`, `RequireAuth`, `RedirectIfAuthed`, real logout |
| Navigation | 11 items incl. "Analytics" (no backend) | "Analytics" replaced by **Farm Health**; `/app/analytics` redirects there; still 11 items, no dead links |
| Landing page | — | Minimal stub (links to sign in / register). A full marketing page is deferred |

## 2. Page → endpoint checklist
| Page (route) | Endpoints | Verified by |
|---|---|---|
| Landing `/` | `GET /auth/me` | E2E, vitest |
| Login / Register | `POST /auth/login`, `POST /auth/register`, `GET /auth/me` | E2E (422 then success, wrong password), vitest |
| Overview `/app/overview` | `GET /intelligence`, `/farm-health`, `/weather`, `/alerts`, `/history` | E2E |
| Crop Advisor `/app/crop` | `GET /farm`, `GET /farm/options`, `POST /crops/analyze` | E2E, vitest |
| Yield Forecast `/app/yield` | `GET /yield/options`, `GET /farm`, `POST /yield/analyze` | E2E, vitest |
| Fertilizer `/app/fertilizer` | `GET /farm`, `POST /fertilizer/analyze` | E2E, vitest |
| Weather `/app/weather` | `GET /weather`, `POST /weather/refresh`, `GET /weather/history`, `GET /weather/thresholds` | E2E (live + provider outage → cached), vitest |
| Alerts `/app/alerts` | `GET /alerts`, `GET /alerts/{id}`, `POST /alerts/{id}/read`, `/resolve`, `POST /alerts/evaluate` | E2E, vitest |
| Farm Health `/app/health` | `GET /farm-health`, `POST /farm-health/snapshots`, `GET /farm-health/history` | E2E, vitest |
| History `/app/history[/:id]` | `GET /history`, `GET /history/{id}` | E2E |
| Farm Profile `/app/profile` | `GET /farm`, `PUT /farm`, `GET /farm/options` | E2E, vitest |
| Settings `/app/settings` | `GET /auth/me`, `POST /auth/password`, `POST /auth/logout`, `GET /models` | E2E |
| Copilot `/app/copilot` | none — honest "Coming in Phase 8", no input box | E2E, vitest |
Not used by the UI: `GET /health` (system health), `GET /models/{task}`.

## 3. Files created / modified (frontend `src/`)
- **Client/auth:** `lib/apiClient.js` (rewritten), `lib/format.js`, `lib/forms.js`, `lib/links.js`, `app/auth.jsx`, `app/App.jsx`, `app/routes.jsx`, `app/navigation.js`
- **Shell/UI kit:** `components/layout/AppShell.jsx`; new `components/ui/{Banner,DataBoundary,Stat,Select}.jsx`; `components/analysis/{NumField,ModelCard,SavedNote}.jsx`; `ui.css` additions
- **Hooks:** `hooks/useFarm.js`, `hooks/useAnalysis.js`
- **Pages:** `features/{auth,landing,overview,crop,yield,fertilizer,weather,alerts,history,health,profile,settings,copilot}/…`, `features/features.css`
- **Tests:** `test/utils.jsx`, `lib/apiClient.statuses.test.js`, `features/results.test.jsx`, `features/pages.test.jsx`, updated `components/ui/ui.test.jsx`
- **Other:** `frontend/.env.example`, `e2e/run_e2e.py`, `e2e/support/fake_open_meteo.py`, this doc, README section. Deleted: `features/devtools/PhasePlaceholder.jsx`.
- **Backend:** no changes.

## 4. Authentication and API-client behaviour
- Base URL from `VITE_API_BASE_URL` (empty → same origin / Vite dev proxy). No secrets in frontend env.
- Cookie session (`credentials: 'include'`); no JWT or any token in localStorage/sessionStorage (grep-verified, unit-tested).
- Origin/CSRF protection is untouched: the backend only accepts `CORS_ORIGINS` (default `http://localhost:5173`).
- Errors normalised to `ApiError {status, code, message, details, retryable}` from `{error:{…}}`, FastAPI `{detail:string|list}`, non-JSON and empty bodies. Raw bodies/stack traces are never shown. 401/403/404/409/422/429/503 and network/timeout (30 s) handled; 422 `details` become field-level errors.
- A 401 on any non-auth request clears cached data and sends the user to sign-in (expired session). 409 `farm_profile_required` / `coordinates_required` render dedicated empty states.
- Duplicate requests avoided through react-query keys; no retries on 4xx; mutations disabled while pending. Logout navigates first, then calls the API, then drops all cached queries.

## 5. Honest-labelling decisions
- Crop: "vote share, not a calibrated probability"; real TreeSHAP contributions; profile prefill is a visible checkbox that never overrides typed input.
- Yield: prominent "state-level reference estimate — not your farm's yield"; interval only if the API supplies it; `available:false` shown as an explicit unavailable state; real held-out metrics.
- Fertilizer: "Rule-based, not machine learning" and "Not a dosage recommendation"; no quantities.
- Weather: banner distinguishes live / recent / **cached (not current weather)** with source, retrieval time and age; provider failure with no cache is an error, never invented data.
- Farm Health: 40/40/20 weights stated as **my design choice, not scientifically validated**; yield-vs-baseline is excluded (weight 0).
- Mock data exists only in test files.

## 6. Verification — exact results (run on 2026-10-12)
| Check | Command | Result |
|---|---|---|
| Frontend unit/integration tests (mocked fetch) | `cd frontend && npx vitest run` | **5 files, 48 tests passed** |
| Backend suite, real MySQL 8 | `cd backend && python3 -m pytest -q` | **274 passed** (82 s) |
| Production build | `cd frontend && npm run build` | success; `index-*.js` 714.37 kB (203.58 kB gzip), CSS 20.63 kB. Chunk-size warning only (no route code-splitting yet) |
| Backend import / route check | `from app.main import app; app.openapi()` | imports; 30 operations on 29 paths, all those in §2 present |
| Real-browser E2E | `python3 e2e/run_e2e.py` | **15/15 steps passed, 0 browser console/page errors** |

E2E (headless Chromium → Vite :5173 → FastAPI :8000 → MySQL 8) steps: unauthenticated redirect; register with 422 then success; profile create; crop; yield; fertilizer; weather live; alerts (list/detail/evidence/read/resolve/filter/evaluate); history; farm health snapshot; overview; settings + copilot; provider outage → cached snapshot labelled with age; mobile 390 px (tab bar, drawer, no horizontal overflow on 7 pages); logout, wrong password, cross-user alert and history access (404). Screenshots: `docs/phase7-screenshots/`.

### Real vs mocked
- Vitest: **mocked** `fetch`; component logic is real.
- E2E: **real** browser, frontend, backend, MySQL and trained models. **Weather provider is a local stand-in** (`e2e/support/fake_open_meteo.py`, synthetic data incl. a 130 mm rain day) because the sandbox cannot reach api.open-meteo.com. So the E2E proves wiring, labelling and outage handling, **not** live Open-Meteo output.

### Bugs found and fixed by verification
1. Register bounced to login (query cache cleared the session observer) → keep the `me` query on reset.
2. Post-signup redirect ignored profile state → `RedirectIfAuthed` picks the target.
3. Weather page overflowed 730 px on mobile (`.stack` grid min-content) → `minmax(0,1fr)`.
4. Logout was intercepted by the route guard (went to /login) → navigate before clearing the session.
5. Profile form allowed clearing only one coordinate (unit test caught it) → both-or-neither check.

## 7. Remaining limitations / blockers
- Live Open-Meteo not verified from the sandbox; run `python3 scripts/smoke_weather_live.py` on your machine.
- Bundle is a single 714 kB chunk (route lazy-loading deferred).
- Landing page is a stub; Copilot is Phase 8.
- Yield remains a state-level reference by design; crop shares are uncalibrated by design.
- Browser E2E is a Python Playwright script, not part of CI; `--stop-provider-cmd` kills the stand-in via `/tmp/fake_om.pid`.

## 8. Run locally
```bash
cp .env.example .env             # fill DB credentials and a strong JWT/secret
bash scripts/start_mysql_sandbox.sh   # or use your own MySQL 8 + migrations
cd backend && pip install -r requirements.txt && python3 -m uvicorn app.main:app --port 8000
cd frontend && npm ci && npm run dev    # http://localhost:5173
# tests
cd frontend && npx vitest run && npm run build
cd backend && python3 -m pytest -q
# E2E (needs playwright + chromium; stand-in provider for weather)
python3 e2e/support/fake_open_meteo.py &    # writes /tmp/fake_om.pid
WEATHER_BASE_URL=http://127.0.0.1:9911/v1/forecast  # set for the backend before starting it
python3 e2e/run_e2e.py
```

## 9. Compliance audit (grep results)
- `.ts/.tsx` files: none. SQLAlchemy / Express: none. 
- `localStorage`/`sessionStorage` in app code: none. Hard-coded secret patterns in `backend/app` and `frontend/src`: none.
- Mock/fake responses outside tests: none. `.env` files are excluded from the zip; `.env.example` has placeholders only.
- No new frontend dependency added.
