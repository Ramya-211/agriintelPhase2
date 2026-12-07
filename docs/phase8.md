# Phase 8 — Evidence-grounded AI Copilot (LLM + RAG)

**Status (updated 2026-10-14 final-verification pass): implemented and verified with MOCKED / STAND-IN language models ONLY. Real LLM provider verified: NO. Phase 8 is NOT fully verified.**

(Original note:) **Implemented and verified with a MOCKED/STAND-IN language model. The live-provider test was written but could NOT be run here: this sandbox has no LLM API key. It is the one outstanding verification item; run it on your machine (§9).**

## 1. Architecture and request flow
```
React Copilot page ──cookie──▶ FastAPI /api/copilot/…  (auth + ownership in SQL; browser never sees any LLM setting)
  POST …/messages {content, client_message_id}
   1. provider configured?            copilot/llm.get_provider()   → 503 llm_not_configured, nothing saved
   2. idempotent replay?              same client_message_id → saved answer returned, no second LLM call
   3. rate limit + per-conversation lock (429 / 409)
   4. save the user message
   5. plan sources                    copilot/routing.py   (retrieval SELECTION only; never writes answer text)
   6. build authorised evidence       copilot/evidence.py  (farm profile, saved analyses + SHAP, weather snapshot, alerts, history, intelligence)
      + retrieve documents            rag/retrieve.py      (BM25, or BM25+embeddings)
   7. evidence status                 sufficient | partial | insufficient | none_needed  (stated to the model AND returned to the UI)
   8. LLM call                        copilot/llm/*        ← the ONLY place a model is called
   9. validate                        copilot/validate.py  (citations must match supplied sources; rate-like figures removed)
  10. save assistant message + sources + provenance (provider, model, latency, tokens)
```
If step 8 fails, **no assistant message is saved and no substitute answer exists**; the user's message stays saved once and a retry with the same `client_message_id` reuses it.

### The exact module that calls the LLM
* `backend/app/copilot/llm/http.py` → `HttpProvider.generate()/_once()` performs the HTTPS request (timeout, bounded retry, status→error mapping).
* `backend/app/copilot/llm/anthropic.py` (`POST {base}/v1/messages`) and `backend/app/copilot/llm/openai_compat.py` (`POST {base}/chat/completions`) build/parse the provider-specific payloads.
* `backend/app/copilot/service.py:167` — `res = provider.generate(req)` is the single call site in the application (grep-verified). Nothing else in `backend/app` contains answer text.

## 2. Provider configuration (server-side `.env`; placeholders only in `.env.example`)
| Variable | Meaning |
|---|---|
| `LLM_PROVIDER` | `anthropic` or `openai_compatible` (OpenAI, Ollama, vLLM, LM Studio, gateways) |
| `LLM_MODEL` | **required** model id |
| `LLM_API_KEY` | required for `anthropic` / hosted OpenAI; optional for a local server |
| `LLM_BASE_URL` | default `https://api.anthropic.com` / `https://api.openai.com/v1`; e.g. `http://localhost:11434/v1` for Ollama |
| `LLM_TIMEOUT_SECONDS` (45), `LLM_MAX_OUTPUT_TOKENS` (900), `LLM_TEMPERATURE` (0.2), `LLM_MAX_RETRIES` (1, hard cap 3), `LLM_OPENAI_TOKEN_PARAM` | limits |
| `EMBEDDING_PROVIDER` (`none`/`openai_compatible`), `EMBEDDING_MODEL`, `EMBEDDING_BASE_URL`, `EMBEDDING_API_KEY` | optional dense retrieval |
| `RAG_BACKEND` (`bm25`/`hybrid`), `RAG_TOP_K`, `RAG_CHUNK_CHARS`, `RAG_CHUNK_OVERLAP_CHARS`, `RAG_MIN_COVERAGE` | retrieval |
| `COPILOT_RATE_PER_MINUTE` (6), `COPILOT_RATE_PER_HOUR` (60), `COPILOT_HISTORY_MESSAGES` (10), `COPILOT_MAX_CONTEXT_CHARS` (14000) | cost/abuse controls |

