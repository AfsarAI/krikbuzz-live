# 16 — Documentation Validation Report

| Metadata | Value |
|---|---|
| **Status** | Living Blueprint — Foundation, M1, M2 & M3 Merged (`main` @ `c191216`); M4 Implemented & Tested Locally (`feat/predictions-leaderboard`, PR pending) |
| **Last reviewed** | 2026-12-25 |
| **Scope** | Cross-document audit of `docs/README.md` + `docs/01` through `docs/15` (with M3 merge + M4 sync) |
| **Implementation Started?** | **YES** — Foundation (`8cc2704`), M1 (`1a21354`), M2 (`ae707c9`), M3 (`c191216`) merged; M4 on `feat/predictions-leaderboard` (`133/133` Pytest in `17.17s`, `0` warnings, Docker `api` at `20261225_0004`, desktop/mobile live Browser E2E passed, `m4_benchmark.py` recorded) |
| **Original Sources Modified?** | **NO** — `initial-doc/` untouched |

---

## 1. Completed Documentation Inventory

| File | Verified Complete? | Key Coverage |
|---|---|---|
| [README.md](README.md) | Yes | Index, dependencies, reading order, status table, research highlights |
| [01-requirements-analysis.md](01-requirements-analysis.md) | Yes | Official source audit, 26 vs 27 Dec conflict, M1–M7, G1–G2, B1–B3, FR/NFR, 12 ambiguities |
| [02-system-architecture.md](02-system-architecture.md) | Yes | Modular monolith, Mermaid diagrams, module boundaries, ball & Ask flows, trade-offs |
| [03-technology-stack-and-decisions.md](03-technology-stack-and-decisions.md) | Yes | Verified Dec 2026 comparisons, free-tier quotas, CVEs, official URLs |
| [04-database-design.md](04-database-design.md) | Yes | ER diagram, **11 normalized tables** (incl. M4 `over_settlements`), constraints, `cycle_number`, SQL queries, sizing, Alembic `0001`–`0004` |
| [05-api-specification.md](05-api-specification.md) | Yes | Required endpoints verbatim + additive extensions (M1–M4 implemented), schemas, status codes, errors |
| [06-websocket-and-realtime-design.md](06-websocket-and-realtime-design.md) | Yes | Race-free subscribe-buffer-replay-drain, FIFO chunk-drain, 11-field `prediction_scored`, heartbeats, Redis G1 |
| [07-ai-system-design.md](07-ai-system-design.md) | Yes | Quota math (28,800 vs 100 RPD), adapter chain, cache, 4-stage Ask grounding, moderation, G2 |
| [08-frontend-and-pwa-design.md](08-frontend-and-pwa-design.md) | Yes | Single React PWA, routes, Query/context, a11y, Workbox `injectManifest`, Web Push/iOS |
| [09-deployment-and-infrastructure.md](09-deployment-and-infrastructure.md) | Yes | 4 hosting architectures, ₹0 verification, DuckDNS + Caddy, Compose spec, backups, monitoring |
| [10-security-design.md](10-security-design.md) | Yes | Argon2id, PyJWT, RBAC, CORS, rate limits (eval-safe IP cap), SSRF allowlist, secrets |
| [11-testing-and-quality-assurance.md](11-testing-and-quality-assurance.md) | Yes | Evaluation-mapped test matrix (real M1–M4 results + `m4_benchmark.py` JSON, 0 fabricated claims), 50-WS plan |
| [12-development-roadmap.md](12-development-roadmap.md) | Yes | 12 phases + Completed/In-Progress/Deferred/Not-Started snapshot, dependencies, acceptance criteria, cut-line |
| [13-project-directory-structure.md](13-project-directory-structure.md) | Yes | Clean monorepo blueprint matching vertical domain slices |
| [14-ai-walkthrough-preparation.md](14-ai-walkthrough-preparation.md) | Yes | Deep answers to 3 official questions + follow-ups + 100k bottleneck chain |
| [15-architecture-decision-records.md](15-architecture-decision-records.md) | Yes | 12 ADRs + 10 unresolved decisions for owner approval |

