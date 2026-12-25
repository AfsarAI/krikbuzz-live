# 16 — Documentation Validation Report

| Metadata | Value |
|---|---|
| **Status** | Living Blueprint — Foundation, M1 & M2 Merged (`main`), M3 Simulator & WebSocket Hub Verified (`feat/live-simulator-websocket`, PR open) |
| **Last reviewed** | 2026-12-25 |
| **Scope** | Cross-document audit of `docs/README.md` + `docs/01` through `docs/15` (with M2 merge + M3 sync) |
| **Implementation Started?** | **YES** — Foundation (`8cc2704`), M1 (`1a21354`), M2 (`ae707c9`) merged; M3 on `feat/live-simulator-websocket` (`66/66` Pytest + 50-WS loopback benchmark + desktop/mobile browser E2E passing) |
| **Original Sources Modified?** | **NO** — `initial-doc/` untouched |

---

## 1. Completed Documentation Inventory

| File | Verified Complete? | Key Coverage |
|---|---|---|
| [README.md](README.md) | Yes | Index, dependencies, reading order, status table, research highlights |
| [01-requirements-analysis.md](01-requirements-analysis.md) | Yes | Official source audit, 26 vs 27 Dec conflict, M1–M7, G1–G2, B1–B3, FR/NFR, 12 ambiguities |
| [02-system-architecture.md](02-system-architecture.md) | Yes | Modular monolith, Mermaid diagrams, module boundaries, ball & Ask flows, trade-offs |
| [03-technology-stack-and-decisions.md](03-technology-stack-and-decisions.md) | Yes | Verified Dec 2026 comparisons, free-tier quotas, CVEs, official URLs |
| [04-database-design.md](04-database-design.md) | Yes | ER diagram, 10 normalized tables, constraints, `cycle_number`, SQL queries, sizing, Alembic |
| [05-api-specification.md](05-api-specification.md) | Yes | Every required endpoint verbatim + 11 additive extensions, schemas, status codes |
| [06-websocket-and-realtime-design.md](06-websocket-and-realtime-design.md) | Yes | Race-free subscribe-buffer-replay-drain (`since=10`, `11..14`, `15`), heartbeats, Redis G1 |
| [07-ai-system-design.md](07-ai-system-design.md) | Yes | Quota math (28,800 vs 100 RPD), adapter chain, cache, 4-stage Ask grounding, moderation, G2 |
| [08-frontend-and-pwa-design.md](08-frontend-and-pwa-design.md) | Yes | Single React PWA, routes, Zustand/Query, a11y, Workbox `injectManifest`, Web Push/iOS |
| [09-deployment-and-infrastructure.md](09-deployment-and-infrastructure.md) | Yes | 4 hosting architectures, ₹0 verification, DuckDNS + Caddy, Compose spec, backups, monitoring |
| [10-security-design.md](10-security-design.md) | Yes | Argon2id, PyJWT, RBAC, CORS, rate limits (eval-safe IP cap), SSRF allowlist, secrets |
| [11-testing-and-quality-assurance.md](11-testing-and-quality-assurance.md) | Yes | Evaluation-mapped test matrix (`Planned` — 0 fabricated results), 50-WS harness plan |
| [12-development-roadmap.md](12-development-roadmap.md) | Yes | 12 phases mapped to 22–26 Dec IST, dependencies, acceptance criteria, cut-line |
| [13-project-directory-structure.md](13-project-directory-structure.md) | Yes | Clean monorepo blueprint matching vertical domain slices |
| [14-ai-walkthrough-preparation.md](14-ai-walkthrough-preparation.md) | Yes | Deep answers to 3 official questions + follow-ups + 100k bottleneck chain |
| [15-architecture-decision-records.md](15-architecture-decision-records.md) | Yes | 12 ADRs + 10 unresolved decisions for owner approval |

---

## 2. Final Verification Checklist