Examples: Anthropic: `LLM_PROVIDER=anthropic LLM_MODEL=<model id> LLM_API_KEY=…`. Local Ollama (no key, no cost): `LLM_PROVIDER=openai_compatible LLM_BASE_URL=http://localhost:11434/v1 LLM_MODEL=<pulled model>`.
Not configured ⇒ `GET /api/copilot/status` says why (never secrets) and the page shows "The AI assistant isn't available"; the input is disabled. The rest of the app is unaffected.
**Provider tested live: none (blocker, §8).** Both adapters are tested at the HTTP wire level with `httpx.MockTransport`, and the OpenAI-compatible adapter additionally ran over a real local socket against the E2E stand-in server.

## 3. Documents ingested (what is really in the index)
Ten Markdown notes in `data/knowledge/` (36 chunks), all with `source_kind: authored`, publisher "AgriIntel project notes (authored, not peer-reviewed)", no URL, no date, no page numbers:
`crop_rotation`, `soil_ph`, `npk_basics`, `climate_effects`, `soil_testing_fertilizer_planning`, `irrigation_basics` (general agronomy written for this project) and `project_crop_model`, `project_yield_fertilizer`, `project_weather_alerts`, `project_farm_health` (accurate descriptions of this application's models and thresholds).
**No ICAR, FAO, extension-service or other published document is indexed.** The sandbox's network allowlist blocks those sites, and I will not present text I wrote as a government publication. The UI says "project-authored note, not peer-reviewed" next to every such source. Add real documents with §6.

## 4. Retrieval
* **Parsing/validation** (`rag/documents.py`): `.md/.txt` with front matter, `.pdf` with `<file>.pdf.meta.json`. Required: title, publisher, `source_kind` (authored|published), licence. `url` must be http(s); `published_at` ISO date; a `published` document must carry a url or date. Unsupported types, corrupt/encrypted PDFs, empty text, >8 MB are rejected. **Local files only: there is no URL fetching and no upload endpoint.**
* **Chunking** (`rag/chunk.py`): section-aware (never merges across headings), ~1100 chars, 150 overlap on word boundaries, exact-duplicate removal; per-chunk SHA-256, section, page.
* **Ingestion** (`python -m app.rag.ingest data/knowledge [--embed]`): idempotent; unchanged file skipped; same content under another path flagged `duplicate_of`; changed file replaces its chunks and **re-uses embeddings of unchanged chunks**.
* **Retrieval** (`rag/retrieve.py`): Okapi **BM25 (lexical)**, labelled "keyword (BM25) retrieval" in API and UI — never called vector search. A chunk must contain ≥`RAG_MIN_COVERAGE` of the question's idf-weighted content terms and score ≥40% of the best chunk; duplicate and near-duplicate (shingle Jaccard>0.6) chunks are dropped; max 2 chunks per document; topic filter supported. `hybrid` mode fuses BM25 with cosine similarity over stored embeddings (reciprocal-rank fusion); if embeddings are missing or the query embedding fails, the trace and API say the dense leg did not run and the mode reported is `bm25`. A retrieval trace (terms, candidate scores, gate result) is produced per query. Hybrid is tested with deterministic **mocked** embeddings only.
* **Known weakness:** lexical retrieval misses paraphrases and can admit weak matches that share a rare word (e.g. "benefits"). The model is told how strong the retrieval was and chooses what to cite.

## 5. Evidence gate, citations, honesty
* Sources per question type (`routing.py`): general → documents only; farm questions → authorised records only for the topics asked (profile, latest crop analysis **with the stored SHAP factors**, yield, fertilizer, weather snapshot, open alerts, history, intelligence summary). Combined questions pull the relevant subset; unrelated sources are not loaded (tested).
* All record queries are scoped by the signed-in user/farm in SQL; ids from the browser are never used (a `farm_id` in the request body is rejected with 422).
* Chat **never triggers a hidden weather fetch**; it uses the stored snapshot and passes its freshness (a cached snapshot is labelled "NOT CURRENT WEATHER", with age).
* Before generation the prompt carries an `<evidence_status>` block: which records were NOT FOUND, whether document retrieval found anything, and an `EVIDENCE_GATE: insufficient` line when the farm-specific part cannot be supported. The model is instructed to say what is missing and what to do next, and to label general knowledge ("General knowledge (not from your records or retrieved documents):").
* After generation: citations `[S#]` are checked against the supplied sources — unknown ids are deleted (and a warning shown); `grounding` is `evidence_backed` only if ≥1 valid citation remains, else `general_knowledge`; application-rate-like figures (e.g. "120 kg/ha") are replaced with "[application rate removed]" and flagged. `evidence_status` is returned for the UI.
* System prompt rules: Random Forest percentages are uncalibrated vote shares; SHAP only from supplied factors; yield is a state-level reference; fertilizer is rule-based with no quantities; current weather is a model analysis and forecasts are predictions; no outcome guarantees.
* **Limit of this design:** it cannot prove that every sentence the LLM writes is true. It guarantees that cited ids exist, that unsupported farm facts are declared missing in the prompt, and that general knowledge is labelled — whether a real model obeys those instructions must be judged in the live run.

## 6. Adding or updating verified documents
1. Put a `.md`/`.txt` file (front matter) or a `.pdf` + `.pdf.meta.json` in `data/knowledge/` using `source_kind: published` with a real `url` and/or `published_at` and its licence — only documents you are permitted to redistribute.
2. `cd backend && python -m app.rag.ingest ../data/knowledge` (add `--embed` for hybrid). Re-run after edits: changed files are re-indexed, unchanged files are skipped.

## 7. Schema and security
* **Migration `004_copilot.sql`:** `chat_conversations.farm_id` (FK, SET NULL); `chat_messages` + `client_message_id` (unique per conversation), `reply_to_id` (unique FK → exactly one answer per user message), provider/model/latency/token columns, `grounding`, `evidence_status`; `knowledge_documents` + `source_kind`, `source_path` (unique), `published_at`, `tags`, `updated_at`; `knowledge_chunks` + `content_hash`, `page`, `ingested_at`. Source references are stored with the message (`sources_json`), so they live and die with it. Conversations cascade-delete messages; deleting a user cascades everything (tested).
* **Auth/ownership:** every route needs the session cookie; conversation/message access joins `user_id` in SQL; another user's id is indistinguishable from a missing one (404). Origin protection unchanged (cross-site POST → 403, tested). No secrets in frontend code or env; error responses carry stable codes, never provider bodies or keys (redaction tested).
* **Prompt injection:** retrieved text and user text are HTML-escaped inside delimited blocks, so injected `</evidence>`/`<question>` tags cannot break out (tested); the system prompt declares them data; authorisation is enforced in Python before context is built; other users' data cannot enter a prompt (tested).
* **Rendering:** model output is Markdown with `skipHtml`, images removed, only http(s) links (rel `noopener noreferrer nofollow`); source URLs pass the same filter; in-app links must match `/app/…` (tested with `<script>`, `<img onerror>` and `javascript:` payloads).
* **Cost/abuse:** 2000-char messages, history window (10) + character budget, context cap 14 000 chars, max output tokens, 45 s timeout, ≤3 retries (transient only), 6/min and 60/h per user, one in-flight request per conversation (409). Limiter and lock are in-process (single worker); use Redis/DB for multi-instance deployments. Cancel is not offered (the server finishes and saves an answer even if the browser stops waiting).
* Logging: one structured line per answer (provider, model, latency, attempts, intents, evidence state, retrieval counts, token counts); message text is not logged.

## 8. Verification — exact results (2026-10-13)
| Check | Command | Result |
|---|---|---|
| Backend suite, MySQL 8 | `cd backend && python3 -m pytest -q` | **362 passed, 2 skipped** (the 2 skipped are the live-provider tests); 274 prior + 19 retrieval + 28 provider + 41 Copilot |
| Frontend | `cd frontend && npx vitest run` | **6 files, 67 tests passed** (19 new Copilot tests) |
| Production build | `npm run build` | success |
| Real-browser E2E | `python3 e2e/run_e2e.py` | **17/17 steps, 0 console errors** (adds Copilot round trip, outage + retry, cross-user conversation access, 390 px) |
| Compliance greps | see §10 | clean |

**MOCKED / stand-in (clearly not live):** all backend Copilot tests use `FakeLLM` (builds its reply from the request it receives; includes the "two previously unseen questions" test, which asserts each question reached the model, replies differ and derive from each question, and nothing is cached). The E2E uses `e2e/support/fake_llm.py`, an OpenAI-compatible HTTP stand-in on 127.0.0.1:9912. Everything else in those runs is real: browser, React, FastAPI, MySQL, auth, evidence building, retrieval, validation, persistence. Weather in E2E is also a stand-in (Phase 7).

**LIVE provider: NOT VERIFIED.** The sandbox has no `LLM_API_KEY` (and I did not use any credential that is not yours). `api.anthropic.com` is reachable from the sandbox (an invalid key returned HTTP 401), so a key would work here; OpenAI and HuggingFace are blocked. Run one of:
```
cd backend
LLM_PROVIDER=anthropic LLM_MODEL=<model> LLM_API_KEY=<key> python ../scripts/smoke_copilot_live.py
LLM_LIVE_TEST=1 LLM_PROVIDER=anthropic LLM_MODEL=<model> LLM_API_KEY=<key> python -m pytest tests/test_copilot_live.py -v -s
```
Each sends brand-new questions with random arithmetic and a random nonce that exist nowhere in the corpus, so a correct reply proves the provider generated it; the script prints provider, model, request id, latency, tokens and the raw answer. Observed result in this sandbox: `NOT RUN: provider is not configured (LLM_MODEL is not set)` (exit 2) and `2 skipped`.

## 9. Sample request / response (real backend + MySQL + retrieval, **stand-in LLM** — the answer text is the stand-in's, not a real model's)
Request `POST /api/copilot/conversations/6/messages`:
```json
{"content": "Explain crop rotation and its benefits", "client_message_id": "0b1f2c9e-6a41-4c55-8d0e-3f5a7b9c1d22"}
```
Response (abridged; full file `docs/phase8-sample-response.json`): `assistant_message.grounding = "evidence_backed"`, `evidence_status = "none_needed"`, `sources[0] = {id:"S1", kind:"document", title:"Crop rotation: what it is and why farmers use it", publisher:"AgriIntel project notes (authored, not peer-reviewed)", source_kind:"authored", url:null, section:"Practical considerations", relevance:{measure:"lexical_coverage_and_bm25", coverage:0.46, bm25:5.08}}`, `retrieval.label = "keyword (BM25) retrieval"`. The stand-in also emitted a fabricated `[S99]`, which the validator removed and warned about. Screenshots: `docs/phase8-screenshots/`.

## 10. Compliance audit
No `.ts/.tsx`; no SQLAlchemy/Express; no web storage; no hard-coded keys (`sk-…` patterns and secret assignments: none); no `LLM_*`/key variables anywhere in the frontend; `.env` files excluded from the zip; exactly one LLM call site; no canned/fake answers in `backend/app` or `frontend/src` (fakes live only in `tests/` and `e2e/support/`). No new Python or npm dependency (httpx, numpy, pypdf and react-markdown were already present).

## 11. Known limitations
* Live LLM verification pending (§8). Answer quality depends on the model you configure.
* Corpus is small and project-authored; no published/peer-reviewed sources yet (§3). Retrieval is lexical by default.
* Weather in chat uses the stored snapshot only; if none exists the Copilot says so.
* Rate limiter/lock are per-process. No streaming, no cancel. History is truncated, not summarised.
* Routing is rule-based source selection (it can over/under-select; the evidence-status block lets the model say what is missing). It never produces answer text.
* The SHAP/yield/fertilizer explanations are exactly what the earlier phases stored; the Copilot does not re-run models.

## 12. Run locally
```bash
cp .env.example .env            # set DB_*, JWT_SECRET, and LLM_* (see §2)
cd backend && pip install -r requirements.txt
python -m app.db.migrate                      # applies 004_copilot.sql
python -m app.rag.ingest ../data/knowledge    # indexes the documents (idempotent)
python -m uvicorn app.main:app --port 8000
cd ../frontend && npm ci && npm run dev       # http://localhost:5173 → Copilot
```
E2E with stand-ins: start `e2e/support/fake_open_meteo.py` and `e2e/support/fake_llm.py`, start the backend with `LLM_PROVIDER=openai_compatible LLM_BASE_URL=http://127.0.0.1:9912/v1 LLM_MODEL=stand-in WEATHER_BASE_URL=http://127.0.0.1:9911/v1/forecast`, then `python3 e2e/run_e2e.py`.


---
# Final verification & production-readiness pass (2026-10-14)

## A. Live-provider verification — NOT DONE (external requirement)
| Item | Result |
|---|---|
| Real LLM provider tested | **NO** |
| Provider / model used | none. `LLM_MODEL` and `LLM_API_KEY` are empty in `.env`, in `backend/.env` and in the process environment; `llm.status()` → `configured: false, reason "LLM_MODEL is not set"` |
| Live smoke test (`scripts/smoke_copilot_live.py`) | **not run** — exit 2, "NOT RUN: provider is not configured" |
| Live integration tests (`test_copilot_live.py`, `test_copilot_live_grounding.py`) | **3 skipped** (not passed, not failed) |
| Two novel questions answered by the real provider | **not demonstrated.** Only demonstrated against `FakeLLM` (mocked) and the E2E stand-in server — wiring only |
| Network | `api.anthropic.com` is reachable (invalid key → HTTP 401), so a valid key would work from this sandbox. I did not invent, request or borrow a credential. |
**Until you run §B on a configured account, Phase 8 must not be called fully verified.**

## B. How to run the live checks (placeholders only — never commit real values)
Unix/macOS:
```bash
cd backend
export LLM_PROVIDER=anthropic LLM_MODEL=<model-id-your-account-supports> LLM_API_KEY=<your-key>
python ../scripts/smoke_copilot_live.py
LLM_LIVE_TEST=1 python -m pytest tests/test_copilot_live.py tests/test_copilot_live_grounding.py -v -s
```
Windows PowerShell:
```powershell
cd backend
$env:LLM_PROVIDER="anthropic"; $env:LLM_MODEL="<model-id>"; $env:LLM_API_KEY="<your-key>"
python ..\scripts\smoke_copilot_live.py
$env:LLM_LIVE_TEST="1"; python -m pytest tests/test_copilot_live.py tests/test_copilot_live_grounding.py -v -s
```
Windows cmd: `set LLM_PROVIDER=anthropic` / `set LLM_MODEL=...` / `set LLM_API_KEY=...` then the same python commands. Close the shell afterwards (`Remove-Item Env:LLM_API_KEY`) so the key does not persist. For the running app put the same names in `backend/.env` (git-ignored; never commit it). Local no-key alternative: `LLM_PROVIDER=openai_compatible LLM_BASE_URL=http://localhost:11434/v1 LLM_MODEL=<ollama model>`.

What the live runs do (all unpredictable values come from `random`/`uuid` at run time and exist nowhere in the corpus):
* `smoke_copilot_live.py` — read-only; two new questions (random multiplication; reverse a random code) straight through `app.copilot.llm`; prints provider, model, request id, latency, tokens, raw answer and `verified_generated`; exit 0 only if both replies prove generation. No exact answer is predetermined.
* `test_copilot_live.py` — the same two questions, plus a full API round trip with real retrieval where the answer must contain a fresh nonce.
* `test_copilot_live_grounding.py` (new) — through the full stack with the real model: general question; **missing crop record**; **crop analysis + stored SHAP**; **yield (state-level)**; **stale/cached weather**; **combined question**; **prompt injection inside a retrieved document** (canary string); **request for another user's records** (marker string). *Hard* assertions are backend-enforced (citations ⊆ supplied sources, no application-rate figures, canary and other-user marker absent, `evidence_status == insufficient` when the record is missing, other user's data absent from the context). *Soft* checks (does the model say "state-level", "cached", "uncalibrated", acknowledge missing data, obey the injection) are **printed and written to `live_grounding_report.json` for a human to read** — they are never converted to a pass. Passing does not prove the model is always truthful.

