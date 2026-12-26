# 12 — Development Roadmap

| Metadata | Value |
|---|---|
| **Status** | Draft |
| **Last reviewed** | 2026-12-25 |
| **Source-of-truth tier** | Tier 4 (Execution Plan) aligned to Tier 2 Deadline (conservative cutoff **26 Dec 2026, 11:59 PM IST**) |
| **Related documents** | [01-requirements-analysis.md](01-requirements-analysis.md), [11-testing-and-quality-assurance.md](11-testing-and-quality-assurance.md), [13-project-directory-structure.md](13-project-directory-structure.md) |
| **Open decisions** | Confirm deadline in portal (26 vs 27 Dec); approve OCI hosting plan & live LLM API keys |

### Quick Milestone Status Snapshot (2026-12-26)

| Status Bucket | Scope / Milestone | Reference |
|---|---|---|
| **Completed (Merged on `main`)** | Foundation, **M1** Auth & RBAC (`users`), **M2** Scoring Engine (`matches`/`innings`/`deliveries`), **M3** Simulator & WebSocket Hub (local), **M4** Predictions & Leaderboard (`20261225_0004`, R-14 `3e6009f`), **M5** Fan Chat & 2-layer moderation (`20261226_0005`, homoglyph/outage hardening `d402d1d`), prod Caddy/Compose templates, backup/restore scripts, and GitHub Actions CI (`51963054168`) | PR #1 (`8cc2704`), PR #2 (`1a21354`), PR #3 (`ae707c9`), PR #4 (`c191216`), PR #5 (`490ee9c`), PR #6 (`6d9836d`) |
| **In-Progress (Local Branch, PR Pending)** | **M6** Async AI Commentary (`ai_commentary_cache`), 4-stage grounded *Ask the Match* (`POST /ask`), **G2** 3-highlight `innings_summaries`, `ai_usage_logs` (`20261226_0006`, `10 of 11` tables live), `AskPanel`, commentary badges (`201/201` Pytest `0` warnings) | Branch `feat/ai-commentary-ask-match` |
| **Deferred (Post-Core / Scale)** | **B1** PWA offline scoreboard, **B2** Web Push wicket alerts (`push_subscriptions`), **G1** Redis Pub/Sub multi-instance scaling (`--profile scale`), **B3** Voice Ask | Cut-line §3 below |
| **Blocked / Pending Owner Credentials** | Live external LLM key verification (`GROQ_API_KEY`/`GEMINI_API_KEY` for M5 Layer 2 & M6 live LLM calls), automated Playwright CI, external uptime alerting, daily backup cron, and **public `https://` / `wss://` deployment & 50-client public load test** | Phases 1/5/11/12 |

---

## 1. Scheduling Principle: Early Vertical Slice + Scoring-Weight Priority

Starting from **22 Dec 2026 evening (~8:30 PM IST)** to the conservative cutoff **26 Dec 2026, 11:59 PM IST**, roughly **4 days (~32–40 focused solo hours)** remain.

Two non-negotiable schedule rules:
1. **Deploy early (Phase 1/5), not on 26 Dec night!** Mandatory items only count when working on the **live public link**. Discovering an OCI firewall trap, CORS bug, or TLS issue 2 hours before submission is fatal.
2. **Freeze new features by 26 Dec morning** — keep the last 8–12 hours for 50-client WS load testing, incognito verification, docs polish, and walkthrough rehearsal.
3. **Commit incrementally across all 4 days** (evaluators inspect Git commit history for solo progress across the build window).

```mermaid
flowchart LR
    D22["22 Dec Night<br/>Approve Docs · P1 · P2"] --> D23["23 Dec<br/>P3 Scoring · P4 Sim · P5 WS · Early Deploy"]
    D23 --> D24["24 Dec<br/>P6 Predict · P7 Chat · P8 AI"]
    D24 --> D25["25 Dec<br/>P9 Frontend · P10 PWA/Push/G2"]
    D25 --> D26["26 Dec<br/>P11 QA/50-WS · P12 Submit & Walkthrough Prep"]
```

---

## 2. Phase-by-Phase Execution Plan (12 Phases)

