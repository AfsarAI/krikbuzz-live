# 16 — Documentation Validation Report

| Metadata | Value |
|---|---|
| **Status** | Living Blueprint — Foundation through M4 Merged (`main` @ `490ee9c`); M5 Fan Chat, CI, Ops Configs & Backup Drill Verified Locally (`feat/fan-chat-moderation`, PR pending) |
| **Last reviewed** | 2026-12-26 |
| **Scope** | Cross-document audit of `docs/README.md` + `docs/01` through `docs/15` (with M4 merge, M4 perf hardening, M5 fan chat, CI & ops sync) |
| **Implementation Started?** | **YES** — Foundation (`8cc2704`), M1 (`1a21354`), M2 (`ae707c9`), M3 (`c191216`), M4 (`490ee9c`) merged; M5 on `feat/fan-chat-moderation` (`166/166` Pytest in `19.43s`, `0` warnings, Docker `api` at `20261226_0005`, live Browser E2E + `6-in-2s` `429` check + backup/restore drill passed); **Public deployment blocked on cloud credentials** |
| **Original Sources Modified?** | **NO** — `initial-doc/` untouched |

---

## 1. Completed Documentation Inventory

| File | Verified Complete? | Key Coverage |
|---|---|---|
| [README.md](README.md) | Yes | Index, dependencies, reading order, status table, research highlights |
| [01-requirements-analysis.md](01-requirements-analysis.md) | Yes | Official source audit, 26 vs 27 Dec conflict, M1–M7, G1–G2, B1–B3, FR/NFR, 12 ambiguities |
| [02-system-architecture.md](02-system-architecture.md) | Yes | Modular monolith, Mermaid diagrams, module boundaries, ball & Ask flows, trade-offs |
| [03-technology-stack-and-decisions.md](03-technology-stack-and-decisions.md) | Yes | Verified Dec 2026 comparisons, free-tier quotas, CVEs, official URLs |
| [04-database-design.md](04-database-design.md) | Yes | ER diagram, **11 normalized tables** (`7 of 11` implemented incl. `chat_messages`), constraints, `cycle_number`, Alembic `0001`–`0005` |
| [05-api-specification.md](05-api-specification.md) | Yes | Required endpoints verbatim + additive extensions (M1–M5 implemented), schemas, status codes, errors |
| [06-websocket-and-realtime-design.md](06-websocket-and-realtime-design.md) | Yes | Race-free subscribe-buffer-replay-drain, FIFO chunk-drain, `prediction_scored`, `chat`, heartbeats, Redis G1 |
| [07-ai-system-design.md](07-ai-system-design.md) | Yes | Quota math (28,800 vs 100 RPD), adapter chain, cache, 4-stage Ask grounding, moderation, G2 |
| [08-frontend-and-pwa-design.md](08-frontend-and-pwa-design.md) | Yes | Single React PWA, routes, Query/context, a11y, Workbox `injectManifest`, Web Push/iOS |
| [09-deployment-and-infrastructure.md](09-deployment-and-infrastructure.md) | Yes | 4 hosting architectures, ₹0 verification, DuckDNS + Caddy, Compose spec (`docker-compose.prod.yml`), backups, monitoring |
| [10-security-design.md](10-security-design.md) | Yes | Argon2id, PyJWT, RBAC, CORS, rate limits (eval-safe IP cap), SSRF allowlist, secrets |
| [11-testing-and-quality-assurance.md](11-testing-and-quality-assurance.md) | Yes | Evaluation-mapped test matrix (real M1–M5 results, M4 before/after benchmarks, live `429` & backup drill, 0 fabricated claims) |
| [12-development-roadmap.md](12-development-roadmap.md) | Yes | 12 phases + Completed/In-Progress/Deferred/Not-Started snapshot, dependencies, acceptance criteria, cut-line |
| [13-project-directory-structure.md](13-project-directory-structure.md) | Yes | Clean monorepo blueprint matching vertical domain slices |
| [14-ai-walkthrough-preparation.md](14-ai-walkthrough-preparation.md) | Yes | Deep answers to 3 official questions + follow-ups + 100k bottleneck chain |
| [15-architecture-decision-records.md](15-architecture-decision-records.md) | Yes | 12 ADRs + 10 unresolved decisions for owner approval |

---

## 2. Final Verification Checklist