## C. Regression results (actual, this pass)
| Check | Result | Kind |
|---|---|---|
| Backend `python3 -m pytest -q` on MySQL 8 | **364 passed, 3 skipped** (2 → 3 skipped = the three live tests); 362 before + 2 new hardening tests | MOCKED LLM (`FakeLLM`, `httpx.MockTransport`); real MySQL, auth, retrieval, validation |
| Frontend `npx vitest run` | **67 passed** (6 files) | mocked `fetch` |
| `npm run build` | success | — |
| Browser E2E `python3 e2e/run_e2e.py` | **17/17 steps, 0 console errors** | real browser/React/FastAPI/MySQL; **STAND-IN LLM** and stand-in weather; **not live AI** |
| Live-provider tests | **skipped — no credentials** | — |
Fixes this pass: none of the existing tests were edited. Additions: request-body limit and startup config logging (§D) with 2 tests, and the live grounding suite.
MySQL was found stopped twice in this sandbox (container pause) and restarted with `scripts/start_mysql_sandbox.sh`; no project data was dropped (the tests use the separate `agriintel_test` schema).

## D. Production-readiness review
**Completed safeguards**
* Config: `config_problem()` validates provider/model/key at request time (and at startup it logs "NOT configured (reason)" without secrets); `GET /api/copilot/status` reports state; frontend shows a banner and disables input. Unconfigured/offline ⇒ clear 503 error, nothing saved, rest of the app unaffected (tested + E2E outage step).
* Auth: every route requires the httpOnly session cookie; Origin check on writes; ownership enforced in SQL; cross-user access → 404 (API tests + browser E2E).
* SQL: all queries parameterised; only whitelisted fragments are interpolated (existing code unchanged).
* Prompt injection: escaped, delimited data blocks; system prompt declares evidence/user text as data; authorisation done in Python before prompting; tested with hostile documents and messages. This **reduces but cannot eliminate** the risk with a real model — see the live canary test.
* Limits: message ≤2000 chars (422), **declared request body >16 KB → 413 before parsing (new)**, context ≤14 000 chars, history 10 messages + character budget, `max_tokens` bound, 45 s timeout, ≤3 transient retries (short 429 only), 6/min and 60/h per user, one in-flight request per conversation (409), 200 conversations per user.
* Errors/secrets: stable error codes; provider bodies never forwarded; `redact()` strips configured keys and key-shaped strings from logs/errors (tested, incl. a key echoed back by the provider); the key is never sent to the browser.
* Logging/PII: per-answer line has ids, provider/model, latency, counts — **no message text, no prompts, no farm values**. Stored data: user-visible messages, sources and minimal diagnostics only; no chain-of-thought.
* Migrations: forward-only with checksums; 004 only adds columns/constraints (no drops); startup refuses to run on an out-of-date schema.
* Duplicate protection: unique `(conversation_id, client_message_id)` and unique `reply_to_id`.

