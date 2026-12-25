# 15 — Architecture Decision Records (ADR Register)

| Metadata | Value |
|---|---|
| **Status** | Draft (All ADRs `Proposed` until explicitly approved by owner) |
| **Last reviewed** | 2026-12-22 |
| **Source-of-truth tier** | Tier 4 (Decision Audit Log) |
| **Related documents** | All docs `01`–`14` |

> **Workflow:** Edit any ADR's `Decision` or `Status` directly when reviewing. Future sessions will honor your manual edits instead of reverting to earlier proposals.

---

## Summary Index

| ID | Title | Status |
|---|---|---|
| ADR-001 | Modular Monolith over Microservices | Proposed |
| ADR-002 | React + Vite + TypeScript + Tailwind (Single Responsive PWA) | Proposed |
| ADR-003 | FastAPI + SQLAlchemy 2.0 Async + PostgreSQL 16/17 | Proposed |
| ADR-004 | Native FastAPI WebSockets + Subscribe-Buffer-Replay-Drain | Proposed |
| ADR-005 | Monotonic `matches.current_seq` Row Lock + Running Snapshots | Proposed |
| ADR-006 | `cycle_number` for Looping `demo` Match & Leaderboard Scope | Proposed (Needs Choice) |
| ADR-007 | Provider-Agnostic AI Adapter + Commentary Caching + 4-Stage Ask Grounding | Proposed |
| ADR-008 | ₹0 Hybrid Hosting: Cloudflare Pages + Oracle Cloud Always Free VM | Proposed (Needs Confirmation) |
| ADR-009 | Auth Stack: `pwdlib[argon2]` + `PyJWT` (`HS256` pinned) | Proposed |
| ADR-010 | Standard Web Push (`pywebpush` + VAPID) + `vite-plugin-pwa` (`injectManifest`) | Proposed |
| ADR-011 | Chat Moderation Outage Policy & Rate-Limit Counting | Proposed (Needs Choice) |
| ADR-012 | Optional Redis Pub/Sub Broker (`EventBroker` Abstraction for G1) | Proposed |

---

### ADR-001: Modular Monolith over Microservices
- **Context:** Solo 4–6 day Round 2 build, ₹0 budget, 50–500 WS target, 20-min walkthrough.
- **Decision:** Build one FastAPI backend organized into domain modules (`auth`, `matches`, `scoring`, `simulator`, `realtime`, `predictions`, `chat`, `ai`, `notifications`).
- **Alternatives Considered:** Microservices (scoring/WS/AI/chat), Serverless functions (Lambda/Vercel), Kafka event bus.
- **Consequences:** (+) Atomic ACID transactions, single deploy, minimal RAM, clear walkthrough. (−) Shared process RAM/CPU; mitigated by async non-blocking I/O, bounded queues, and timeouts.

### ADR-002: Single Responsive React + Vite + TS + Tailwind PWA
- **Context:** Mobile-first match centre + desktop dashboard + B1 offline PWA + B2 push.
- **Decision:** One Vite React TypeScript SPA with Tailwind CSS, TanStack Query, Zustand, and `vite-plugin-pwa`.
- **Alternatives Considered:** Next.js App Router (unneeded SSR complexity), separate React Native app (doubles solo work), Redux Toolkit (excess boilerplate).
- **Consequences:** (+) Zero-cost unlimited CDN hosting on CF Pages, clean `injectManifest` SW, atomic Zustand WS updates. (−) No SSR (irrelevant for live authenticated match centre).

### ADR-003: FastAPI + SQLAlchemy 2.0 Async + PostgreSQL 16/17
- **Context:** Strict relational constraints, ACID ball/prediction transactions, SQL aggregations for Ask the Match, native async WS.
- **Decision:** Python 3.12, FastAPI, Uvicorn, SQLAlchemy 2.0 async (`asyncpg`), Alembic, PostgreSQL 16/17.
- **Alternatives Considered:** Node/NestJS + Prisma, Spring Boot, MongoDB, SQLite.
- **Consequences:** (+) Best typing/velocity/AI ecosystem, strong ACID locks and unique constraints, tiny RAM (~90–130 MB). (−) Careful not to hold DB sessions open across awaits/LLM calls.

### ADR-004: Native FastAPI WebSockets + Subscribe-Buffer-Replay-Drain
- **Context:** Official contract mandates `/ws?matchId=<id>&since=<seq>` raw JSON `{ "type": "ball", "seq": <int> }` and zero-gap reconnect replay (20 pts).
- **Decision:** Native FastAPI WebSockets with per-connection `BUFFERING → DRAINING → LIVE` state machine, bounded send queue (`128`), and anonymous read access allowed.
- **Alternatives Considered:** Socket.IO (protocol incompatible with raw WS grading clients!), SSE (not WS), naive replay-then-subscribe (race condition loses balls!).
- **Consequences:** (+) Guaranteed gap-free, dup-free replay-to-live handoff; slow client cannot stall broadcast. (−) Reconnect burst requires chunking if `since` is thousands of balls behind.