---

## 2. Final Verification Checklist

- [x] Every mandatory requirement (`M1`–`M7`) covered and mapped to rubric points (100 core + 30 bonus capped at 100).
- [x] Required API contract preserved character-for-character (`/api/health`, `/api/auth/signup`, `/api/auth/login`, `/api/matches`, `/api/matches/:id/balls?since=`, `/ws?matchId=&since=`, `/predictions`, `/leaderboard`, `/chat`, `/ask`, `/simulate`).
- [x] Database schema supports every feature, loop safety (`cycle_number`), unique constraints, `over_settlements` idempotency marker (`20261225_0004`), and Ask/leaderboard SQL aggregations.
- [x] WebSocket replay-to-live transition race condition closed via `BUFFERING → DRAINING → LIVE` + FIFO chunk-drain + client dedupe + gap self-heal.
- [x] Cricket scoring separates legal balls vs wides/no-balls/byes/leg-byes and avoids float overs bugs.
- [x] Prediction locking (first delivery incl. `wide`/`no_ball`) and duplicate prevention enforced transactionally on server + DB (`FOR SHARE`, `23505`, `ON CONFLICT DO NOTHING`).
- [x] Ask the Match strictly grounded via deterministic SQL + Stage 4 numeric verifier + explicit refusal *(planned for M6)*.
- [x] AI commentary runs asynchronously via bounded `asyncio.Queue` and never blocks live feed *(planned for M6)*.
- [x] Chat enforces `5 / 10s` (`429`) and moderation (`422`) before persistence/broadcast *(planned for M5)*.
- [x] Deployment supports persistent WebSockets and 40-day persistence to **31 Jan 2027** (explicitly disqualifying Render Free PG 30d expiry, Vercel 300s WS cap, and naive 24/7 Neon Free 100 CU-h burn!).
- [x] Zero-cost assumptions verified against primary sources on **2026-12-22** with URLs and caveats.
- [x] PWA and Web Push (VAPID, iOS 16.4+ Home Screen PWA, APNs visible rule, SSRF allowlist) documented honestly.
- [x] Testing strategy maps directly to evaluation criteria with **zero fabricated results**.
- [x] Core implemented docs synced (**11 tables** incl. `over_settlements`, 1-indexed `over`, `cycle_number`, `pwdlib` + `PyJWT`, Groq Dec 22 limits, OCI A1 halved limits).
- [x] Official deadline discrepancy (`26 Dec` vs `27 Dec`) preserved and flagged.
- [x] `initial-doc/` untouched; verified implementation status separated cleanly (`Implemented` / `Tested` / `Passing` / `Not implemented` / `Not deployed`).

---

## 3. Unresolved Decisions & Assumptions Requiring Verification