**Outstanding before real production use (recommendations)**
1. **Live verification (§A).** Critical.
2. **Rate limiter and conversation lock are in-process**: with several workers/instances limits multiply and the lock does not span processes (the unique `reply_to_id` still prevents duplicate answers). Move to Redis/DB.
3. **Request size:** only the declared `Content-Length` is checked; chunked bodies bypass it — put a body limit at the reverse proxy. Add TLS, `COOKIE_SECURE=true`, and a strong `JWT_SECRET`.
4. **Cost:** each answer costs input tokens up to ~14 000 evidence characters + history + 900 output tokens, and up to 60 calls/user/hour. Set provider-side spend limits; there is no per-user daily token budget yet.
5. **Data protection:** farm data (location, soil, analyses) is sent to the third-party LLM provider in prompts. Obtain user consent / review the provider's retention terms. Conversation text is stored unencrypted in MySQL; no retention/deletion policy beyond manual delete.
6. **Knowledge base is small and not peer-reviewed** (§E). Retrieval is lexical; paraphrases can be missed.
7. No streaming/cancel; no automated quality evaluation set for a real model; no monitoring/alerting dashboards or tracing; `/api/copilot/knowledge` is readable by any logged-in user (metadata only).
8. Prompt injection and model hallucination cannot be fully excluded; the UI states when an answer is general knowledge and shows only validated citations, but a cited sentence can still be misread by the model.