### ADR-005: Monotonic `matches.current_seq` Row Lock + Running Snapshots
- **Context:** Strictly increasing unique `seq` per match and O(1) correct scoreboard at any replayed ball.
- **Decision:** Lock `matches` row (`SELECT ... FOR UPDATE`) inside delivery TX, increment `current_seq`, store `cumulative_runs`, `cumulative_wickets`, `cumulative_legal_balls` directly on `deliveries`.
- **Alternatives Considered:** Postgres `SEQUENCE` (shared across matches, gaps on rollback!), Redis `INCR` (diverges from DB on crash!), pure dynamic `SUM()` on every ball replay (slow O(N²) over long replay!).
- **Consequences:** (+) Strictly gap-free per-match `seq`, exact historical snapshots on replay, single TX consistency. (−) Row lock limits single-match writes (irrelevant at 0.33 balls/s).

### ADR-006: `cycle_number` for Looping `demo` Match & Leaderboard Scope *(Needs Owner Choice)*
- **Context:** `demo` loops forever while `seq` must keep rising and `POST /predictions` accepts no `cycle` param.
- **Decision (Proposed):** Track `current_cycle` on `matches`; scope `innings` and `predictions` uniqueness to `cycle_number`; default leaderboard to **cumulative across cycles** (with optional `?cycle=` filter).
- **Alternatives:** (a) Never loop predictions (freezes forever after 10 min!), (b) Reset leaderboard every 7-min loop (evaluators lose points if they inspect right after rollover!).
- **Consequences:** (+) Seamless infinite demo + preserved leaderboard points. *(Unresolved: confirm cumulative vs current-cycle default.)*

### ADR-007: Provider-Agnostic AI Adapter + Commentary Caching + 4-Stage Ask Grounding
- **Context:** Free-tier limits (Groq live Dec 22 check: 10 RPM / 100 RPD; OpenRouter `:free`: 50 RPD; Gemini unpaid privacy terms) vs 28,800 balls/day continuous demo; strict zero-hallucination rubric (18 pts).
- **Decision:** `LLMProvider` adapter chain (Groq → Gemini Flash-Lite → CF AI/OpenRouter → grounded deterministic templates); bounded `asyncio.Queue` for commentary; slot-keyed `ai_commentary_cache` + active-viewer gating + P0–P4 budget reserve; 4-stage Ask pipeline with regex numeric verifier.
- **Alternatives:** Direct single-provider SDK (single point of failure), uncached 24/7 commentary (exhausts daily quota in minutes!), LLM-generated SQL (injection & hallucination risk!).
- **Consequences:** (+) Live feed never stalls, real AI available when evaluators test, zero fabricated stats. (−) Repeated demo loops reuse cached phrasing (`commentary_source="cached_llm"` marked transparently).

### ADR-008: ₹0 Hybrid Hosting (Cloudflare Pages + Oracle Cloud Always Free VM) *(Needs Confirmation)*
- **Context:** ₹0 budget, **40-day** uptime required to **31 Jan 2027**, 24/7 simulator, persistent WS.
- **Decision (Proposed):** Option A — CF Pages (frontend) + OCI Always Free VM (Caddy, FastAPI, Postgres, optional Redis) + DuckDNS free subdomain. *(Option C single-VM Caddy is clean runner-up eliminating CORS!)*
- **Alternatives:** Render Free (15m sleep + **30d DB expiry < 40d window!**), Neon Free (180 CU-h > 100 CU-h/mo for 24/7 writer), Railway Free ($5/mo burned by 500 MB RAM alone), Fly.io Free (card + risk of billing > $5), Vercel Hobby (300s WS cap).
- **Consequences:** (+) Genuine always-on ₹0 infra with 10 TB egress & 40+ day persistence. (−) Card verification required for OCI; A1 halved June 2026 to 2 OCPU / 12 GB + capacity shortages + 7d idle reclamation policy.