### Decisions Needed from Owner
See full list of 10 items in [15-architecture-decision-records.md](15-architecture-decision-records.md#unresolved-decisions-requiring-owner-approval). Highest priority:
1. **Confirm submission deadline** in your logged-in India AI Open dashboard (`26 Dec` vs `27 Dec`).
2. **Confirm OCI card verification availability** (and pick Option A hybrid vs Option C single-VM Caddy).
3. **Confirm free LLM API keys** (`GROQ_API_KEY`, `GEMINI_API_KEY`, etc.) and check your exact org rate limits in Groq Console & Google AI Studio!
4. **Confirm M4 implemented defaults** (1-indexed `over_number`, cumulative default leaderboard with optional `?cycle=`, and historical `is_active=False` retention on leaderboard).

### Assumptions Requiring Live Verification
1. **Groq live caps on your account:** `console.groq.com/docs/rate-limits` cached snapshot (13 Dec) showed `30 RPM / 1K RPD`, while live API headers checked 22 Dec showed `10 RPM / 100 RPD`. Verify `console.groq.com/settings/limits` after creating your key.
2. **Oracle Cloud Always Free A1 capacity in your home region (Mumbai / Hyderabad):** May return "Out of host capacity" — AMD Micro (`1 GB RAM`) fallback tuning is ready in Doc `09`.
3. **Automated grader's exact JSON expectations** on `GET /api/matches` and `GET /api/matches/:id/leaderboard` (currently `{ "matches": [...] }` and `{ "leaderboard": [...] }` matching `{ "balls": [...] }`).
4. **Automated grader's `POST /api/matches/:id/ask` auth header** (planned to allow anonymous + authenticated with IP rate limiting so both work).
5. **Automated grader's `POST /api/matches/:id/simulate` body** (implemented optional, defaulting to `{"action": "step"}`).

---

## 4. Risk Register & Verified Remediations

### 4.1 M3 High/Medium Review Fixes — **Fixed & Verified** (Merged PR #4 `c191216`)

| Commit | Summary | Status |
|---|---|---|
| `7f50aea` | Serialized `reset_cycle`/`step` locks, pre-validated simulator `outcome` payloads, added `--forwarded-allow-ips` configuration, and audit logging | **Fixed & Verified** |
| `a8e4eda` | Bounded FIFO chunk-drain replay buffers (`BUFFERING`), eliminated WS per-IP cap race, and replaced `TestClient` with real `uvicorn` + `websockets` (0 warnings) | **Fixed & Verified** |
| `5012c99` | Tracked contiguous replay cursor, aborted stale REST fetches via `AbortController`, and gated live invalidations in `MatchCentrePage.tsx` | **Fixed & Verified** |
| `8ab3763` | Clarified MCC Law 21 `no_ball` accounting, single-instance `InMemoryBroker` (`--workers 1`) constraint, and `FORWARDED_ALLOW_IPS` in docs `04`/`05`/`06`/`09` | **Fixed & Verified** |

*(Also fixed & verified during M4 pre-merge review: both frontend Medium findings from `#33` — keying `selectedPick`/`submitError` by `targetKey` in `PredictionsPanel.tsx` and guarding `MAX_OFFSET = 1000` in `LeaderboardPanel.tsx`.)*

### 4.2 Active Risk Register (All 12 Areas + M4 Findings)

| Risk ID | Description | Severity | Likelihood | Impact | Mitigation | Status | Owner / Workstream | Target Milestone |
|---|---|---|---|---|---|---|---|---|
| **R-01** | **Redis Pub/Sub & multi-instance fan-out (`G1`):** Only `InMemoryBroker` is implemented; `REDIS_URL` is unused and logs a warning. Running `--workers > 1` or 2+ containers breaks WS fan-out and per-process rate limits. | Medium | High if misconfigured | High | Enforce single-instance `--workers 1` in `entrypoint.sh` for Round 2; implement `RedisPubSubBroker` + Redis Lua rate limiter behind `--profile scale` only after M4–M6 + public deploy. | Open (Mitigated by `--workers 1` guard) | Backend / Infra (`G1`) | Post-Launch / G1 |
| **R-02** | **Public HTTPS/WSS deployment & Caddy reverse proxy:** Local Docker Compose only (`Not deployed`); OCI VM, DuckDNS, Caddy TLS/WSS, and `FORWARDED_ALLOW_IPS` proxy config are not provisioned yet. Mandatory items only count on the live public link. | **Critical** | High | **Critical** | Provision OCI VM (with AMD Micro 1 GB fallback if A1 out of capacity), DuckDNS subdomain, Caddy 2 TLS/WSS with explicit `FORWARDED_ALLOW_IPS`, and Cloudflare Pages immediately. Avoid 30-day expiring DBs & sleeping tiers. | Open — Blocker | Infra / Release | Pre-Submission (Urgent) |
| **R-03** | **Production env vars & secret management:** Risk of weak/reused `JWT_SECRET`, committing `.env`/LLM/VAPID keys, or leaking `?token=` in proxy access logs. | High | Medium | High | Prod fail-fast `JWT_SECRET` guard already live; generate CSPRNG secret (`openssl rand -hex 32`), configure Caddy `token=` query-string redaction, store API keys in host env only, and run `gitleaks` / history scan pre-submission. | Partially Mitigated (Prod config & scan pending) | Security / Infra | Pre-Submission |
| **R-04** | **GitHub Actions CI:** No CI workflow runs `ruff`, `pytest`, Alembic round-trip, or frontend `typecheck`/`lint`/`build` on PRs; checks run locally only. | Medium | Medium | Medium | Add minimal `.github/workflows/ci.yml` with PG 16 service, `ruff check/format`, migration round-trip, `pytest`, and `npm run typecheck && lint && build`. | Open | DevOps / Engineering | M5 / Pre-Submission |
| **R-05** | **Automated Playwright browser E2E CI:** M3 passed manual/scripted local browser checks (`390×844` / `1280×800`), but automated Playwright CI is not wired up (risking regressions like M3's `null.score` bug or mobile overflow). | Medium | Medium | Medium | Add Playwright E2E spec covering `390×844` & `1280×800`, WS reconnect, Predict/Board, Chat, Ask, and offline state; wire into CI. | Open | Frontend / QA | M5–M6 / Phase 11 |
| **R-06** | **Structured logging, health/readiness, observability & uptime alerting:** JSON logs + `X-Request-ID` + `/api/health/ready` exist, but there is no external 5-min uptime monitor, simulator-staleness alert, or log-rotation check covering the 40-day window to `31 Jan 2027`. | High | Medium | High | Set free external uptime monitor on `/api/health/ready`, enforce Docker log rotation (`max-size: 10m`, `max-file: 3`), add `/api/admin/metrics` (WS/AI/sim lag), and check OCI 7-day idle-reclamation policy. | Partially Mitigated (External alerts pending) | Infra / Ops | Deploy / Phase 11 |
| **R-07** | **Database backup, retention & recovery drill:** No automated `pg_dump` cron or restore drill exists yet. At 1 ball/3s (`~28.8k` rows/day), `demo` produces `~460–630 MB` over 40 days. | Medium | Low–Medium | High | Daily `cron` `pg_dump -Fc` (7-day retention + optional off-VM upload), execute 1 real restore drill pre-submission, and add delivery pruning preserving `current_cycle`/`current_seq` if storage `< 2 GB` (`over_settlements.trigger_seq` has no FK to `deliveries`). | Open | Infra / DB | Deploy / Phase 11 |
| **R-08** | **PWA offline behavior (`B1`):** Not implemented yet; offline reload degrades to a browser error page and bonus points remain unrealized. | Low | Low | Low–Medium | Implement `vite-plugin-pwa` (`injectManifest`, Workbox) + IndexedDB snapshot + honest `"Offline — last updated"` banner **only after M4–M6 are live**. | Deferred | Frontend (`B1`) | Phase 10 (Bonus) |
| **R-09** | **Web Push notifications & SSRF allowlist (`B2`):** Not implemented yet (`push_subscriptions` table planned). Unvalidated endpoint URLs pose SSRF risk; iOS 16.4+ requires Home Screen PWA. | Low (Med security if built) | Low | Medium | Build only after `B1`; require auth, strict HTTPS + push-relay domain allowlist, disable HTTP redirects, auto-deactivate on `404`/`410`, keep `VAPID_PRIVATE_KEY` server-only. | Deferred | Backend / Frontend (`B2`) | Phase 10 (Bonus) |
| **R-10** | **M5 fan chat (`10` core pts):** Not implemented yet. Risks include wrong rate-limit window (must be `5 / 10s`), returning `400` instead of `422` on abuse, broadcasting unmoderated text, or false positives on cricket banter. | High | Medium | High | Implement `5 / 10s` sliding window per `(user_id, match_id)` counting all non-empty attempts (`429` + `Retry-After`) before Layer 1 deterministic + Layer 2 LLM moderation (`422`), never persisting/broadcasting rejected text; include banter allowlist tests (`T-CHAT-04`). | Open — Core Gap | Backend / Frontend (`M5`) | M5 (Phase 7) |
| **R-11** | **M6 AI commentary, grounded Ask & free-tier quota exhaustion (`18` core pts):** Not implemented yet. `28,800` balls/day dwarfs Groq's ~100 RPD cap; risks include stalling the live feed or hallucinating match stats. | **Critical** | High if uncached | **Critical** | Async bounded `asyncio.Queue` commentary worker + `ai_commentary_cache` + grounded templates; provider chain (`Groq → Gemini → OpenRouter/CF → template`); 4-stage Ask SQL grounding + Stage 4 numeric verifier + explicit refusal; verify live keys/quotas before coding. | Open — Core Gap | AI / Backend (`M6`) | M6 (Phase 8) |
| **R-12** | **Public `wss://` 50-client load testing:** Loopback Docker Compose passed (`p50=21.62 ms`, `p95=27.69 ms`, `max=29.71 ms`, `0` drops/dups), but WAN/TLS RTT, Caddy buffering, NAT idle drops, and real server CPU/RAM contention are untested. | **Critical** | Medium | **Critical** | Re-run `backend/scripts/ws_load_test.py` (50 clients + 10 mid-run disconnects + active prediction settlement) against the public `wss://` URL immediately after deploy and commit raw latency report (`p95 < 500 ms`, `max < 1,000 ms`, `0` drops/dups). | Open — Blocked by R-02 | QA / Infra | Deploy / Phase 11 |
| **R-13** | **Cold-pool burst latency on 50 concurrent prediction POSTs:** `scripts/m4_benchmark.py` recorded `50/50` `201` with `0` errors, but `concurrent_submissions_50` hit `p95 = 1286.24 ms` (vs `#5`'s aspirational `150 ms` target) when ramping PostgreSQL pool cold from `0 → 50` after `dispose()` on a single process. | Low–Medium | Medium (on burst/cold start) | Low–Medium | Re-measure `m4_benchmark.py` with a warmed connection pool and pre-warm DB pool on startup if burst latency remains elevated; note `ws_prediction_scored_50` (`p95=62.22 ms`) and settlement (`42.42 ms` DB) are fast. | Open — Monitoring | Backend / QA (`M4`) | Phase 11 |
| **R-14** | **M4 Low review follow-ups (`#33`):** (a) `get_leaderboard()` runs `COUNT(DISTINCT)` and `GROUP BY` in 2 separate `READ COMMITTED` queries (momentary `total_ranked` skew under concurrent settlement; `3` SQL queries total); (b) harmless duplicate `await session.rollback()` on `23505` in `submit_prediction()`; (c) `PredictionsPanel.tsx` reads top `limit=50` history rows for current-over lookup (server still enforces `409`); (d) disabled users (`is_active=False`) retain historical scored rows on public leaderboard (zero PII); (e) API caps leaderboard pagination at `offset <= 1000` (UI now guards `MAX_OFFSET = 1000` with notice). | Low | Low | Low | Optional polish: use `func.count().over()` in single `GROUP BY` query, remove redundant inner rollback, confirm product preference on disabled-user historical retention, and fetch current-over prediction separately if users exceed 50 predictions/match. | Accepted / Low Backlog | Backend / Frontend (`M4`) | Post-M4 Polish |

---

## 5. Recommended Next Step

After opening and merging `feat/predictions-leaderboard` (M4 `133/133` gate, Docker `api` at `20261225_0004`, and desktop/mobile live Browser E2E passed):
1. Implement **M5 — Fan Chat, `5 / 10s` Rate Limiting (`429`), and 2-Layer Moderation (`422`)**.
2. Implement **M6 — Async AI Commentary Worker, `ai_commentary_cache`, Grounded *Ask the Match*, and G2 Innings Summary**.
3. **In parallel (highest critical-path risk — R-02/R-12):** Provision public cloud hosting (OCI VM + Caddy + Cloudflare Pages), configure secrets & backups/alerts (R-03/R-06/R-07), and re-run `backend/scripts/ws_load_test.py` against the public `wss://` URL.