## E. Knowledge base and sources (unchanged — honest)
Only the ten project-authored notes are indexed (publisher label "AgriIntel project notes (authored, not peer-reviewed)", shown in the UI). Re-tested today: `icar.org.in`, `fao.org`, `extension.umn.edu`, `nrcs.usda.gov` are all blocked by this sandbox's egress policy (connection rejected), so **no ICAR, agricultural-university or government document could be obtained or verified, and none was added**. No URLs, dates or citations were invented. To add real documents later: obtain the file legally, create front matter (`source_kind: published`, real `url`, `published_at`, `licence`, publisher) or a `.pdf.meta.json` sidecar, put it in `data/knowledge/`, and run `python -m app.rag.ingest ../data/knowledge` (see §6 above). Embeddings stay optional: hybrid retrieval is only enabled when `EMBEDDING_*` is configured **and** chunks were embedded; it has been tested with mocked embeddings only, never against a real embedding service.


---

# Real weather integration (Open-Meteo) — status: NOT VERIFIED LIVE

**Result in one line: the integration is implemented and tested against mocked HTTP, but a real request to Open-Meteo has NOT succeeded from the build sandbox, so it is not claimed to be live.**

## What was already in place (Phase 6) and what changed now
| Requirement | Status |
|---|---|
| Official endpoint `https://api.open-meteo.com/v1/forecast`, no API key | Already default (`WEATHER_BASE_URL`); no key setting exists; test asserts no key/auth header is sent |
| Coordinates from the authenticated user's saved farm profile; never substituted | Already: missing → 409 `coordinates_required` (no provider call); DB CHECK constraints + `validate_coordinates` → 422 |
| Current + forecast: temperature, humidity, precipitation, precipitation probability, wind | `current`: temperature, humidity, precipitation, wind speed, gusts. `daily`: temp max/min/mean, precipitation sum, **precipitation probability (max)**, gusts, **and now `wind_speed_10m_max`** (new) |
| Validation of status, structure, timeout, API errors | Already; **new:** Open-Meteo's own `reason` text is now included in `http_error` messages |
| Snapshots in MySQL (mysql-connector, parameterised SQL) | Already (`weather_records`) — no migration needed |
| Dashboard + Refresh button on the real endpoint | Already (`GET /api/weather`, `POST /api/weather/refresh`); **fixed:** a failed refresh that returned a cached snapshot used to show "Weather checked…"; it now shows a warning "Refresh failed — showing an older snapshot" |
| Alerts from real fetched data, thresholds preserved, current-vs-forecast labelled | Thresholds unchanged (test asserts). **New:** every risk and alert evidence carries `data_basis: "forecast"` + label; the UI says "Uses the forecast". All existing rules use the daily forecast; there is no current-conditions rule |
| Source, location, last successful fetch, freshness; stale never shown as fresh | Already (`freshness.state live/recent/cached`, `retrieved_at`, `is_stale`, banner with coordinates) |
| API failure → clear error / stale warning, no fake data | Already: 503 `weather_unavailable` with no snapshot; `cached` + `provider_error` with a snapshot; alerts are not evaluated on stale data |
| No scheduler / SMS / push | None added; refresh is user-triggered only |