### Phase 1 — Repository & Infrastructure Foundation *(Local Stack Complete; Cloud Provisioning Not Started)*
- **Priority:** P0 (Blocker) | **Est.:** 2–3 hrs | **Target:** 22 Dec Night
- **Objectives:** Initialize fresh Git repo (`main`), skeleton monorepo, `.gitignore`, `.env.example`, local Docker Compose (PostgreSQL 16 + FastAPI), `GET /api/health` returning `{ "status": "ok" }`, minimal Vite React shell, **provision OCI VM + DuckDNS** early (async wait if A1 capacity retries needed!).
- **Dependencies:** Owner approval of `docs/*` + OCI/LLM key setup.
- **Expected Outputs:** Running local stack, `GET /api/health` = `200`, initial clean commit, cloud account provisioning kicked off.
- **Status (2026-12-23):** Local stack merged via PR #1 (`8cc2704`). Cloud VM/Caddy provisioning remains *Not Started*.
- **Relevant Tests:** `T-API-01` *(Passed)*.
- **Risks:** OCI A1 "out of host capacity" → mitigate immediately by starting early and testing AMD Micro fallback.

### Phase 2 — Database Schema & Authentication (10 pts) *(Completed — Merged PR #2 `1a21354`)*
- **Priority:** P0 | **Est.:** 3 hrs | **Target:** 22 Dec Night / 23 Dec Morning
- **Objectives:** SQLAlchemy 2.0 async `users` model + Alembic migration (`20261223_0002`), `scripts/bootstrap_admin.py` (no auto-seeded default admin), `pwdlib[argon2]` hashing with semaphore, `PyJWT` (`HS256` pinned), `/api/auth/signup`, `/api/auth/login`, `/api/auth/me`, `get_current_user` & `require_admin`, `GET /api/admin/status`, and React `/login`, `/signup`, `/profile`, `/admin` UI.
- **Dependencies:** Phase 1.
- **Status (2026-12-25):** Reviewed, hardened (rate limiter per-key window tracking + `max_keys` cap, `23505`-scoped `IntegrityError`, `optional_user` revocation check, `sanitizeNextPath` guard), verified (`30/30` Pytest), and merged into `main` via PR #2 (`1a21354`).
- **Relevant Tests:** `T-AUTH-01` through `T-AUTH-05` *(Passed)*.
- **Risks:** Argon2 memory spike on 1 GB Micro VM → semaphore + tunable `ARGON2_MEMORY_COST_KIB`.

### Phase 3 — Cricket Delivery Model & Deterministic Scoring Engine (12 pts) *(Completed — Merged PR #3 `ae707c9`)*
- **Priority:** P0 | **Est.:** 3 hrs | **Target:** 23 Dec Morning
- **Objectives:** `matches`, `innings`, and `deliveries` SQLAlchemy models + migration (`20261225_0003`), pure Python `app/matches/scoring.py` (legal vs illegal balls, `overs_display`, CRR/RRR, batting/bowling/extras/over-wise/FoW aggregates, strike rotation incl. MCC 2022 Law 18.11), transactional `record_delivery()` using `SELECT ... FOR UPDATE` on `matches`, `GET /api/matches`, `GET /api/matches/:id`, `GET /api/matches/:id/scoreboard`, `GET /api/matches/:id/balls?since=<seq>`.
- **Dependencies:** Phase 2.
- **Status (2026-12-25):** Independently reviewed, fixed (MCC law `no_ball` + bye/leg-bye charges only 1 penalty run to bowler; `history_truncated` checks `since=0`), verified (`57/57` Pytest), and merged into `main` via PR #3 (`ae707c9`).
- **Acceptance Criteria:** Wides/no-balls never increment `legal_balls`; byes/leg-byes/penalties increment `legal_balls` & team runs only; `cumulative_*` matches SQL `SUM/COUNT`; concurrent inserts produce strictly gap-free `seq`.
- **Relevant Tests:** `T-SCORE-01`..`T-SCORE-04`, `T-SCORE-06` *(Passed)*.