- [x] Every mandatory requirement (`M1`–`M7`) covered and mapped to rubric points (100 core + 30 bonus capped at 100).
- [x] Required API contract preserved character-for-character (`/api/health`, `/api/auth/signup`, `/api/auth/login`, `/api/matches`, `/api/matches/:id/balls?since=`, `/ws?matchId=&since=`, `/predictions`, `/leaderboard`, `/chat`, `/ask`, `/simulate`).
- [x] Database schema supports every feature, loop safety (`cycle_number`), unique constraints, `over_settlements` idempotency marker (`20261225_0004`), `chat_messages` (`20261226_0005`), and Ask/leaderboard SQL aggregations.
- [x] WebSocket replay-to-live transition race condition closed via `BUFFERING → DRAINING → LIVE` + FIFO chunk-drain + client dedupe + gap self-heal.
- [x] Cricket scoring separates legal balls vs wides/no-balls/byes/leg-byes and avoids float overs bugs.
- [x] Prediction locking (first delivery incl. `wide`/`no_ball`) and duplicate prevention enforced transactionally on server + DB (`FOR SHARE`, `23505`, `ON CONFLICT DO NOTHING`).
- [x] Ask the Match strictly grounded via deterministic SQL + Stage 4 numeric verifier + explicit refusal *(planned for M6)*.
- [x] AI commentary runs asynchronously via bounded `asyncio.Queue` and never blocks live feed *(planned for M6)*.
- [x] Chat enforces `5 / 10s` (`429` + `Retry-After`) and 2-layer moderation (`422`) before persistence/broadcast *(implemented locally in M5; live external LLM key test pending)*.
- [x] Deployment supports persistent WebSockets and 40-day persistence to **31 Jan 2027** (explicitly disqualifying Render Free PG 30d expiry, Vercel 300s WS cap, and naive 24/7 Neon Free 100 CU-h burn!).
- [x] Zero-cost assumptions verified against primary sources on **2026-12-22** with URLs and caveats.
- [x] PWA and Web Push (VAPID, iOS 16.4+ Home Screen PWA, APNs visible rule, SSRF allowlist) documented honestly.
- [x] Testing strategy maps directly to evaluation criteria with **zero fabricated results**.
- [x] Core implemented docs synced (**7 of 11 tables** live through `20261226_0005`, 1-indexed `over`, `cycle_number`, `pwdlib` + `PyJWT`, Groq Dec 22 limits, OCI A1 halved limits).
- [x] Official deadline discrepancy (`26 Dec` vs `27 Dec`) preserved and flagged.
- [x] `initial-doc/` untouched; verified implementation status separated cleanly (`Completed & Verified` / `Implemented, Not Deployed` / `Partially Implemented` / `Planned` / `Blocked`).

---

## 3. Unresolved Decisions & Assumptions Requiring Verification