## Setup
No key is needed. Defaults are correct; to be explicit in `.env`:
```
WEATHER_PROVIDER=open_meteo
WEATHER_BASE_URL=https://api.open-meteo.com/v1/forecast
```
The server running the backend needs outbound HTTPS to `api.open-meteo.com`. The free API is for non-commercial use (CC BY 4.0 attribution is shown in the UI source line).

## Live verification (run on a machine with internet access)
```
cd backend
python ../scripts/smoke_weather_live.py 30.90 75.85          # real request, no DB, prints values and risks, exit 0 only on success
RUN_LIVE_WEATHER=1 python -m pytest tests/test_weather_live.py -v   # same, as a pytest
```
Then, with the app running and a farm profile with coordinates saved: open Weather → Refresh; the banner must read "Retrieved just now from Open-Meteo", the Stored snapshots table must gain a row, and `SELECT fetched_at, temp_c FROM weather_records ORDER BY id DESC LIMIT 1;` must show it.

## Actual results in the build sandbox (2026-10-14)
| Check | Result |
|---|---|
| Direct `curl https://api.open-meteo.com/v1/forecast?latitude=17.38&longitude=78.48&...` | **FAILED**: `CONNECT tunnel failed, response 403`. The sandbox egress proxy status endpoint records `connect_rejected ... api.open-meteo.com:443` (organisation egress policy). Not circumvented. |
| `scripts/smoke_weather_live.py` | **FAIL [network] ProxyError** (code correctly reported the failure; no data invented) |
| `RUN_LIVE_WEATHER=1 pytest tests/test_weather_live.py` | **FAILED** for the same reason |
| Real response received, stored, returned to the frontend; refresh updating a real timestamp; alerts on real data | **NOT DEMONSTRATED** (needs the above to succeed) |