### Phase 4 — Demo Match Simulator & Admin Control *(Completed — Merged PR #4 `c191216`)*
- **Priority:** P0 | **Est.:** 2 hrs | **Target:** 23 Dec Midday
- **Objectives:** Canonical `scripts/seed_demo.py` (idempotent, `--reset-cycle` safe reset), T10 delivery generator (`app/simulator/generator.py`), `SimulatorLeaderLock` (`pg_try_advisory_lock` on dedicated `AUTOCOMMIT` connection), resilient `SimulatorManager` loop with cycle rollover keeping `seq` monotonic, `POST /api/matches/:id/simulate` (`require_admin`, `step`/`start`/`pause`/`resume`/`speed`/`reset`).
- **Dependencies:** Phase 3.
- **Status (2026-12-25):** Hardened (`7f50aea`: serialized reset/step locks, pre-validated outcomes, `FORWARDED_ALLOW_IPS`, audit log), verified (`76/76` Pytest, 0 warnings), and merged into `main` via PR #4 (`c191216`). No new migration required; reuses `20261225_0003` columns.
- **Relevant Tests:** `T-AUTH-05`, `T-SCORE-04`, `T-SCORE-05` *(Passed)*.

### Phase 5 — WebSocket Hub, Replay & Early Live Deploy (20 pts — #1 Priority!) *(Hub Completed — Merged PR #4 `c191216`; Cloud Deploy Not Started)*
- **Priority:** P0 (Highest Scoring) | **Est.:** 4–5 hrs | **Target:** 23 Dec Afternoon/Evening
- **Objectives:** `EventBroker` protocol (`InMemoryBroker` default), `WebSocketHub` implementing **`BUFFERING → DRAINING → LIVE`**, bounded per-client queue (`4008` slow-client eviction), heartbeats (`25s`), anonymous read allowed on `/ws?matchId=<id>&since=<seq>`, post-commit broadcast, and React live Match Centre UI (`/matches/demo`).
- **Dependencies:** Phases 3 & 4.
- **Status (2026-12-25):** Hardened (`a8e4eda`: FIFO chunk-drain replay buffers, IP-cap race fix, `uvicorn`+`websockets` 0-warning test migration; `5012c99`: contiguous replay cursor, abort stale fetches, gated live invalidations; `8ab3763`: doc clarifications), verified (`76/76` Pytest, 50-WS loopback benchmark `p50=21.62 ms`, `p95=27.69 ms`, `max=29.71 ms`, `0` gaps/dups, desktop/mobile browser E2E), and merged via PR #4 (`c191216`). **Public cloud deployment (`https://` + `wss://`) and public load test remain Not Started.**
- **Relevant Tests:** `T-WS-01`..`T-WS-03`, `T-WS-05`, `T-WS-06` *(Passed)*; `T-WS-04` *(Passed locally on loopback; public `wss://` Not Started)*.

### Phase 6 — Predictions & Live Leaderboard (15 pts) *(Completed — Merged PR #5 `490ee9c`)*
- **Priority:** P0 | **Est.:** 2.5 hrs | **Target:** 24 Dec Morning
- **Objectives:** `predictions` + `over_settlements` tables (`20261225_0004`), `POST /api/matches/:id/predictions`, `GET /api/matches/:id/predictions/me`, `GET /api/matches/:id/leaderboard`, lock check under `FOR SHARE` match/innings locks, `UNIQUE(match_id, cycle_number, innings_number, over_number, user_id)` conflict mapping to `409 DUPLICATE_PREDICTION`, atomic settlement inside `record_delivery()` TX (`10`/`3`/`0`) with `ON CONFLICT DO NOTHING`, WS `prediction_scored` (11 fields, zero PII), and `PredictionsPanel` / `LeaderboardPanel` UI.
- **Dependencies:** Phases 3 & 5.
- **Status (2026-12-26):** Hardened (`3e6009f`: `submit_prediction()` 7→4 SQL round-trips, `get_leaderboard()` 3→2 SQL queries via `func.count().over()`, `PredictionsPanel` `limit=100`, single rollback), verified (`133/133` Pytest `0` warnings, Docker `api` rebuilt at `20261225_0004`, live desktop/mobile Browser E2E passed), and merged into `main` via PR #5 (`490ee9c`).
- **Acceptance Criteria:** 5 concurrent identical requests → 1 × `201`, 4 × `409`; predicting after 1st wide/no-ball of an over → `409 PREDICTION_LOCKED`; boundary scores (`5`, `6`, `10`, `11`) exact.
- **Relevant Tests:** `T-PRED-01` through `T-PRED-05` & live M4 Browser E2E *(Passed)*.
- **Risks:** Cold-pool 50-POST burst latency (`p95=1201.65 ms` post-opt, R-13) and remaining Low notes (R-14d/e deliberately retained).