### ADR-009: Auth Stack — `pwdlib[argon2]` + `PyJWT` (`HS256` pinned) *(Implemented — M1)*
- **Context:** FastAPI security ecosystem updated 2024–2026; `python-jose` has unresolved `CVE-2026-85394`.
- **Decision (Implemented):** Use `pwdlib[argon2]==0.4.2` (semaphore-bounded in threadpool, tunable `ARGON2_MEMORY_COST_KIB`) and `PyJWT==2.15.1` (`HS256` pinned, `require: ["exp", "sub", "role", "iat"]`), fresh DB lookup on both `get_current_user` and `require_admin`, manual CLI `scripts/bootstrap_admin.py` (no auto-seeded default admin), NIST SP 800-63B password rule (`8–128` chars, non-blank, ≠ email), ephemeral CSPRNG `JWT_SECRET` in dev/test when unset (hard error in staging/prod), and lightweight React `AuthContext` (deferring Zustand until WS stream lands).
- **Alternatives:** `passlib` + `bcrypt`, `python-jose` (rejected due to CVE & maintenance), auto-seeded default admin (rejected as insecure), Zustand for auth alone (deferred as unnecessary).
- **Consequences:** (+) Modern OWASP/FastAPI-aligned security, zero hardcoded secrets, zero extra frontend state libraries. (−) Ephemeral dev secrets invalidate tokens on container restart unless `JWT_SECRET` is configured in `.env`.

### ADR-010: Standard Web Push (`pywebpush` + VAPID) + `vite-plugin-pwa` (`injectManifest`)
- **Context:** B1 offline scoreboard & B2 wicket alerts at ₹0 with minimal vendor lock-in.
- **Decision:** Single SW via `vite-plugin-pwa` `injectManifest` (Workbox 7.4.1) + IndexedDB snapshot + RFC 8030 Web Push via `pywebpush` with SSRF domain allowlist.
- **Alternatives:** FCM SDK (extra console/SDK lock-in), `generateSW` (clumsy for custom push handlers), polling notifications (dead when tab closed).
- **Consequences:** (+) Zero vendor cost, standard browser relays. (−) iOS requires Home Screen PWA (16.4+) and visible notifications.

### ADR-011: Chat Moderation Outage Policy & Rate-Limit Counting *(Needs Owner Choice)*
- **Context:** M5 requires `5 msgs / 10s` (`429`) and AI abuse blocking (`422`); free-tier LLM moderation can hit 429/timeout.
- **Decision (Proposed):** Count *all* non-empty attempts toward `5 / 10s` (prevents LLM-quota DoS); run Layer 1 deterministic filter first; if Layer 2 LLM is down/429, fail open past Layer 1 (logging warning) so chat stays usable while obvious abuse remains blocked.
- **Alternatives:** Strict fail-closed (503/422 all chat during LLM outage — could break grading test under 429!).
- **Consequences:** (+) Resilient UX & quota protection. (−) Subtle novel harassment could slip past Layer 1 only during rare LLM outage.

### ADR-012: Optional Redis Pub/Sub Broker (`EventBroker` Abstraction for G1)
- **Context:** G1 asks to scale WS across 2 instances with Redis Pub/Sub without over-complicating single-VM prod.
- **Decision:** Define `EventBroker` protocol with `InMemoryBroker` (default single worker) and `RedisPubSubBroker` (activated via `REDIS_URL` and Compose `--profile scale`).
- **Alternatives:** Mandatory Redis from Day 1 (extra RAM/failure mode on 1 GB Micro VM), skipping Redis abstraction entirely (blocks G1).
- **Consequences:** (+) Clean G1 demo & zero overhead when running single instance. (−) Rate limiter must also switch to Redis in true multi-instance production.

---

## Unresolved Decisions Requiring Owner Approval

1. **Deadline confirmation:** Check logged-in portal (26 vs 27 Dec 2026) — currently planning for **26 Dec 2026**.
2. **Hosting choice & card availability:** Confirm Option A (CF Pages + OCI VM) vs Option C (Single OCI VM) and whether you have a Visa/Mastercard card for Oracle Cloud verification (if NOT, confirm fallback plan).
3. **`over` numbering (Ambiguity A1):** Confirm 1-indexed (`1..10`) vs 0-indexed (`0..9`) for `POST /api/matches/:id/predictions`.
4. **Leaderboard scope across `demo` loops (ADR-006):** Confirm cumulative (default) vs current-cycle only.
5. **REST wrapper shapes (Ambiguity A7):** Confirm `{ "matches": [...] }` and `{ "leaderboard": [...] }` (matching `{ "balls": [...] }`).
6. **`POST /api/matches/:id/ask` auth:** Confirm public+authenticated (with stricter anon IP limit) vs auth-only.
7. **LLM API keys available:** Confirm Groq / Gemini AI Studio / OpenRouter keys you plan to provide.
8. **Moderation outage fallback (ADR-011):** Confirm fail-open-past-Layer-1 vs strict fail-closed.
9. **Bonus scope:** Confirm priority order `B1 (PWA) → B2 (Push) → G2 (Summary) → G1 (Redis) → B3 (Voice)`.
10. **Token TTL & storage:** Confirm `1440 min` (24h) `localStorage` Bearer JWT for cross-origin Option A (vs `60 min` / Option C cookie option).