### Decisions Needed from Owner
See full list of 10 items in [15-architecture-decision-records.md](15-architecture-decision-records.md#unresolved-decisions-requiring-owner-approval). Highest priority:
1. **Confirm submission deadline** in your logged-in India AI Open dashboard (`26 Dec` vs `27 Dec`).
2. **Confirm OCI card verification availability** (and pick Option A hybrid vs Option C single-VM Caddy) and provide DNS/VM access to execute `docker-compose.prod.yml`.
3. **Confirm free LLM API keys** (`GROQ_API_KEY`, `GEMINI_API_KEY`, etc.) and check your exact org rate limits in Groq Console & Google AI Studio!
4. **Confirm M4/M5 implemented defaults** (1-indexed `over_number`, cumulative default leaderboard with optional `?cycle=`, historical `is_active=False` retention, and `CHAT_MODERATION_FAIL_CLOSED` outage mode).

### Assumptions Requiring Live Verification
1. **Groq live caps on your account:** `console.groq.com/docs/rate-limits` cached snapshot (13 Dec) showed `30 RPM / 1K RPD`, while live API headers checked 22 Dec showed `10 RPM / 100 RPD`. Verify `console.groq.com/settings/limits` after creating your key.
2. **Oracle Cloud Always Free A1 capacity in your home region (Mumbai / Hyderabad):** May return "Out of host capacity" — AMD Micro (`1 GB RAM`) fallback tuning is ready in Doc `09`.
3. **Automated grader's exact JSON expectations** on `GET /api/matches` and `GET /api/matches/:id/leaderboard` (currently `{ "matches": [...] }` and `{ "leaderboard": [...] }` matching `{ "balls": [...] }`).
4. **Automated grader's `POST /api/matches/:id/ask` auth header** (planned to allow anonymous + authenticated with IP rate limiting so both work).
5. **Automated grader's `POST /api/matches/:id/simulate` body** (implemented optional, defaulting to `{"action": "step"}`).

---

## 4. Risk Register & Verified Remediations

### 4.1 M3 & M4 Review Fixes — **Fixed & Verified** (Merged PR #4 `c191216` & PR #5 `490ee9c`)

| Commit | Summary | Status |
|---|---|---|
| `7f50aea` | Serialized `reset_cycle`/`step` locks, pre-validated simulator `outcome` payloads, added `--forwarded-allow-ips` configuration, and audit logging | **Fixed & Verified** |
| `a8e4eda` | Bounded FIFO chunk-drain replay buffers (`BUFFERING`), eliminated WS per-IP cap race, and replaced `TestClient` with real `uvicorn` + `websockets` (0 warnings) | **Fixed & Verified** |
| `5012c99` | Tracked contiguous replay cursor, aborted stale REST fetches via `AbortController`, and gated live invalidations in `MatchCentrePage.tsx` | **Fixed & Verified** |
| `8ab3763` | Clarified MCC Law 21 `no_ball` accounting, single-instance `InMemoryBroker` (`--workers 1`) constraint, and `FORWARDED_ALLOW_IPS` in docs `04`/`05`/`06`/`09` | **Fixed & Verified** |
| `3e6009f` | Consolidated M4 `submit_prediction()` (`7 → 4` SQL round-trips, `INSERT ... RETURNING`, single rollback) and `get_leaderboard()` (`3 → 2` via `func.count().over()`), bumped `PredictionsPanel` `limit` `50 → 100`, added out-of-range `offset` test (**R-14a/b/c**) | **Fixed & Verified (Merged PR #5 `490ee9c`)** |

*(Also fixed & verified prior to M4 merge: keying `selectedPick`/`submitError` by `targetKey` in `PredictionsPanel.tsx` and guarding `MAX_OFFSET = 1000` in `LeaderboardPanel.tsx`.)*

### 4.2 Active Risk Register (All 12 Areas + M4/M5 Findings)

| Risk ID | Description | Severity | Likelihood | Impact | Mitigation | Status | Owner / Workstream | Target Milestone |
|---|---|---|---|---|---|---|---|---|
| **R-01** | **Redis Pub/Sub & multi-instance fan-out (`G1`):** Only `InMemoryBroker` is implemented; `REDIS_URL` is unused and logs a warning. Running `--workers > 1` or 2+ containers breaks WS fan-out and per-process rate limits. | Medium | High if misconfigured | High | Enforce single-instance `--workers 1` in `entrypoint.sh` and `REDIS_URL: ""` in `docker-compose.prod.yml`; implement `RedisPubSubBroker` + Redis Lua rate limiter behind `--profile scale` only after M6 + public deploy. | Open (Mitigated by `--workers 1` guard) | Backend / Infra (`G1`) | Post-Launch / G1 |
| **R-02** | **Public HTTPS/WSS deployment & Caddy reverse proxy:** Production configs (`deploy/Caddyfile`, `docker-compose.prod.yml`, `.env.prod.example`) are validated locally (`config --quiet`), but **no cloud VM, DNS domain, or credentials exist in this environment**. Mandatory items only count on the live public link. | **Critical** | High | **Critical** | Provision OCI VM (with AMD Micro 1 GB fallback if A1 out of capacity), DuckDNS subdomain, and Cloudflare Pages; deploy `docker-compose.prod.yml` with real secrets and run live smoke + WS checks. | **Blocked — Missing Cloud Credentials** (Templates Ready) | Owner / Infra | Pre-Submission (Urgent) |
| **R-03** | **Production env vars & secret management:** Risk of weak/reused `JWT_SECRET`, committing `.env`/LLM/VAPID keys, or leaking `?token=` in proxy access logs. | High | Medium | High | Prod fail-fast `JWT_SECRET` + `docker-compose.prod.yml` `:?` required vars, Caddy `token=` query-string log redaction, and POSIX `grep` secret/private-key check in `.github/workflows/ci.yml` are all implemented. Run `gitleaks` / full history audit pre-submission. | **Partially Mitigated** (Configs + CI check added; prod secrets await deploy) | Security / Infra | Deploy / Pre-Submission |
| **R-04** | **GitHub Actions CI:** Workflow `.github/workflows/ci.yml` covers PG 16 service, `ruff check/format`, Alembic `0005 → 0004 → 0005` + `check`, `pytest -v`, frontend `typecheck`/`lint`/`build`, shell syntax, prod Compose check, and secret hygiene. First remote run (`51897857982` on PR #6) passed all 3 jobs (`54s` / `35s` / `6s`). | Medium | Low | Medium | Keep CI green on every PR and add Playwright E2E job under R-05. | **Mitigated (Verified Green on PR #6 Run `51897857982`)** | DevOps / Engineering | PR #6 |
| **R-05** | **Automated Playwright browser E2E CI:** M3, M4, and M5 passed live interactive browser E2E (`390×844` / `1280×800`), but automated Playwright CI is not wired up (plus browser approval delays prevent rapid `<10s` burst checks without Playwright). | Medium | Medium | Medium | Add Playwright E2E spec covering `390×844` & `1280×800`, WS reconnect, Predict/Board, Chat (`422` & `429`), Ask, and offline state; wire into `.github/workflows/ci.yml`. | Open | Frontend / QA | M6 / Phase 11 |
| **R-06** | **Structured logging, health/readiness, observability & uptime alerting:** JSON logs + `X-Request-ID` + `/api/health/ready` + Docker log rotation (`10m × 3` in `docker-compose.prod.yml`) exist, but there is no external 5-min uptime monitor or simulator-staleness alert covering the 40-day window to `31 Jan 2027`. | High | Medium | High | Configure free external uptime monitor on `/api/health/ready` post-deploy, add `/api/admin/metrics` (WS/AI/sim lag), and check OCI 7-day idle-reclamation policy. | Partially Mitigated (Log rotation ready; external alerts await deploy) | Infra / Ops | Deploy / Phase 11 |
| **R-07** | **Database backup, retention & recovery drill:** `backend/scripts/backup_db.sh` and `restore_db.sh` are implemented and verified with a live drill (`142,868 B` dump from live `demo`, `6` M4 domain tables + `alembic_version` restored into `krikbuzz_restore_verify`, dropped cleanly). Scheduled daily cron + off-VM upload still await the prod VM. | Medium | Low | High | Install daily `cron` on prod VM running `backup_db.sh` (7-day retention + off-VM upload); add delivery pruning preserving `current_cycle`/`current_seq` if storage `< 2 GB`. | **Partially Mitigated (Scripts + Drill Verified; Prod Cron Pending)** | Infra / DB | Deploy / Phase 11 |
| **R-08** | **PWA offline behavior (`B1`):** Not implemented yet; offline reload degrades to a browser error page and bonus points remain unrealized. | Low | Low | Low–Medium | Implement `vite-plugin-pwa` (`injectManifest`, Workbox) + IndexedDB snapshot + honest `"Offline — last updated"` banner **only after M6 & public deploy are live**. | Deferred | Frontend (`B1`) | Phase 10 (Bonus) |
| **R-09** | **Web Push notifications & SSRF allowlist (`B2`):** Not implemented yet (`push_subscriptions` table planned). Unvalidated endpoint URLs pose SSRF risk; iOS 16.4+ requires Home Screen PWA. | Low (Med security if built) | Low | Medium | Build only after `B1`; require auth, strict HTTPS + push-relay domain allowlist, disable HTTP redirects, auto-deactivate on `404`/`410`, keep `VAPID_PRIVATE_KEY` server-only. | Deferred | Backend / Frontend (`B2`) | Phase 10 (Bonus) |
| **R-10** | **M5 fan chat (`10` core pts) & live LLM moderation key:** Core chat (`chat_messages`, `5 / 10s` `429` + `Retry-After`, Layer 1 deterministic w/ Cyrillic/Greek homoglyph folding + Layer 2 LLM `422`, `chat` WS broadcast, `ChatPanel`) is implemented and tested (`38` moderation unit tests covering timeout/`429`/`503`/connect error/malformed JSON/missing field across both fail-open & fail-closed policies). Remaining gap: **no live `GROQ_API_KEY` / `GEMINI_API_KEY` in VM** — Layer 2 is verified via `httpx.MockTransport` only. `CHAT_MODERATION_FAIL_CLOSED` defaults to `false` to preserve free-tier demo availability (Layer 1 stays active); operators needing strict safety can set `true` (`503` on LLM outage). | Low–Medium | Low | Medium | Supply `GROQ_API_KEY` or `GEMINI_API_KEY` in env and run live moderation check (incl. banter & prompt-injection fixtures) before final submission; set `CHAT_MODERATION_FAIL_CLOSED=true` if strict outage-blocking is preferred over availability. | **Partially Mitigated (Core + Hardening Done; Live LLM Key Pending)** | Backend / Owner (`M5`) | Deploy / M6 |
| **R-11** | **M6 AI commentary, grounded Ask & free-tier quota exhaustion (`18` core pts):** Not implemented yet. `28,800` balls/day dwarfs Groq's ~100 RPD cap; risks include stalling the live feed or hallucinating match stats. | **Critical** | High if uncached | **Critical** | Async bounded `asyncio.Queue` commentary worker + `ai_commentary_cache` + grounded templates; provider chain (`Groq → Gemini → OpenRouter/CF → template`); 4-stage Ask SQL grounding + Stage 4 numeric verifier + explicit refusal; verify live keys/quotas before coding. | Open — Core Gap | AI / Backend (`M6`) | M6 (Phase 8) |
| **R-12** | **Public `wss://` 50-client load testing:** Loopback Docker Compose passed (`p50=21.62 ms`, `p95=27.69 ms`, `max=29.71 ms`, `0` drops/dups), but WAN/TLS RTT, Caddy buffering, NAT idle drops, and real server CPU/RAM contention are untested. | **Critical** | Medium | **Critical** | Re-run `backend/scripts/ws_load_test.py` (50 clients + 10 mid-run disconnects + active prediction settlement) against the public `wss://` URL immediately after deploy and commit raw latency report (`p95 < 500 ms`, `max < 1,000 ms`, `0` drops/dups). | **Blocked by R-02** | QA / Infra | Deploy / Phase 11 |
| **R-13** | **Single-process burst latency on 50 concurrent prediction POSTs:** After `3e6009f` (`7 → 4` SQL round-trips), cold-pool `0 → 50` burst improved from `p95=1286.24 ms` → **`1201.65 ms`** (`50/50` `201`, `0` errors); `leaderboard_query` improved `p95=75.47 ms` → **`67.69 ms`** (`2` SQL queries). Profiling (`krikbuzz_prof_m4`) isolated the remaining floor to single-process event-loop contention + `pool_size=25` overflow connection churn above 25 + `pool_pre_ping`. | Low–Medium | Medium (at ≥ 50 simultaneous POSTs) | Low–Medium | Pre-warm DB pool on startup if desired, tune `pool_size`/`max_overflow` to match VM CPU/PG `max_connections`, or scale horizontally with Redis (`R-01`) when load warrants. `ws_prediction_scored_50` (`p95=79.53 ms`) and 50-row settlement (`56.56 ms` DB) stay fast. | **Partially Mitigated (`3e6009f` SQL Cut & Root-Caused)** | Backend / QA (`M4`) | Phase 11 |
| **R-14** | **M4 Low review follow-ups (`#33`):** (a) `get_leaderboard()` atomic `func.count().over()` (`2` SQL queries) — **Fixed (`3e6009f`)**; (b) duplicate inner `rollback()` removed — **Fixed (`3e6009f`)**; (c) `PredictionsPanel.tsx` `limit` raised `50 → 100` — **Fixed (`3e6009f`)**; (d) disabled users (`is_active=False`) retain historical scored rows on public leaderboard (zero PII) — **Retained deliberately**; (e) `offset <= 1000` cap with UI guard — **Retained deliberately**. | Low | Low | Low | Items (a)–(c) closed with out-of-range `offset=20` regression test; (d) and (e) retained intentionally unless owner requests historical anonymization or cursor pagination. | **Partially Closed (`a/b/c` Fixed; `d/e` Retained)** | Backend / Frontend (`M4`) | Closed / Post-Launch |

---

## 5. Recommended Next Step

After opening **PR #6** for `feat/fan-chat-moderation` (leave open for review):
1. **Unblock R-02 / R-12 (highest critical-path risk):** Provision OCI VM (or chosen host), DuckDNS subdomain, Cloudflare Pages, real `JWT_SECRET` / `POSTGRES_PASSWORD`, and `GROQ_API_KEY` / `GEMINI_API_KEY`; deploy `docker-compose.prod.yml` and run public HTTPS/WSS smoke checks + 50-client `ws_load_test.py`.
2. **Implement M6 — Async AI Commentary Worker, `ai_commentary_cache`, Grounded *Ask the Match*, and G2 Innings Summary** (`18` core rubric pts; remaining 4 tables: `innings_summaries`, `ai_commentary_cache`, `ai_usage_logs`, plus `push_subscriptions` if B2 is attempted).
3. **Add automated Playwright E2E CI (`R-05`) and confirm live LLM moderation (`R-10`)** alongside `B1` offline PWA if submission time permits.