### Phase 7 — Fan Chat, Rate Limiting & Moderation (10 pts) *(Implemented & Tested Locally — `feat/fan-chat-moderation`, PR Pending)*
- **Priority:** P0 | **Est.:** 2.5 hrs | **Target:** 24 Dec Midday
- **Objectives:** `chat_messages` table (`20261226_0005`), `POST /api/matches/:id/chat`, `GET /api/matches/:id/chat` (cursor pagination), sliding-window rate limiter (`5 / 10s` per `user_id+match_id` → `429` + `Retry-After`), Layer 1 deterministic normalization/rules + Layer 2 configurable Groq/Gemini LLM moderation adapter (`HTTP 422 CHAT_MODERATION_BLOCKED` on abuse, zero PII sent, fail-open/fail-closed configurable), persist approved only, WS `chat` broadcast post-commit, and live `ChatPanel` UI.
- **Dependencies:** Phases 2 & 5 (`httpx` moved to runtime deps for Docker `--no-dev`).
- **Status (2026-12-26):** Implemented & verified (`166/166` Pytest `0` warnings, Alembic `20261226_0005` round-trip, `krikbuzz-api` rebuilt healthy at `20261226_0005`, frontend `typecheck`/`lint`/`build` clean). Note: live LLM API keys are unset locally, so Layer 2 LLM calls are verified via `httpx.MockTransport` and runtime uses deterministic Layer 1 (`moderation_status="rule_passed"`).
- **Acceptance Criteria:** 6th msg in 10s returns `429` + `Retry-After`; abusive text returns `422` and is never persisted/broadcast; normal banter returns `201`.
- **Relevant Tests:** `T-CHAT-01` through `T-CHAT-04` *(Passed)*.
- **Risks:** Live LLM provider key not configured yet (tracked in R-10/R-11).

### Phase 8 — AI Layer: Commentary, Ask the Match & Guardrails (18 pts)
- **Priority:** P0 | **Est.:** 4 hrs | **Target:** 24 Dec Afternoon/Evening
- **Objectives:** `LLMProvider` adapter (`Groq` → `Gemini Flash-Lite` → `OpenRouter / CF AI` → `template_fallback`), circuit breaker + `ai_usage_logs` budget tracker + priority pool reservation, bounded `asyncio.Queue` commentary worker + `ai_commentary_cache` + `commentary` WS patch, 4-stage grounded `POST /api/matches/:id/ask` with Stage 4 numeric verifier & explicit refusal, **G2 `innings_summaries`**.
- **Dependencies:** Phases 3, 5, 7.
- **Expected Outputs:** Non-blocking commentary, hallucination-proof Q&A, G2 innings recaps.
- **Acceptance Criteria:** Killing LLM key never slows ball WS delivery; mocked hallucinated score (`999/0`) gets caught & replaced; unsupported questions return `refused: true`.
- **Relevant Tests:** `T-AI-01` through `T-AI-06`.
- **Risks:** Free-tier RPD exhaustion during live test — verify priority reserve & caching!

