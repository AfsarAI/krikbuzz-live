# 16 — Documentation Validation Report

| Metadata | Value |
|---|---|
| **Status** | Living Blueprint — Foundation through M5 Merged (`main` @ `6d9836d`); M6 AI Commentary, Grounded Ask & G2 Summary Verified Locally (`feat/ai-commentary-ask-match`, PR #7 pending) |
| **Last reviewed** | 2026-12-26 |
| **Scope** | Cross-document audit of `docs/README.md` + `docs/01` through `docs/15` (with M5 merge, M6 AI + G2, and deployment runbook) |
| **Implementation Started?** | **YES** — Foundation (`8cc2704`), M1 (`1a21354`), M2 (`ae707c9`), M3 (`c191216`), M4 (`490ee9c`), M5 (`6d9836d`, CI `51963054168`) merged; M6 on `feat/ai-commentary-ask-match` (`201/201` Pytest in `25.48s`, `0` warnings, Docker `api` at `20261226_0006`, post-M6 50-WS loopback `max 48.65 ms`, live Browser E2E + live G2 summary passed); **Public deployment & live LLM keys blocked on owner credentials** |
| **Original Sources Modified?** | **NO** — `initial-doc/` untouched |

---

## 1. Completed Documentation Inventory

| File | Verified Complete? | Key Coverage |
|---|---|---|
| [README.md](README.md) | Yes | Index, dependencies, reading order, status table, research highlights |
| [01-requirements-analysis.md](01-requirements-analysis.md) | Yes | Official source audit, 26 vs 27 Dec conflict, M1–M7, G1–G2, B1–B3, FR/NFR, 12 ambiguities |
| [02-system-architecture.md](02-system-architecture.md) | Yes | Modular monolith, Mermaid diagrams, module boundaries, ball & Ask flows, trade-offs |
| [03-technology-stack-and-decisions.md](03-technology-stack-and-decisions.md) | Yes | Verified Dec 2026 comparisons, free-tier quotas, CVEs, official URLs |
| [04-database-design.md](04-database-design.md) | Yes | ER diagram, **11 normalized tables** (`10 of 11` implemented incl. `ai_commentary_cache`, `innings_summaries`, `ai_usage_logs`), Alembic `0001`–`0006` |
| [05-api-specification.md](05-api-specification.md) | Yes | Required endpoints verbatim + additive extensions (M1–M6 & G2 implemented), schemas, status codes, errors |
| [06-websocket-and-realtime-design.md](06-websocket-and-realtime-design.md) | Yes | Race-free replay-drain, `prediction_scored`, `chat`, `commentary`, `innings_summary`, heartbeats, Redis G1 |
| [07-ai-system-design.md](07-ai-system-design.md) | Yes | Quota math (28,800 vs 100 RPD), adapter chain, cache, 4-stage Ask grounding, moderation, G2 |
| [08-frontend-and-pwa-design.md](08-frontend-and-pwa-design.md) | Yes | Single React PWA, routes, Query/context, a11y, Workbox `injectManifest`, Web Push/iOS |
| [09-deployment-and-infrastructure.md](09-deployment-and-infrastructure.md) | Yes | 4 hosting architectures, ₹0 verification, DuckDNS + Caddy, `docker-compose.prod.yml`, §8 deploy/rollback runbook |
| [10-security-design.md](10-security-design.md) | Yes | Argon2id, PyJWT, RBAC, CORS, rate limits (eval-safe IP cap), SSRF allowlist, secrets |
| [11-testing-and-quality-assurance.md](11-testing-and-quality-assurance.md) | Yes | Evaluation-mapped test matrix (real M1–M6 results, M4 benchmarks, post-M6 50-WS loopback, live G2 & backup drill) |
| [12-development-roadmap.md](12-development-roadmap.md) | Yes | 12 phases + Completed/In-Progress/Deferred/Blocked snapshot, dependencies, acceptance criteria, cut-line |
| [13-project-directory-structure.md](13-project-directory-structure.md) | Yes | Clean monorepo blueprint matching vertical domain slices |
| [14-ai-walkthrough-preparation.md](14-ai-walkthrough-preparation.md) | Yes | Deep answers to 3 official questions + follow-ups + 100k bottleneck chain |
| [15-architecture-decision-records.md](15-architecture-decision-records.md) | Yes | 12 ADRs + 10 unresolved decisions for owner approval |

---

## 2. Final Verification Checklist

- [x] Every mandatory requirement (`M1`–`M7`) covered and mapped to rubric points (100 core + 30 bonus capped at 100).
- [x] Required API contract preserved character-for-character (`/api/health`, `/api/auth/signup`, `/api/auth/login`, `/api/matches`, `/api/matches/:id/balls?since=`, `/ws?matchId=&since=`, `/predictions`, `/leaderboard`, `/chat`, `/ask`, `/simulate`).
- [x] Database schema supports every feature, loop safety (`cycle_number`), unique constraints, `over_settlements` (`20261225_0004`), `chat_messages` (`20261226_0005`), and M6/G2 AI tables (`20261226_0006`).
- [x] WebSocket replay-to-live transition race condition closed via `BUFFERING → DRAINING → LIVE` + FIFO chunk-drain + client dedupe + gap self-heal.
- [x] Cricket scoring separates legal balls vs wides/no-balls/byes/leg-byes and avoids float overs bugs.
- [x] Prediction locking (first delivery incl. `wide`/`no_ball`) and duplicate prevention enforced transactionally on server + DB (`FOR SHARE`, `23505`, `ON CONFLICT DO NOTHING`).
- [x] Ask the Match strictly grounded via deterministic SQL + Stage 4 numeric verifier + explicit refusal *(implemented locally in M6; live LLM key test pending)*.
- [x] AI commentary runs asynchronously via bounded `asyncio.Queue` and never blocks live feed *(implemented locally in M6; 50-WS loopback `max 48.65 ms`)*.
- [x] Chat enforces `5 / 10s` (`429` + `Retry-After`) and 2-layer moderation (`422`) before persistence/broadcast *(merged in M5 `6d9836d`; live LLM key test pending)*.
- [x] Deployment supports persistent WebSockets and 40-day persistence to **31 Jan 2027** (explicitly disqualifying Render Free PG 30d expiry, Vercel 300s WS cap, and naive 24/7 Neon Free 100 CU-h burn!).
- [x] Zero-cost assumptions verified against primary sources on **2026-12-22** with URLs and caveats.
- [x] PWA and Web Push (VAPID, iOS 16.4+ Home Screen PWA, APNs visible rule, SSRF allowlist) documented honestly.
- [x] Testing strategy maps directly to evaluation criteria with **zero fabricated results**.
- [x] Core implemented docs synced (**10 of 11 tables** live through `20261226_0006`, 1-indexed `over`, `cycle_number`, `pwdlib` + `PyJWT`, Groq Dec 22 limits, OCI A1 halved limits).
- [x] Official deadline discrepancy (`26 Dec` vs `27 Dec`) preserved and flagged.
- [x] `initial-doc/` untouched; verified implementation status separated cleanly (`Completed & Verified` / `Implemented, Not Deployed` / `Partially Implemented` / `Planned` / `Blocked`).

---

## 3. Unresolved Decisions & Assumptions Requiring Verification

### Decisions Needed from Owner
See full list of 10 items in [15-architecture-decision-records.md](15-architecture-decision-records.md#unresolved-decisions-requiring-owner-approval). Highest priority:
1. **Confirm submission deadline** in your logged-in India AI Open dashboard (`26 Dec` vs `27 Dec`).
2. **Provision OCI VM / DNS / Cloudflare Pages** and execute [09-deployment-and-infrastructure.md §8](09-deployment-and-infrastructure.md).
3. **Supply free LLM API keys** (`GROQ_API_KEY`, `GEMINI_API_KEY`, optional `OPENROUTER_API_KEY`) to verify live M5 Layer 2 moderation & M6 live LLM phrasing.
4. **Confirm M4/M5 implemented defaults** (1-indexed `over_number`, cumulative default leaderboard with optional `?cycle=`, historical `is_active=False` retention, and `CHAT_MODERATION_FAIL_CLOSED` outage mode).

### Assumptions Requiring Live Verification
1. **Groq live caps on your account:** `console.groq.com/docs/rate-limits` cached snapshot (13 Dec) showed `30 RPM / 1K RPD`, while live API headers checked 22 Dec showed `10 RPM / 100 RPD`. Verify `console.groq.com/settings/limits` after creating your key.
2. **Oracle Cloud Always Free A1 capacity in your home region (Mumbai / Hyderabad):** May return "Out of host capacity" — AMD Micro (`1 GB RAM`) fallback tuning is ready in Doc `09`.
3. **Automated grader's exact JSON expectations** on `GET /api/matches` and `GET /api/matches/:id/leaderboard` (currently `{ "matches": [...] }` and `{ "leaderboard": [...] }` matching `{ "balls": [...] }`).
4. **Automated grader's `POST /api/matches/:id/ask` auth header** (implemented allowing anonymous + authenticated with IP/user rate limiting).
5. **Automated grader's `POST /api/matches/:id/simulate` body** (implemented optional, defaulting to `{"action": "step"}`).

---

## 4. Risk Register & Verified Remediations

### 4.1 M3, M4 & M5 Review Fixes — **Fixed & Verified** (Merged PR #4 `c191216`, PR #5 `490ee9c`, PR #6 `6d9836d`)

| Commit | Summary | Status |
|---|---|---|
| `7f50aea` | Serialized `reset_cycle`/`step` locks, pre-validated simulator `outcome` payloads, added `--forwarded-allow-ips` configuration, and audit logging | **Fixed & Verified** |
| `a8e4eda` | Bounded FIFO chunk-drain replay buffers (`BUFFERING`), eliminated WS per-IP cap race, and replaced `TestClient` with real `uvicorn` + `websockets` (0 warnings) | **Fixed & Verified** |
| `5012c99` | Tracked contiguous replay cursor, aborted stale REST fetches via `AbortController`, and gated live invalidations in `MatchCentrePage.tsx` | **Fixed & Verified** |
| `8ab3763` | Clarified MCC Law 21 `no_ball` accounting, single-instance `InMemoryBroker` (`--workers 1`) constraint, and `FORWARDED_ALLOW_IPS` in docs `04`/`05`/`06`/`09` | **Fixed & Verified** |
| `3e6009f` | Consolidated M4 `submit_prediction()` (`7 → 4` SQL round-trips, `INSERT ... RETURNING`, single rollback) and `get_leaderboard()` (`3 → 2` via `func.count().over()`), bumped `PredictionsPanel` `limit` `50 → 100`, added out-of-range `offset` test (**R-14a/b/c**) | **Fixed & Verified (Merged PR #5 `490ee9c`)** |
| `d402d1d` | Added Cyrillic/Greek homoglyph folding in `moderation.py`, expanded LLM timeout/`429`/`503`/connect-error/invalid-shape tests across fail-open & fail-closed modes, clarified URL-safe `POSTGRES_PASSWORD` & outage policy | **Fixed & Verified (Merged PR #6 `6d9836d`, CI `51963054168`)** |

### 4.2 Active Risk Register

| Risk ID | Description | Severity | Likelihood | Impact | Mitigation | Status | Owner / Workstream | Target Milestone |
|---|---|---|---|---|---|---|---|---|
| **R-01** | **Redis Pub/Sub & multi-instance fan-out (`G1`):** Only `InMemoryBroker` is implemented; `REDIS_URL` is unused and logs a warning. Running `--workers > 1` or 2+ containers breaks WS fan-out and per-process rate limits. | Medium | High if misconfigured | High | Enforce single-instance `--workers 1` in `entrypoint.sh` and `REDIS_URL: ""` in `docker-compose.prod.yml`; implement `RedisPubSubBroker` + Redis Lua rate limiter behind `--profile scale` only after public deploy. | Open (Mitigated by `--workers 1` guard) | Backend / Infra (`G1`) | Post-Launch / G1 |
| **R-02** | **Public HTTPS/WSS deployment & Caddy reverse proxy:** Production configs (`deploy/Caddyfile`, `docker-compose.prod.yml`, `.env.prod.example`) and runbook (`docs/09 §8`) are validated locally (`PROD_COMPOSE_M6_OK`), but **no cloud VM, DNS domain, or credentials exist in this environment**. Mandatory items only count on the live public link. | **Critical** | High | **Critical** | Provision OCI VM (or AMD Micro 1 GB fallback), DuckDNS subdomain, Cloudflare Pages, and `.env.prod` secrets immediately; run live smoke + WS checks. | **Blocked — Missing Cloud Credentials** (Runbook & Configs Ready) | Owner / Infra | Pre-Submission (Urgent) |
| **R-03** | **Production env vars & secret management:** Risk of weak/reused `JWT_SECRET`, non-URL-safe `POSTGRES_PASSWORD`, committing `.env`/LLM/VAPID keys, or leaking `?token=` in proxy access logs. | High | Medium | High | Prod fail-fast `JWT_SECRET` + `docker-compose.prod.yml` `:?` required vars, URL-safe hex guidance, Caddy `token=` query-string log redaction, and secret hygiene job in `.github/workflows/ci.yml` verified green. | **Partially Mitigated** (Configs + CI green; prod secrets await deploy) | Security / Infra | Deploy / Pre-Submission |
| **R-04** | **GitHub Actions CI:** Workflow `.github/workflows/ci.yml` covers PG 16 service, `ruff check/format`, Alembic `0006 → 0005 → 0006` + `check`, `pytest -v`, frontend `typecheck`/`lint`/`build`, shell syntax, prod Compose check, and secret hygiene. Green on PR #6 (`51897857982`, `51963054168`). | Medium | Low | Medium | Keep CI green on PR #7 and add Playwright E2E job under R-05. | **Mitigated (Verified Green on PR #6)** | DevOps / Engineering | Closed / Ongoing |
| **R-05** | **Automated Playwright browser E2E CI:** M3, M4, M5, and M6 passed live interactive browser E2E (`390×844` / `1280×800`), but automated Playwright CI is not wired up. | Medium | Medium | Medium | Add Playwright E2E spec covering `390×844` & `1280×800`, WS reconnect, Predict/Board, Chat (`422` & `429`), Ask AI, and offline state; wire into `.github/workflows/ci.yml`. | Open | Frontend / QA | Post-Deploy / Phase 11 |
| **R-06** | **Structured logging, health/readiness, observability & uptime alerting:** JSON logs + `X-Request-ID` + `/api/health/ready` + Docker log rotation (`10m × 3` in `docker-compose.prod.yml`) exist, but there is no external 5-min uptime monitor or simulator-staleness alert covering the 40-day window to `31 Jan 2027`. | High | Medium | High | Configure free external uptime monitor on `/api/health/ready` post-deploy, add `/api/admin/metrics` (WS/AI/sim lag), and check OCI 7-day idle-reclamation policy. | Partially Mitigated (Log rotation ready; external alerts await deploy) | Infra / Ops | Deploy / Phase 11 |
| **R-07** | **Database backup, retention & recovery drill:** `backend/scripts/backup_db.sh` and `restore_db.sh` are implemented and verified with a live drill (`142,868 B` dump from live `demo`, `6` M4 domain tables + `alembic_version` restored into `krikbuzz_restore_verify`, dropped cleanly). Scheduled daily cron + off-VM upload still await the prod VM. | Medium | Low | High | Install daily `cron` on prod VM (`docs/09 §8.3`) and keep 7-day retention + off-VM copy. | **Partially Mitigated (Scripts + Drill Verified; Prod Cron Pending)** | Infra / DB | Deploy / Phase 11 |
| **R-08** | **PWA offline behavior (`B1`):** Not implemented yet; offline reload degrades to a browser error page and bonus points remain unrealized. | Low | Low | Low–Medium | Implement `vite-plugin-pwa` (`injectManifest`, Workbox) + IndexedDB snapshot + honest `"Offline — last updated"` banner **only after public deploy is live**. | Deferred | Frontend (`B1`) | Phase 10 (Bonus) |
| **R-09** | **Web Push notifications & SSRF allowlist (`B2`):** Not implemented yet (`push_subscriptions` table deferred). Unvalidated endpoint URLs pose SSRF risk; iOS 16.4+ requires Home Screen PWA. | Low (Med security if built) | Low | Medium | Build only after `B1`; require auth, strict HTTPS + push-relay domain allowlist, disable HTTP redirects, auto-deactivate on `404`/`410`, keep `VAPID_PRIVATE_KEY` server-only. | Deferred | Backend / Frontend (`B2`) | Phase 10 (Bonus) |
| **R-10** | **M5 fan chat (`10` core pts) & live LLM moderation key:** Merged in PR #6 (`6d9836d`). Core chat + homoglyph folding + timeout/`429`/`503`/connect-error/invalid-response tests verified. Remaining gap: **no live `GROQ_API_KEY` / `GEMINI_API_KEY` in VM** — Layer 2 verified via `httpx.MockTransport` only. `CHAT_MODERATION_FAIL_CLOSED` defaults to `false` to preserve free-tier demo uptime (Layer 1 stays active). | Low–Medium | Low | Medium | Supply `GROQ_API_KEY` or `GEMINI_API_KEY` and run live moderation check before submission; set `CHAT_MODERATION_FAIL_CLOSED=true` if strict blocking preferred over uptime. | **Partially Mitigated (Merged; Live LLM Key Pending)** | Backend / Owner (`M5`) | Deploy |
| **R-11** | **M6 AI commentary, grounded Ask, G2 summary & live LLM keys (`18` core pts):** Core M6 + G2 implemented & tested locally (`201/201` Pytest, `LLMOrchestrator` w/ circuit breakers, bounded `AIWorker`, `ai_commentary_cache`, 4-stage Ask verifier, idempotent `innings_summaries`, live G2 summary auto-generated on Cycle 25 Inn 1, live E2E). Remaining gap: **no live LLM API key in VM** — external LLM phrasing verified via `httpx.MockTransport` only; runtime uses grounded `template_fallback`. | Low–Medium | Low | Medium | Supply `GROQ_API_KEY` / `GEMINI_API_KEY` / `OPENROUTER_API_KEY` in `.env.prod` and smoke-test live `source: "llm"` responses (checking quota caps in console). | **Partially Mitigated (Core + G2 Verified; Live LLM Key Pending)** | AI / Owner (`M6`) | Deploy |
| **R-12** | **Public `wss://` 50-client load testing:** Loopback post-M6 passed (`50/50`, `p50=29.76 ms`, `p95=48.27 ms`, `max=48.65 ms`, `0` drops/dups), but WAN/TLS RTT, Caddy buffering, NAT idle drops, and real server CPU/RAM contention are untested. | **Critical** | Medium | **Critical** | Re-run `backend/scripts/ws_load_test.py` (50 clients + 10 mid-run disconnects) against the public `wss://` URL immediately after deploy and commit raw latency report. | **Blocked by R-02** | QA / Infra | Deploy / Phase 11 |
| **R-13** | **Single-process burst latency on 50 concurrent prediction POSTs:** After `3e6009f` (`7 → 4` SQL round-trips), cold-pool `0 → 50` burst improved from `p95=1286.24 ms` → **`1201.65 ms`** (`50/50` `201`, `0` errors); `leaderboard_query` improved `p95=75.47 ms` → **`67.69 ms`** (`2` SQL queries). Floor driven by single-process event loop + overflow churn + `pool_pre_ping`. | Low–Medium | Medium (at ≥ 50 simultaneous POSTs) | Low–Medium | Tune `DB_POOL_SIZE`/`DB_MAX_OVERFLOW` to match VM CPU/PG `max_connections`, or scale horizontally with Redis (`R-01`) when load warrants. | **Partially Mitigated (`3e6009f` SQL Cut & Root-Caused)** | Backend / QA (`M4`) | Phase 11 |
| **R-14** | **M4 Low review follow-ups (`#33`):** (a) atomic `func.count().over()` — **Fixed (`3e6009f`)**; (b) duplicate inner `rollback()` removed — **Fixed (`3e6009f`)**; (c) `PredictionsPanel.tsx` `limit` raised `50 → 100` — **Fixed (`3e6009f`)**; (d) disabled users retain historical scored rows (zero PII) — **Retained deliberately**; (e) `offset <= 1000` cap with UI guard — **Retained deliberately**. | Low | Low | Low | Items (a)–(c) closed; (d) and (e) retained intentionally. | **Partially Closed (`a/b/c` Fixed; `d/e` Retained)** | Backend / Frontend (`M4`) | Closed / Post-Launch |

---

## 5. Recommended Next Step

After opening **PR #7** for `feat/ai-commentary-ask-match` (leave open for review):
1. **Unblock R-02 / R-12 immediately (only remaining Critical blockers):** Follow [09-deployment-and-infrastructure.md §8](09-deployment-and-infrastructure.md) to provision VM + DNS + Cloudflare Pages + `.env.prod` secrets + LLM keys, deploy `docker-compose.prod.yml`, verify HTTPS/WSS + live `source: "llm"` responses (`R-10`/`R-11`), install daily `backup_db.sh` cron (`R-07`), and run the public 50-client `wss://` benchmark.
2. **If submission time remains:** Add automated Playwright E2E CI (`R-05`) and bonus `B1` offline PWA scoreboard (`R-08`).