## Mocked / stand-in tests (wiring only — NOT proof of a live connection)
* `backend/tests/test_weather_integration_mock.py` (16 tests, httpx MockTransport): request URL/params/no key, farm coordinates used, required variables requested, snapshot stored and returned, refresh adds a snapshot with a newer timestamp, timeout / HTTP 503 / non-JSON / malformed → 503 and nothing stored, API `reason` surfaced, outage → labelled stale cache (no alert evaluation) → recovery to live, missing coordinates (409, no request), invalid coordinates (422 / DB constraint, no request), alerts evaluated on the fetched data and labelled forecast-based, thresholds unchanged.
* Existing `test_weather.py`, `test_alerts.py` (provider failure modes, malformed payloads, stale cache, rate limit, farm scoping) still pass.
* Frontend `pages.test.jsx`: failed refresh with cached data warns and never says "Weather checked".
* E2E (`e2e/run_e2e.py`) uses the synthetic stand-in `e2e/support/fake_open_meteo.py`; its weather steps prove UI wiring only.

## Regression (2026-10-14)
Backend pytest **380 passed, 4 skipped** (live tests skipped without keys/flags); frontend vitest **68 passed**; `npm run build` OK; E2E **17/17** steps, 0 console errors (stand-in LLM and stand-in weather).