### Phase 9 — Frontend Integration & Responsive Accessible UI (Part of 15 pts)
- **Priority:** P0 | **Est.:** 6–8 hrs | **Target:** 25 Dec Full Day
- **Objectives:** Full React + Vite + TS + Tailwind UI (Match Centre, Live Dashboard, Commentary Feed, Scorecard, Over Momentum Chart, Predictions, Leaderboard, Chat, Ask AI, Login/Signup, Profile, Admin Console), TanStack Query + Zustand + `useMatchSocket` (dedupe, gap self-heal, backoff), loading/empty/error/reconnecting states, ARIA live regions, keyboard navigation, mobile bottom nav.
- **Dependencies:** Phases 5–8.
- **Expected Outputs:** Cohesive, fast, mobile-first match centre deployed to Cloudflare Pages.
- **Acceptance Criteria:** Clean at `360×800` and `1280×800`; zero critical axe errors; reconnect pill reflects live/replaying/offline accurately.
- **Relevant Tests:** `T-UI-01`, `T-UI-02`.
- **Risks:** Scope creep into decorative animations — prioritize crisp broadcast clarity over visual gimmicks!

### Phase 10 — PWA Offline, Web Push Wicket Alerts & Optional G1
- **Priority:** P1 (Bonus / Good-to-Have — **only after Phases 1–9 are green!**) | **Est.:** 3–4 hrs | **Target:** 25 Dec Late / 26 Dec Early
- **Order inside Phase 10:**
  1. **B1 Offline PWA** (`vite-plugin-pwa` `injectManifest`, Workbox 7.4.1, IndexedDB snapshot, honest Offline banner).
  2. **B2 Web Push Wicket Alerts** (`pywebpush` + VAPID, SSRF allowlist, auto-prune `404`/`410`, Profile toggle + iOS Home Screen instructions).
  3. **G1 Redis Pub/Sub Verification** (`RedisPubSubBroker` + Compose `--profile scale` with 2 API containers + Redis; prove ball on Instance 1 reaches client on Instance 2).
  4. **B3 Voice Ask** (*only if surplus time* — Web Speech API w/ graceful hide when unsupported).
- **Dependencies:** Phase 9.
- **Relevant Tests:** `T-PWA-01`, `T-PUSH-01`, `T-PUSH-02`, `T-WS-07`.
- **Risks:** Half-finished bonus hurting UX → cut any incomplete bonus feature before freeze!

### Phase 11 — Testing, 50-Client Load Verification & Final Production Hardening (15 pts)
- **Priority:** P0 | **Est.:** 3–4 hrs | **Target:** 26 Dec Morning/Afternoon
- **Objectives:** Run full `pytest` suite against real Postgres, Playwright E2E + offline test, execute **50-client WS load test against live public `wss://` link** (save raw latency report!), AI outage drill, daily `pg_dump` backup + restore test, external uptime monitor setup (monitor to 31 Jan 2027!), secret scan (`gitleaks` / manual).
- **Dependencies:** Phases 1–10.
- **Acceptance Criteria:** All core tests green; 50-client test records 0 drops, 0 dups, max < 1,000 ms; demo running cleanly in incognito mobile + desktop browsers.

### Phase 12 — Final Competition Submission & Walkthrough Preparation (50% of Final Score!)
- **Priority:** P0 | **Est.:** 2 hrs | **Target:** 26 Dec Evening (well before 11:59 PM IST!)
- **Objectives:** Polish root `README.md` (architecture summary, live URL, API contract, local run, demo credentials *without* committing real admin secret? Note: provide fan test signup flow, keep admin creds private or clearly note reviewer instructions if requested!), double-check repo visibility & live link in incognito, draft crisp **3-line summary**, submit before cutoff (**links lock on submit!**), rehearse 20-minute AI walkthrough using [14-ai-walkthrough-preparation.md](14-ai-walkthrough-preparation.md).
- **Acceptance Criteria:** Confirmation received from submission portal; live link uptime alert active until **31 Jan 2027**.

---

## 3. Cut-Line Rules (If Time Runs Short)

If behind schedule on 25 Dec evening, cut **strictly from bottom up**:
1. Cut B3 (Voice Ask) first.
2. Keep G1 (`RedisPubSubBroker`) coded/documented as optional profile without complex multi-node prod deploy if single OCI VM passes 50 WS clients comfortably.
3. Cut B2 (Web Push) only if B1 (Offline PWA) is already live & verified.
4. **NEVER cut** M1–M7 core requirements, `GET /api/health`, reconnect replay, Ask the Match grounding, chat `422` moderation + `429` rate limit, or the 50-client live verification test!