- [x] Every mandatory requirement (`M1`–`M7`) covered and mapped to rubric points (100 core + 30 bonus capped at 100).
- [x] Required API contract preserved character-for-character (`/api/health`, `/api/auth/signup`, `/api/auth/login`, `/api/matches`, `/api/matches/:id/balls?since=`, `/ws?matchId=&since=`, `/predictions`, `/leaderboard`, `/chat`, `/ask`, `/simulate`).
- [x] Database schema supports every feature, loop safety (`cycle_number`), unique constraints, and Ask/leaderboard SQL aggregations.
- [x] WebSocket replay-to-live transition race condition closed via `BUFFERING → DRAINING → LIVE` + client dedupe + gap self-heal.
- [x] Cricket scoring separates legal balls vs wides/no-balls/byes/leg-byes and avoids float overs bugs.
- [x] Prediction locking (first delivery incl. wide) and duplicate prevention enforced transactionally on server + DB.
- [x] Ask the Match strictly grounded via deterministic SQL + Stage 4 numeric verifier + explicit refusal.
- [x] AI commentary runs asynchronously via bounded `asyncio.Queue` and never blocks live feed.
- [x] Chat enforces `5 / 10s` (`429`) and moderation (`422`) before persistence/broadcast.
- [x] Deployment supports persistent WebSockets and 40-day persistence to **31 Jan 2027** (explicitly disqualifying Render Free PG 30d expiry, Vercel 300s WS cap, and naive 24/7 Neon Free 100 CU-h burn!).
- [x] Zero-cost assumptions verified against primary sources on **2026-12-22** with URLs and caveats.
- [x] PWA and Web Push (VAPID, iOS 16.4+ Home Screen PWA, APNs visible rule, SSRF allowlist) documented honestly.
- [x] Testing strategy maps directly to evaluation criteria with **zero fabricated results**.
- [x] Documents are internally consistent (10 tables, 1-indexed `over`, `cycle_number`, `pwdlib` + `PyJWT`, Groq Dec 22 limits, OCI A1 halved limits).
- [x] Official deadline discrepancy (`26 Dec` vs `27 Dec`) preserved and flagged.
- [x] `initial-doc/` untouched; verified implementation status separated cleanly (`Implemented` / `Tested` / `Passing` / `Not implemented` / `Not deployed`).

---

## 3. Unresolved Decisions & Assumptions Requiring Verification

### Decisions Needed from Owner
See full list of 10 items in [15-architecture-decision-records.md](15-architecture-decision-records.md#unresolved-decisions-requiring-owner-approval). Highest priority before Phase 1:
1. **Confirm submission deadline** in your logged-in India AI Open dashboard (`26 Dec` vs `27 Dec`).
2. **Confirm OCI card verification availability** (and pick Option A hybrid vs Option C single-VM Caddy).
3. **Confirm `over` numbering** (`1`-indexed default vs `0`-indexed) and **demo loop leaderboard scope** (cumulative vs current cycle).
4. **Confirm free LLM API keys** (`GROQ_API_KEY`, `GEMINI_API_KEY`, etc.) and check your exact org rate limits in Groq Console & Google AI Studio!

### Assumptions Requiring Live Verification
1. **Groq live caps on your account:** `console.groq.com/docs/rate-limits` cached snapshot (13 Dec) showed `30 RPM / 1K RPD`, while live API headers checked 22 Dec showed `10 RPM / 100 RPD`. Verify `console.groq.com/settings/limits` after creating your key.
2. **Oracle Cloud Always Free A1 capacity in your home region (Mumbai / Hyderabad):** May return "Out of host capacity" — AMD Micro (`1 GB RAM`) fallback tuning is ready in Doc `09`.
3. **Automated grader's exact JSON expectations** on `GET /api/matches` and `GET /api/matches/:id/leaderboard` (currently proposed as `{ "matches": [...] }` and `{ "leaderboard": [...] }` matching `{ "balls": [...] }`).
4. **Automated grader's `POST /api/matches/:id/ask` auth header** (currently allowing anonymous + authenticated with IP rate limiting so both work).
5. **Automated grader's `POST /api/matches/:id/simulate` body** (currently optional, defaulting to `{"action": "step"}`).

---

## 4. Top Technical Risks & Mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| **OCI A1 out of capacity / signup rejection** | Medium–High | High | Provision **immediately** (Phase 1); AMD Micro 1 GB fallback tuned; contingency doc for Render/Supabase w/ pruning |
| **Free-tier LLM quota exhaustion (28,800 balls/day)** | High if uncached | High | Slot-keyed `ai_commentary_cache` + active-viewer gating + P0–P4 reserve + deterministic grounded template fallback |
| **Deadline crunch (22 Dec night → 26 Dec 11:59 PM IST ≈ 4 days)** | High | High | Early deploy at Phase 5 (23 Dec); strict cut-line (B3 → G1 → B2); feature freeze 26 Dec morning |
| **Moderation false positives blocking cricket banter** | Medium | Medium | Explicit banter allowlist in prompt + dedicated test fixture (`T-CHAT-04`) |
| **OCI idle-reclamation (7-day <20% p95) before 31 Jan** | Low–Medium | High | External uptime monitor alerts + daily off-VM `pg_dump` backups + OCI metrics monitoring |
| **Over-number (`0` vs `1`) or wrapper shape mismatch** | Low–Medium | Medium | Document explicitly + expose `open_prediction_over` in API response |

---

## 5. Recommended Next Step

After reviewing and merging the open M3 PR (`feat/live-simulator-websocket`):
1. Implement **M4 — Over-Run Predictions (`0-5`, `6-10`, `11+`), Transactional Over Locking, Atomic Settlement (`10 / 3 / 0`), and Live Leaderboard**.
2. Wire Predictions & Leaderboard tabs inside `MatchCentrePage.tsx` and publish `prediction_scored` over the existing `EventBroker` / `WebSocketHub`.
3. Provision cloud hosting (OCI VM + Caddy + Cloudflare Pages) and re-run `backend/scripts/ws_load_test.py` against the public `wss://` URL.
