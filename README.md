<div align="center">

<img src="docs/assets/krikbuzz-hero.jpg" alt="Krikbuzz Live — night cricket stadium with glowing electric green real-time trajectory pulse lines" width="100%" />

# Krikbuzz Live

**Every Ball. Every Fan. In Real Time.**

A real-time, mobile-first cricket match centre powered by WebSockets and AI, engineered for **India AI Open Round 2** *(Full Stack Developer · Build · Solo)*.

<p>
  <img src="https://img.shields.io/badge/Status-M6_AI_Commentary_%26_Ask-10b981?style=flat-square" alt="Status: M6 AI Commentary and Ask" />
  <img src="https://img.shields.io/badge/India_AI_Open-Round_2_Build-10b981?style=flat-square" alt="Competition: India AI Open Round 2" />
  <img src="https://img.shields.io/badge/Frontend-React_19_%2B_Vite_%2B_TS-0ea5e9?style=flat-square" alt="Frontend: React 19, Vite, TypeScript" />
  <img src="https://img.shields.io/badge/Backend-FastAPI_%2B_Python_3.12-0ea5e9?style=flat-square" alt="Backend: FastAPI, Python 3.12" />
  <img src="https://img.shields.io/badge/Data-PostgreSQL_16_(Alembic)-0ea5e9?style=flat-square" alt="Database: PostgreSQL 16 and Alembic" />
  <img src="https://img.shields.io/badge/Auth-Argon2id_%2B_PyJWT_HS256-10b981?style=flat-square" alt="Auth: Argon2id and PyJWT HS256" />
  <img src="https://img.shields.io/badge/Public_Deploy-Live_Azure_HTTPS%2FWSS-10b981?style=flat-square" alt="Public Deploy: Live Azure HTTPS/WSS" />
</p>

<p>
  <a href="#about-the-project">About</a> &middot;
  <a href="#core-features">Features</a> &middot;
  <a href="#high-level-system-architecture">Architecture</a> &middot;
  <a href="#local-development-setup">Local Setup</a> &middot;
  <a href="#ai-powered-experience">AI Layer</a> &middot;
  <a href="#database-overview">Database</a> &middot;
  <a href="#documentation">Docs</a> &middot;
  <a href="#development-roadmap">Roadmap</a>
</p>

</div>

---

> **Current Phase — Live on Custom Domain (`https://krikbuzz-live.afsarai.xyz`) · M1–M7 & G2 Running**
>
> Foundation (`8cc2704`), **M1 Auth & RBAC** (`1a21354`), **M2 Scoring Engine** (`ae707c9`), **M3 Live Simulator & WS Hub** (`c191216`), **M4 Predictions & Leaderboard** (`490ee9c`), **M5 Fan Chat, Moderation, CI & Prod Ops** (`6d9836d`), **M6 Async AI Commentary, Grounded Ask & G2 Summary** (`0f0fd80`), **Live Match Centre Tab Routing** (`31dd130`, PR #8), **Floodlit Stadium Redesign & Pitch View** (`f5a2468`, PR #10), and **Wide Broadcast Match Centre, Team Split Header, Match Hub & Partnerships** (`ff08a34`, PR #11) are all merged on `main`.
>
> **Live Production Deployment (Azure for Students, `eastasia`, `Standard_B2als_v2`, dual-host Caddy 2):**
> - **Primary Custom Domain (SPA + API + WSS, zero-CORS same-origin):** https://krikbuzz-live.afsarai.xyz *(Let's Encrypt cert `YE2`, valid until Mar 27 2027)*
> - **Azure Fallback Hostname:** https://krikbuzz-live-api.eastasia.cloudapp.azure.com *(same Caddy container & DB)*
> - **DNS Status:** `krikbuzz-live.afsarai.xyz` → `CNAME krikbuzz-live-api.eastasia.cloudapp.azure.com` → `20.205.127.183` (no parking wildcard; currently delegated to `ns-uk/usa/canada.topdns.com`). Cloudflare Free zone `afsarai.xyz` is cleaned & identically configured (DNS-only CNAME, TTL Auto; assigned NS `kellen.ns.cloudflare.com`, `nicole.ns.cloudflare.com`).
> - **Health / Readiness:** `/api/health` (`200`), `/api/health/ready` (`200`, PostgreSQL `1.9–2.6 ms`, Alembic `20261226_0006`, simulator `leader`)
> - **Verified 50-client WSS + 10 mid-run reconnects on `https://krikbuzz-live.afsarai.xyz`:** `50/50` exact match, `0` duplicates, `0` missing events, `0` errors, `p50=20.35 ms`, `p95=33.64 ms`, `p99=36.23 ms`, `max=36.52 ms`
> - **LLM Providers on Azure `eastasia`:** OpenRouter (`recursive/flint-v1.1:free`) verified live `source: "llm"` for *Ask the Match* (Groq & Gemini keys are valid locally but geo-restricted from Hong Kong egress; commentary uses non-blocking template fallback cleanly when free model latency exceeds the 4s budget).
> - **Backups & Budget:** Daily `backup_db.sh` cron (`03:15 UTC`, 7-day retention) with verified `pg_restore` round-trip; `krikbuzz-live-budget-80` (\$80/mo alert at 50% & 80%).
> - **Optional remaining:** Automated Playwright CI, Redis Pub/Sub (`G1`), PWA offline cache (`B1`), and Web Push (`B2`). See [Current Project Status](#current-project-status).

---

## About the Project

India watches cricket on its phone. When a wicket falls or a six clears the rope, fans expect the scoreboard to update together in **under a second** — and anyone whose mobile network drops in a tunnel or crowded train should catch up **without missing a single ball**.

**Krikbuzz Live** is designed for the **India AI Open by AccioJob — Round 2 (Full Stack Developer · Build)** challenge. Rather than rendering static scores behind a polling loop, the architecture centers on five engineering problems:

- **Deterministic live scoring:** Legal vs. illegal deliveries (`wide`, `no_ball`, `bye`, `leg_bye`), over math (`X.Y`), run rates, and running score snapshots computed atomically in PostgreSQL.
- **Race-free real-time delivery:** Native WebSocket fan-out targeting **under 1 second** across **50+ concurrent clients**, paired with a `BUFFERING → DRAINING → LIVE` replay handoff so reconnecting fans never drop or duplicate a delivery.
- **Server-enforced fan engagement:** Race-safe over-run predictions (`0-5`, `6-10`, `11+`), live leaderboard settlement, and rate-limited (`5 / 10s`), AI-moderated match chat (`HTTP 422` on abuse).
- **Grounded, non-blocking AI under free-tier limits:** Async ball commentary that never stalls the live feed, SQL-grounded *Ask the Match* Q&A that refuses unsupported questions, and quota protection built for a 24/7 looping demo match.
- **₹0 target hosting through 31 January 2027:** Research-backed infrastructure planning covering a 40-day continuous uptime window without hidden trial expirations or sleep traps.

---

## Core Features

Status distinguishes **Implemented** slices from **Planned** features not yet built.

| # | Feature | Tier | Key Planned Behavior | Status |
|---:|---|---|---|---|
| 1 | **Real-time live scoreboard** | M2 / M3 | Runs, wickets, legal-ball overs (`X.Y`), CRR, target, RRR, derived strictly from persisted deliveries | Implemented & Merged (`c191216`) *(Cloud Deploy Pending)* |
| 2 | **Ball-by-ball commentary feed** | M2 / M3 / M6(a) | Ordered delivery log with batter, bowler, extras, wickets, running score, and filter pills (`All`, `4s/6s`, `Wickets`, `Extras`) | Implemented & Merged (`0f0fd80`) *(Live LLM Key Pending)* |
| 3 | **WebSocket-powered live updates** | M3 | Native `/ws?matchId=<id>&since=<seq>` JSON fan-out targeting `< 1s` latency across 50+ concurrent clients | Implemented & Merged *(50 WS max `29.71 ms` loopback)* |
| 4 | **Gap-free reconnection & replay** | M3 | Persist-before-broadcast with monotonic `seq`, `since=<seq>` catch-up, FIFO chunk-drain, and client gap self-healing | Implemented & Merged *(Cloud `wss://` Pending)* |
| 5 | **Over-run predictions** | M4 | Predict `0-5`, `6-10`, or `11+` before ball 1 (incl. `wide`/`no_ball`); `FOR SHARE` lock + `UNIQUE` constraint; atomic `10` / `3` / `0` settlement | Implemented & Merged (`490ee9c`) |
| 6 | **Live fan leaderboard** | M4 | Deterministic SQL ranking (`points`, exact hits, adjacent hits, earliest exact timestamp, `user_id`), zero PII, optional `?cycle=` | Implemented & Merged (`490ee9c`) |
| 7 | **Realtime fan chat** | M5 | Persistent per-match chat broadcast over WebSocket with server-enforced `5 messages / 10s` sliding-window limit (`HTTP 429` + `Retry-After`) | Implemented & Merged (`6d9836d`) |
| 8 | **AI-powered chat moderation** | M5 | Two-layer pipeline (homoglyph-folding filter + LLM safeguard) blocking abuse with `HTTP 422` before persistence or broadcast | Merged (`6d9836d`) *(Live LLM Key Pending)* |
| 9 | **AI-generated ball commentary** | M6(a) | One grounded line per ball generated asynchronously via bounded `asyncio.Queue` + cache — never blocks score updates | Implemented & Merged (`0f0fd80`) *(Live LLM Key Pending)* |
| 10 | **Grounded *Ask the Match*** | M6(b) | Four-stage SQL fact retrieval + constrained LLM phrasing + numeric verifier + explicit refusal for unsupported queries | Implemented & Merged (`0f0fd80`) *(Live LLM Key Pending)* |
| 11 | **Mobile-first responsive UI** | M7 | Single React PWA (`360px` mobile bottom tabs + `≥1024px` desktop grid), loading/empty/error/reconnect states, ARIA & keyboard support | Core M3–M6 Tabs Live *(PWA Offline B1 Planned)* |
| 12 | **PWA & offline scoreboard** | Bonus (B1) | `vite-plugin-pwa` (`injectManifest`) + Workbox + IndexedDB snapshot displaying last saved score with an honest offline banner | Planned |
| 13 | **Wicket push notifications** | Bonus (B2) | Standards-based Web Push (RFC 8030 + VAPID via `pywebpush`) with SSRF endpoint allowlist and `404`/`410` auto-pruning | Planned |

**Additional planned enhancements** (documented, prioritized after M1–M7):
- **G1 — Multi-instance WebSocket scaling:** Optional `RedisPubSubBroker` behind an `EventBroker` interface (`docker compose --profile scale`).
- **G2 — AI innings summary:** Three evidence-linked highlights persisted in `innings_summaries` when an innings ends.
- **B3 — Voice *Ask the Match*:** Browser `Web Speech API` deferred last — only if core + B1 + B2 + G2 are verified live first.

<p align="center">
  <img src="docs/assets/krikbuzz-ui-concept.svg" alt="Planned wireframe concept of the Krikbuzz Live desktop match centre and mobile PWA interface — not yet implemented" width="100%" />
</p>
<p align="center">
  <sub><em>Wireframe concept only — application UI is not yet implemented. Illustrative values (<code>18/0</code>, <code>1.5 ov</code>, <code>seq 11</code>) match the example WebSocket payload in <a href="docs/06-websocket-and-realtime-design.md">docs/06-websocket-and-realtime-design.md</a>; tab layout matches <a href="docs/08-frontend-and-pwa-design.md">docs/08-frontend-and-pwa-design.md</a>.</em></sub>
</p>

---

## Technology Stack

> **Implemented now:** React 19 + Vite + TypeScript + Vanilla CSS design tokens + React Router + TanStack Query + `lucide-react`, Python 3.12 + FastAPI + Uvicorn + Pydantic v2 + `uv`, SQLAlchemy 2.0 (async / `asyncpg`) + Alembic, PostgreSQL 16 (Docker Compose), Argon2id + pinned `HS256` PyJWT, native FastAPI WebSockets + `InMemoryBroker`, advisory-locked demo simulator, Ruff, Pytest, `ws_load_test.py`, and ESLint. Remaining items (PWA, AI, Push, Redis Pub/Sub G1, Playwright CI, Caddy/cloud hosting) are **planned** for future slices.

| Layer | Technologies | Rationale / Status |
|---|---|---|
| **Frontend** | React 19, Vite 8, TypeScript, Vanilla CSS design tokens, `lucide-react` | Fast SPA build, dark stadium palette, live Match Centre & Admin Simulator UI *(Implemented)* |
| **State & Routing** | React Router 7, TanStack Query 5; Zustand *(Optional / Planned)* | REST caching + `useMatchStream` native WS hook live *(Implemented)* |
| **PWA & Offline** | `vite-plugin-pwa` (`injectManifest`), Workbox 7.4.1, IndexedDB (`idb`) | Custom `push` / `notificationclick` service worker + offline scoreboard snapshot *(Planned)* |
| **Backend** | Python 3.12, FastAPI, Uvicorn, Pydantic v2, `httpx`, `uv` | Typed REST contracts, native async support, runtime `httpx` for LLM moderation adapter, structured JSON logging *(Implemented)* |
| **ORM & Migrations** | SQLAlchemy 2.0 (async / `asyncpg`), Alembic | Explicit `Mapped[T]` typing, deterministic naming conventions, revisions `0001`–`0006` *(Implemented)* |
| **Database** | PostgreSQL 16 (`postgres:16-alpine` in Docker Compose) | Real ACID DB wired via `DATABASE_URL`, row locks (`FOR UPDATE`/`FOR SHARE`) & advisory locks *(Implemented)* |
| **Realtime & Scale-Out** | Native FastAPI WebSockets (`Starlette` / RFC 6455); **Redis 7 / Valkey** *(optional G1)* | Exact raw JSON `/ws?matchId=<id>&since=<seq>` + FIFO chunk-drain replay & `prediction_scored` *(Implemented)* |
| **Auth & Security** | `pwdlib[argon2]` (`0.4.2`, Argon2id), `PyJWT` (`2.15.1`, `HS256` pinned), `email-validator` | Official FastAPI security stack; semaphore-bounded hashing + in-process rate limiting *(Implemented)* |
| **AI Layer** | `LLMOrchestrator` (Groq → Gemini Flash-Lite → OpenRouter → templates) + circuit breakers + `AIWorker` | Implemented & tested w/ `MockTransport`; live provider keys unset *(template fallback active)* |
| **Push Notifications** | `pywebpush` + VAPID (RFC 8030) | Zero-cost standards-based browser push without FCM account lock-in *(Planned)* |
| **Infrastructure** | Docker Compose *(Live locally)*; `deploy/Caddyfile`, `docker-compose.prod.yml`, backup/restore scripts, `.github/workflows/ci.yml` *(CI Green on PR #6)* | Local `db` + `api` healthy at `20261226_0006`; cloud VM provisioning blocked on credentials |
| **Testing & Lint** | Pytest, `pytest-asyncio`, HTTPX, `uvicorn`+`websockets`, Ruff, ESLint, `tsc`, `ws_load_test.py`, `m4_benchmark.py` *(Implemented)*; Playwright CI *(Planned)* | M6 gate: `201/201` passed (`25.48s`, `0` warnings), 50-WS loopback `max 48.65 ms`, frontend checks `0` errors |

---

## High-Level System Architecture

Krikbuzz Live is proposed as a **modular monolith**: one async FastAPI backend organized into clear domain slices (`auth`, `matches`, `scoring`, `simulator`, `realtime`, `predictions`, `chat`, `ai`, `notifications`), paired with a single responsive React PWA, PostgreSQL as the sole source of truth, and an **optional** Redis Pub/Sub broker for horizontal WebSocket scale-out (G1).

```mermaid
flowchart LR
    subgraph Clients["Fan & Admin Clients"]
        PWA["React + Vite PWA<br/>(Desktop & Mobile)"]
        SW["Service Worker<br/>(Workbox Offline + Push)"]
        EVAL["Automated Evaluator<br/>(50 WS Clients + REST)"]
    end

    subgraph Edge["Edge & TLS (Proposed)"]
        CF["Cloudflare Pages<br/>(Static SPA Assets)"]
        CADDY["Caddy 2 Proxy<br/>(Auto HTTPS + WSS)"]
    end

    subgraph Backend["FastAPI Modular Monolith (Docker)"]
        API["REST API Routers<br/>(Auth, Matches, Predict, Chat, Ask, Admin)"]
        SIM["Ball Simulator<br/>(Advisory Lock Leader)"]
        SCORE["Cricket Scoring Engine<br/>(Legal Balls, RR, Settlement)"]
        WSHUB["WebSocket Hub<br/>(BUFFERING, DRAINING, LIVE)"]
        BROKER["EventBroker Interface<br/>(InMemory | RedisPubSub)"]
        AI["AI Orchestrator<br/>(Async Queue + Adapter + Verifier)"]
        PUSH["Web Push Dispatcher<br/>(pywebpush + VAPID)"]
    end

    subgraph Data["Persistence & Optional Broker"]
        PG[("PostgreSQL 16/17<br/>Source of Truth")]
        REDIS[("Redis 7 / Valkey<br/>(Optional — G1 Scale-Out)")]
    end

    subgraph External["External Free-Tier Services"]
        LLM["LLM Providers<br/>(Groq, Gemini, Fallback)"]
        PUSHSVC["Browser Push Relays<br/>(FCM / Mozilla / APNs)"]
    end

    PWA -->|"HTTPS Static"| CF
    PWA <-->|"HTTPS REST + WSS"| CADDY
    EVAL <-->|"HTTPS REST + WSS"| CADDY
    CADDY --> API
    CADDY --> WSHUB

    SIM --> SCORE
    API --> SCORE
    SCORE -->|"ACID TX + Row Lock"| PG
    API --> PG
    WSHUB -->|"Replay SELECT"| PG
    SCORE -->|"After Commit"| BROKER
    API -->|"Approved Chat / Scored"| BROKER
    BROKER <-->|"Optional G1"| REDIS
    BROKER --> WSHUB

    SCORE -.->|"Non-blocking Enqueue"| AI
    API -->|"Ask / Moderation"| AI
    AI <-->|"Cache & Logs"| PG
    AI -->|"Timeout + Fallback"| LLM
    AI -.->|"Commentary Event"| BROKER

    SCORE -.->|"Async Wicket Alert"| PUSH
    PUSH --> PG
    PUSH -->|"RFC 8030 VAPID"| PUSHSVC
    PUSHSVC -.->|"Push Receive"| SW
```

> **Note on Redis:** Redis is **not** required for the initial single-instance deployment. By default, `EventBroker` uses `InMemoryBroker` inside the single FastAPI worker; `RedisPubSubBroker` activates only when `REDIS_URL` is set (Compose `--profile scale` for G1).

### Component Responsibilities

| Component | Primary Responsibility |
|---|---|
| **React + Vite PWA** | Responsive desktop/mobile UI, `useMatchSocket` reconnect hook, IndexedDB offline snapshot, and service worker (`sw.ts`) for offline shell and Web Push |
| **Caddy 2 Proxy** | Automatic Let's Encrypt HTTPS, native WebSocket upgrade (`wss://`), compression, security headers, and `token=` query-string log redaction |
| **Auth & RBAC (`auth/`)** | Signup/login/me, Argon2id hashing, pinned `HS256` JWT, server-side `get_current_user` and `require_admin` checks (never UI-only) |
| **Cricket Scoring Engine (`scoring/`)** | Pure deterministic math (legal vs. extra balls, `X.Y` overs, CRR/RRR, prediction buckets) + ACID `record_delivery()` transaction |
| **Ball Simulator (`simulator/`)** | Always-live `demo` T10 loop (`≥ 1 ball / 3s`, looping infinitely), guarded by PostgreSQL advisory lock so only one leader bowls |
| **WebSocket Hub (`realtime/`)** | Anonymous-friendly `/ws` room fan-out, pre-serialized broadcast into bounded per-client queues (`128`), heartbeats, slow-client eviction (`4008`) |
| **AI Orchestrator (`ai/`)** | Bounded `asyncio.Queue` commentary worker, cache + budget tracker, 4-stage Ask grounding verifier, moderation adapter, G2 summary generator |
| **Web Push Dispatcher (`notifications/`)** | VAPID config, SSRF-validated subscription CRUD, async wicket notification fan-out, automatic `404`/`410` endpoint pruning |
| **PostgreSQL 16/17** | Single source of truth for all 11 tables (`7 of 11` live through `chat_messages`), monotonic `matches.current_seq`, prediction uniqueness, replay history, and Ask aggregations |
| **Redis 7 / Valkey** *(optional G1)* | At-most-once Pub/Sub fan-out across 2+ API instances and distributed rate limiting in multi-instance mode |

*Why not microservices, Kafka, or Kubernetes?* A solo build window, ₹0 hosting budget, and 50–500 concurrent client target make a modular monolith far simpler, cheaper, and easier to reason about during the 20-minute AI walkthrough — while clean domain slices preserve future extraction boundaries.

---

## How Real-Time Updates Work

Every delivery strictly follows **persist-before-broadcast**. When a client drops off and reconnects, a naive "query DB, then subscribe" server loses balls that commit between the two steps; a naive "subscribe, then query" server sends duplicates or out-of-order balls.

Krikbuzz Live closes that race with a per-connection **`BUFFERING → DRAINING → LIVE`** state machine:

<p align="center">
  <img src="docs/assets/krikbuzz-replay-timeline.svg" alt="Timeline showing client receiving seq 10, disconnecting while server persists seq 11 to 14, reconnecting with since=10, replaying 11 to 14 in order, and resuming live at 15 and 16" width="100%" />
</p>

```mermaid
sequenceDiagram
    participant Sim as Ball Simulator
    participant SC as Scoring Engine
    participant DB as PostgreSQL
    participant Hub as WebSocket Hub
    participant Buf as Client Buffer
    participant Fan as Fan Client

    Sim->>SC: Generate delivery (match="demo")
    SC->>DB: BEGIN TX — SELECT matches FOR UPDATE
    DB-->>SC: current_seq=10
    SC->>DB: INSERT delivery seq=11 + UPDATE current_seq=11
    SC->>DB: COMMIT (persist before broadcast)
    SC->>Hub: publish(type="ball", seq=11)
    Hub-->>Fan: Live ball seq=11 (target under 1s)

    Note over Fan,DB: Client disconnects after seq=10 — server persists 11, 12, 13, 14

    Fan->>Hub: Reconnect /ws?matchId=demo&since=10
    Hub->>Buf: Step 1 — state = BUFFERING (before DB query)
    Hub->>DB: Step 2 — SELECT deliveries WHERE seq > 10 ORDER BY seq ASC

    Note over Sim,Buf: Ball 15 commits mid-replay!
    Sim->>DB: COMMIT seq=15
    Sim->>Hub: publish(type="ball", seq=15)
    Hub->>Buf: Client is BUFFERING — append seq=15 (hold!)

    DB-->>Hub: Rows [11, 12, 13, 14]
    Hub-->>Fan: Step 3 — Replay seq=11, 12, 13, 14 (high_water=14)
    Hub->>Buf: Step 4 — Drain: drop seq <= 14, release seq=15, state = LIVE
    Hub-->>Fan: replay_complete (through_seq=14)
    Hub-->>Fan: Live ball seq=15 (no gap, no duplicate)
```

### Concrete Sequence Trace

```text
Last received sequence: 10
Client disconnects.
Server persists:        11, 12, 13, 14
Client reconnects with: /ws?matchId=demo&since=10
Server replays:         11 -> 12 -> 13 -> 14
Live updates resume:    15 -> 16 -> ...
```

**Why monotonic `seq` + persisted replay matter:**
- **Zero gaps & zero duplicates:** `matches.current_seq` increments under a `SELECT ... FOR UPDATE` row lock (never a shared Postgres `SEQUENCE` that leaves gaps on rollback, and never Redis `INCR` that can drift on crash).
- **Infinite demo loop without breaking `seq`:** Rolling over `demo` increments `cycle_number` and resets scoreboard totals while `seq` keeps growing monotonically.
- **Slow-client isolation:** Each socket writes via its own bounded `asyncio.Queue(maxsize=128)`. A stalled 3G client is evicted cleanly (`4008`) instead of pushing healthy fans past the 1-second target, and simply catches up on reconnect using `since=<lastSeenSeq>`.
- **Defense in depth:** Clients also deduplicate `seq <= lastSeenSeq` and self-heal via `GET /api/matches/:id/balls?since=<lastSeenSeq>` if a live gap is ever detected.

---

## AI-Powered Experience

### Three Core Capabilities (+ G2 Bonus)

| Capability | Execution Model | Grounding & Failure Guarantee |
|---|---|---|
| **AI Ball Commentary** *(M6a)* | Asynchronous via bounded `asyncio.Queue` — emits a follow-up `commentary` WebSocket patch | Generated strictly from structured ball JSON (`batter`, `bowler`, `runs`, `extras`, `score_after`). Post-check rejects fabricated numbers; deterministic templates guarantee text even during LLM outages. |
| **Ask the Match** *(M6b)* | Synchronous 4-stage pipeline on `POST /api/matches/:id/ask` | Never sends user text into raw SQL. Builds `MatchFacts` from parameterized PostgreSQL queries, constrains LLM phrasing, verifies numbers/entities against `MatchFacts`, and explicitly refuses out-of-scope questions (weather, future outcomes, historical records). |
| **AI Chat Moderation** *(M5)* | Synchronous 2-layer filter on `POST /api/matches/:id/chat` (`2.5s` timeout) | Layer 1 normalized profanity/slur/threat filter runs at `0 ms` / `0 tokens`. Layer 2 LLM classifier checks subtle abuse while allowing normal cricket banter (*"terrible bowling!"*). Blocked messages return **`HTTP 422`** and never persist visibly or broadcast. |
| **Innings Summary** *(G2)* | Async once per completed innings | Produces 3 highlights (`≤ 25 words` each) citing `evidence_seq` delivery references; stored in `innings_summaries`. |

### Grounded *Ask the Match* Pipeline

```mermaid
flowchart LR
    Q["User Question"] --> S1["1. Scope & Intent<br/>Classifier (Rules)"]
    S1 -->|"Out of Scope"| REF["Explicit Refusal<br/>(0 LLM Tokens)"]
    S1 -->|"Match Query"| S2["2. Parameterized SQL<br/>MatchFacts Builder"]
    S2 --> S3["3. Constrained LLM<br/>(JSON Facts Only)"]
    S3 --> S4["4. Numeric & Entity<br/>Verifier"]
    S4 -->|"Verified"| OK["Grounded Answer"]
    S4 -->|"Mismatch / Outage"| TPL["Deterministic Template<br/>from MatchFacts"]
```

### Provider Abstraction & Free-Tier Quota Strategy

Research verified on **2026-12-22** showed why a naive 24/7 AI design fails:
- A continuous `demo` match (1 ball every 3s) emits **28,800 balls/day**.
- Observed free-tier daily caps are orders of magnitude smaller (e.g., Groq live headers verified Dec 22 showed `10 RPM / 100 RPD` on `openai/gpt-oss-20b` / `120b` / `qwen/qwen3.8-27b`, tightened from an earlier Dec 13 docs snapshot; OpenRouter `:free` caps at `50 RPD`; Cloudflare Workers AI caps at `10,000 Neurons/day`).

To stay live at ₹0 without breaking during evaluation, the `LLMProvider` orchestrator combines:
- **Fallback chain with circuit breaker:** Groq → Gemini Flash-Lite → OpenRouter / Cloudflare Workers AI → deterministic grounded fallback.
- **Content-addressed caching (`ai_commentary_cache`):** Caches slot-parameterized commentary lines across repeated demo loops (`commentary_source` transparently reports `"llm"`, `"cached_llm"`, or `"template_fallback"`).
- **Active-viewer gating & P0–P4 priority reserve:** Background commentary never starves interactive moderation (P0) or *Ask the Match* (P1).
- **Strict privacy boundary:** Zero user PII (`email`, `user_id`, IP, tokens) is sent to external LLM APIs — critical under unpaid Gemini API terms.

---

## Database Overview

Eleven normalized PostgreSQL tables (**10 of 11 implemented** through migration `20261226_0006` — only optional B2 `push_subscriptions` remains deferred; zero redundant `leaderboard` table). Detailed column definitions, constraints, canonical SQL queries, and retention math live in [`docs/04-database-design.md`](docs/04-database-design.md).

```mermaid
erDiagram
    users ||--o{ predictions : "places"
    users ||--o{ chat_messages : "sends"
    users ||--o{ push_subscriptions : "registers"

    matches ||--o{ innings : "contains"
    matches ||--o{ deliveries : "records"
    matches ||--o{ predictions : "scopes"
    matches ||--o{ over_settlements : "settles"
    matches ||--o{ chat_messages : "hosts"
    matches ||--o{ push_subscriptions : "targets"
    matches ||--o{ innings_summaries : "summarizes"

    innings ||--o{ deliveries : "groups"
    innings ||--o{ predictions : "scopes_context"
    innings ||--o{ over_settlements : "records_settlement"
    innings ||--o| innings_summaries : "summarized_by"

    users {
        uuid id PK
        varchar email UK
        varchar role "fan | admin"
        text password_hash "Argon2id"
    }
    matches {
        varchar id PK "e.g. demo"
        int current_cycle "loop counter"
        bigint current_seq "FOR UPDATE lock"
        boolean simulator_enabled
    }
    innings {
        uuid id PK
        varchar match_id FK
        int cycle_number
        smallint innings_number "1 | 2"
        int total_runs
        smallint wickets
        int legal_balls
    }
    deliveries {
        uuid id PK
        varchar match_id FK
        uuid innings_id FK
        bigint seq "UNIQUE(match_id, seq)"
        smallint over_number
        boolean is_legal
        int cumulative_runs
        varchar commentary_status
    }
    innings_summaries {
        uuid id PK
        uuid innings_id FK
        jsonb highlights "3 cited highlights"
    }
    predictions {
        uuid id PK
        varchar match_id FK
        int cycle_number
        smallint over_number
        uuid user_id FK
        varchar bucket "0-5 | 6-10 | 11+"
        smallint points_awarded "0 | 3 | 10"
    }
    over_settlements {
        uuid id PK
        varchar match_id FK
        uuid innings_id FK
        int cycle_number
        smallint over_number
        bigint trigger_seq "no FK to deliveries"
    }
    chat_messages {
        uuid id PK
        varchar match_id FK
        uuid user_id FK
        text text
        varchar moderation_status
    }
    push_subscriptions {
        uuid id PK
        uuid user_id FK
        text endpoint UK
        boolean is_active
    }
    ai_commentary_cache {
        varchar cache_key PK
        text commentary_text
        int hit_count
    }
    ai_usage_logs {
        bigserial id PK
        varchar task_type
        varchar provider
        varchar status
    }
```

**Key invariants:**
- `UNIQUE (match_id, seq)` guarantees gap-free ascending replay.
- `UNIQUE (match_id, cycle_number, innings_number, over_number, user_id)` prevents duplicate predictions even under concurrent submits.
- `overs_display` is derived from integer legal balls (`legal_balls // 6` and `legal_balls % 6`), never floating-point arithmetic. Wides and no-balls do **not** increment `legal_balls`; byes and leg-byes **do**.

---

## Project Structure

The tree below reflects the **actual repository state** alongside upcoming planned domain slices.

```text
krikbuzz-live/
├── README.md                          # [Exists] Project overview, setup & status
├── .gitignore                         # [Exists] Ignores secrets, .venv, node_modules, dist, dumps
├── .env.example                       # [Exists] Placeholder environment variables template
├── .env.prod.example                  # [Exists] Production environment variables template (no secrets)
├── .github/workflows/ci.yml           # [Exists] Backend (PG16/Ruff/Alembic/Pytest), frontend & ops CI
├── deploy/Caddyfile                   # [Exists] Caddy 2 auto-TLS/WSS reverse proxy + token= redaction
├── docker-compose.yml                 # [Exists] Local PostgreSQL 16 + FastAPI containers
├── docker-compose.prod.yml            # [Exists] Hardened prod Compose (internal DB/API, log rotation, fail-fast secrets)
├── Makefile                           # [Exists] Common dev, migration, lint, test & build targets
├── initial-doc/                       # [Exists] Untouched official competition source docs
│   ├── PROBLEM_STATEMENT.md
│   └── ROUND_2_RULES_AND_BUILD_GUIDE.md
├── docs/                              # [Exists] 17 architecture & planning docs (Draft)
│   ├── assets/                        # [Exists] Hero artwork & vector diagrams
│   └── 01-.. through 16-..            # Complete blueprint (see Documentation table below)
├── backend/                           # [Exists] FastAPI backend (Python 3.12 / uv)
│   ├── pyproject.toml & uv.lock       # Locked backend dependencies, Ruff & Pytest config
│   ├── Dockerfile & .dockerignore     # Multi-stage non-root container image
│   ├── scripts/
│   │   ├── entrypoint.sh              # Runs `alembic upgrade head` + `seed_demo.py` before Uvicorn
│   │   ├── bootstrap_admin.py         # Secure CLI admin provisioning (env / getpass)
│   │   ├── seed_demo.py               # Idempotent canonical `demo` T10 match seeding
│   │   ├── ws_load_test.py            # Async 50-client WS latency & gap/duplicate harness
│   │   ├── m4_benchmark.py            # M4 concurrent POST, lock-boundary, settlement, leaderboard & WS benchmark
│   │   ├── backup_db.sh               # Compressed pg_dump -Fc backup script (7-day retention)
│   │   └── restore_db.sh              # Safe pg_restore verification script
│   ├── alembic.ini & alembic/         # Async runner + 0001..0006 (10 of 11 tables live)
│   ├── app/
│   │   ├── main.py                    # App factory, CORS, request-ID middleware, broker/hub/simulator/moderator/AI lifespan
│   │   ├── models.py                  # Central ORM model registry (10 implemented tables)
│   │   ├── core/                      # config, database, dependencies, exceptions, logging, security, rate_limit
│   │   ├── health/                    # GET /api/health & GET /api/health/ready (with live simulator status)
│   │   ├── auth/                      # User model, schemas, service, RBAC deps, /api/auth/*
│   │   ├── admin/                     # GET /api/admin/status (require_admin + live sim/WS counts)
│   │   ├── matches/                   # Match/Innings/Delivery models, pure scoring.py, service.py, /api/matches/*
│   │   ├── simulator/                 # roster, generator, advisory lock, SimulatorManager, POST /simulate
│   │   ├── realtime/                  # events (ball, prediction_scored, chat, commentary, innings_summary), WebSocketHub, /ws
│   │   ├── predictions/               # Prediction/OverSettlement models, scoring.py, FOR SHARE service, /predictions & /leaderboard
│   │   ├── chat/                      # ChatMessage model, 2-layer moderation (homoglyph + LLM), 5/10s limiter, /chat router
│   │   ├── ai/                        # LLMOrchestrator, grounding/verifier, AIWorker, /ask & /summaries (G2)
│   │   └── (notifications) [Planned — B2]
│   └── tests/                         # [Exists] unit/, contract/, integration/ Pytest suites (201 tests, 0 warnings)
└── frontend/                          # [Exists] React 19 + Vite 8 + TypeScript app
    ├── package.json & package-lock.json
    ├── vite.config.ts                 # Dev server on :5173 + `/api` & `/ws` proxies to :8000
    ├── public/favicon.svg             # Custom cricket-ball seam SVG icon
    └── src/
        ├── styles/                    # tokens.css & global.css (dark stadium + emerald palette)
        ├── config/env.ts              # VITE_API_BASE_URL / VITE_WS_BASE_URL + buildWsUrl()
        ├── types/api.ts               # Shared TypeScript API, auth, match, predictions, WS & simulate contracts
        ├── lib/navigation.ts          # Safe relative `?next=` redirect sanitizer
        ├── api/                       # Centralized fetch client (Retry-After aware) + health, auth, matches, predictions, chat & ai modules
        ├── context/AuthContext.tsx    # Lightweight Bearer JWT session & /api/auth/me revalidation
        ├── hooks/                     # useBackendHealth + useMatchStream (native WS + replay + prediction_scored + chat + commentary + innings_summary)
        ├── data/roadmap.ts            # Honest Live vs Planned module & API contract specs
        ├── components/                # Layout, StatusPill, ProtectedRoute, ErrorBoundary, match/{PredictionsPanel,LeaderboardPanel,ChatPanel,AskPanel}
        └── pages/                     # Home, MatchCentre (live WS + scorecard + G2 summary + Predict + Board + Chat + Ask AI), Login, Signup, Profile, Admin, SystemStatus, FeaturePreview, NotFound
```

---

## Local Development Setup

### Prerequisites

- Docker & Docker Compose (for PostgreSQL 16 and optional containerized API)
- Python 3.12 + [`uv`](https://docs.astral.sh/uv/) (for local backend development and tests)
- Node.js 22+ & `npm` (for frontend development and builds)

### 1. Configure environment

```bash
cp .env.example .env
# Generate a persistent signing secret (required >= 32 chars in staging/production):
# openssl rand -hex 32
```

### 2. Start PostgreSQL and API with Docker Compose

```bash
# Start both PostgreSQL 16 and FastAPI (runs Alembic migrations + idempotent demo seeding on startup)
docker compose up -d --build db api

# Verify containers and endpoints
docker compose ps
curl http://127.0.0.1:8000/api/health
curl http://127.0.0.1:8000/api/health/ready
curl http://127.0.0.1:8000/api/matches
```

`DEMO_SIMULATOR_ENABLED` defaults to `true` in `docker-compose.yml`, so the canonical `demo` T10 match begins bowling immediately (~1 ball / 3 seconds). Interactive OpenAPI docs are available at `http://localhost:8000/docs` (ReDoc at `/redoc`).

### 3. Provision an administrator account (optional, manual)

No default admin is auto-seeded. Provision one securely via env vars or interactive `getpass`:

```bash
# Local (interactive prompt or ADMIN_EMAIL/ADMIN_PASSWORD env vars)
make bootstrap-admin

# Or inside Docker Compose
ADMIN_EMAIL=admin@example.com ADMIN_PASSWORD='your-strong-password' \
  docker compose exec -e ADMIN_EMAIL -e ADMIN_PASSWORD api python scripts/bootstrap_admin.py
```

### 4. Run backend locally (hot reload)

```bash
docker compose up -d db
cd backend
uv sync
uv run alembic upgrade head
uv run python scripts/seed_demo.py   # Or: make seed-demo (idempotent; never resets a running match)
uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### 5. Run frontend locally

```bash
cd frontend
npm install
# Cross-origin mode (matches .env.example and verifies CORS):
VITE_API_BASE_URL=http://localhost:8000 VITE_WS_BASE_URL=ws://localhost:8000 npm run dev
# Or leave both empty to proxy /api and /ws -> http://127.0.0.1:8000 via Vite:
# VITE_API_BASE_URL="" VITE_WS_BASE_URL="" npm run dev
```

Open `http://localhost:5173`. Visit `/matches/demo` for the live WebSocket scoreboard and scorecard, and `/signup`, `/login`, `/profile`, `/admin` (live simulator controls), and `/system` to exercise auth, RBAC, and health checks.

### 6. Database migrations

```bash
cd backend
uv run alembic current          # Check applied revision (20261226_0006 head)
uv run alembic upgrade head     # Apply migrations
uv run alembic downgrade 20261226_0005  # Verify M6 migration rollback
```

### 7. Lint, test, and build checks

```bash
# Backend
cd backend
uv run ruff check app tests alembic scripts
uv run ruff format --check app tests alembic scripts
uv run pytest -v

# Frontend
cd frontend
npm run typecheck
npm run lint
npm run build
```

You can also use the root `Makefile` shortcuts (`make db-up`, `make api-up`, `make migrate`, `make seed-demo`, `make bootstrap-admin`, `make backend-test`, `make backend-lint`, `make frontend-check`, `make check`).

---

## Zero-Cost Deployment Strategy

The Round 2 rules require keeping the live link running from submission through **31 January 2027** (~40 calendar days from 22 Dec 2026) at a target cost of **₹0**.

### Proposed Primary Architecture *(Option A — Pending Owner Confirmation)*

| Component | Proposed Service | Free-Tier Reality Check (Verified 2026-12-22) |
|---|---|---|
| **Frontend (SPA/PWA)** | **Cloudflare Pages** | Always Free, unlimited static bandwidth, 500 builds/mo, no card required |
| **Backend, DB & TLS** | **Oracle Cloud Always Free VM** + DuckDNS + Caddy 2 | Persistent VM (no sleep) + 200 GB block storage pool + 10 TB egress/mo. **Ampere A1 was halved June 2026 to 2 OCPU / 12 GB RAM**; card verification required |
| **Database** | **PostgreSQL 16/17** (Docker volume on VM) | Avoids Render Free Postgres's **30-day expiry** and fits 40 days of deliveries (~460–630 MB unpruned) comfortably |
| **Optional Pub/Sub (G1)** | **Redis 7 / Valkey** (internal container) | Enabled only under `--profile scale` for 2-instance testing |
| **AI APIs** | **Groq + Gemini Flash-Lite + OpenRouter / CF AI** | Strict daily quotas; protected via caching, gating, priority reserve, and grounded templates |

*Runner-up alternative:* **Option C (Single OCI VM)** serves built frontend assets from Caddy on the same origin, eliminating CORS complexity at the cost of no global Cloudflare CDN.

### Honest Free-Tier Risks & Eliminated Options

- **No 24/7 uptime SLA:** Free hosting tiers carry zero uptime guarantees. External health monitoring (`GET /api/health/ready`) and daily off-VM `pg_dump` backups are planned as safeguards.
- **OCI constraints:** Ampere A1 capacity shortages (*"Out of host capacity"*) can occur — a tuned `VM.Standard.E2.1.Micro` (1 GB RAM + 2 GB swap) fallback is documented in [`docs/09-deployment-and-infrastructure.md`](docs/09-deployment-and-infrastructure.md). Oracle also enforces a **7-day idle reclamation policy** if p95 CPU, network, and (A1) memory all stay under 20%.
- **Why other free tiers were rejected as primary:** Render Free Postgres expires in **30 days** (< 40-day window) and free web services sleep after 15 min inbound idle; Neon Free (`100 CU-h/mo`) exhausts mid-month under a 24/7 3-second simulator (`~180 CU-h/mo`); Railway Free (`$5/mo` credit) is consumed by 500 MB always-on RAM alone; Vercel Hobby caps WebSockets at `300s`.

---

## Security & Engineering Principles

- **Modern auth stack:** Argon2id password hashing (`pwdlib[argon2]`, semaphore-bounded in threadpool) and `PyJWT` with `HS256` explicitly pinned — avoiding `passlib` and `python-jose` (`CVE-2026-85394`).
- **Server-enforced RBAC:** Public signup hardcodes `role="fan"`. Privileged routes (`POST /api/matches/:id/simulate`, metrics) run `require_admin` with a fresh DB role/active check — hiding UI buttons is never security.
- **Input & query hygiene:** Strict Pydantic v2 field bounds, 100% parameterized SQLAlchemy queries, React safe rendering (zero `dangerouslySetInnerHTML`), strict CORS allowlist, and CSP / security headers.
- **Rate limiting (eval-safe):** `5 / 10s` sliding window on chat (`HTTP 429`), auth/ask throttling, and a `100` concurrent WS connection cap per IP so 50-client automated evaluation from one IP succeeds cleanly.
- **Web Push SSRF protection:** Authenticated subscriptions restricted to HTTPS on an allowlist of official browser push relays (`fcm.googleapis.com`, `updates.push.services.mozilla.com`, `*.push.apple.com`, `*.notify.windows.com`) with redirects disabled.
- **Secrets & network isolation:** `.env` and VAPID private keys excluded from Git; PostgreSQL/Redis bound strictly to the internal Docker network; Caddy redacts `token=` query params from logs.
- **Core architecture discipline:** Modular monolith, persist-before-broadcast, gap-free WebSocket replay, grounded AI verification, and test-driven verification against real PostgreSQL (no fabricated pass rates or benchmark claims).

---

## Development Roadmap

Planned 12-phase execution sequence from [`docs/12-development-roadmap.md`](docs/12-development-roadmap.md):

- [x] Initial repository analysis and foundation blueprint
- [x] **M1 Authentication, Users DB & RBAC (Merged PR #2, `1a21354`):** `users` table (`20261223_0002`), Argon2id + pinned `HS256` JWT, signup/login/me, rate limiting (hardened per-key window & `max_keys` bound), `bootstrap_admin.py`, `GET /api/admin/status`, and React auth flows
- [x] **M2 Cricket Delivery Model & Deterministic Scoring Engine (Merged PR #3, `ae707c9`):** `matches`/`innings`/`deliveries` tables (`20261225_0003`), pure scoring engine (with MCC `no_ball` bowler penalty fix), `SELECT ... FOR UPDATE` monotonic sequencing, `history_truncated` fix, and `GET /api/matches`, `/:id`, `/:id/balls?since=`, `/:id/scoreboard`
- [ ] **Phase 1 (Partially complete):** Local Docker Compose (`db` + `api`), `.env.example`, `.gitignore`, health/readiness, and React shell merged on `main` (`8cc2704`); cloud VM + Caddy provisioning pending
- [x] **M3 Looping `demo` ball simulator & admin control API (Merged PR #4, `c191216`):** idempotent `seed_demo.py`, PostgreSQL advisory-locked `SimulatorManager`, cycle rollover preserving monotonic `seq`, `POST /api/matches/{match_id}/simulate` (`require_admin`), and Admin Simulator Console
- [x] **M3 WebSocket hub & gap-free replay locally (Merged PR #4, `c191216`; cloud deploy pending):** native `/ws?matchId=<id>&since=<seq>`, `InMemoryBroker`, FIFO chunk-drain `BUFFERING → DRAINING → LIVE` replay, slow-client eviction (`4008`), heartbeat `25s`, 50-WS loopback benchmark (`max 29.71 ms`), live React Match Centre, and desktop/mobile browser E2E
- [x] **M4 Over-run predictions, atomic settlement & live leaderboard (Merged PR #5, `490ee9c`):** `predictions` + `over_settlements` (`20261225_0004`), `FOR SHARE` locking, `ON CONFLICT DO NOTHING` settlement (`10 / 3 / 0`), `20/60s` per-`user_id` limit, atomic `func.count().over()` leaderboard (`3e6009f`), `prediction_scored` WS event, `PredictionsPanel` / `LeaderboardPanel`, `m4_benchmark.py`
- [x] **M5 Fan chat, `5 / 10s` rate limiting & 2-layer moderation (Merged PR #6, `6d9836d`):** `chat_messages` (`20261226_0005`), homoglyph folding & LLM outage tests (`d402d1d`), CI green (`51963054168`), prod Caddy/Compose configs, verified backup/restore drill
- [x] **M6 AI commentary, grounded *Ask the Match* & G2 innings summary (`feat/ai-commentary-ask-match`, PR #7 pending):** `ai_commentary_cache`, `innings_summaries`, `ai_usage_logs` (`20261226_0006`, `10 of 11` tables live), `LLMOrchestrator` (`groq → gemini → openrouter`), bounded `AIWorker`, Stage 4 numeric verifier, `AskPanel` UI *(live external LLM key pending)*
- [ ] Full frontend feature integration, PWA offline scoreboard (B1), Web Push alerts (B2), and optional Redis G1
- [ ] Full evaluation testing, 50-client live **public `wss://`** verification, final deployment, and walkthrough prep

---

## Documentation

### Official Competition Sources (Untouched)

| Document | Description |
|---|---|
| [`initial-doc/PROBLEM_STATEMENT.md`](initial-doc/PROBLEM_STATEMENT.md) | Transcribed official problem statement, required REST/WS contract, M1–M7, G1–G2, bonus items, and point rubric |
| [`initial-doc/ROUND_2_RULES_AND_BUILD_GUIDE.md`](initial-doc/ROUND_2_RULES_AND_BUILD_GUIDE.md) | Official Round 2 rules, FAQs, 50/50 walkthrough scoring, deadline discrepancy notes, and build guidance |

### Architecture & Engineering Blueprint (`docs/` — Draft Reference)

| # | Document | Focus |
|---:|---|---|
| 00 | [`docs/README.md`](docs/README.md) | Documentation index, reading order, dependency graph, and research fact-checks |
| 01 | [`docs/01-requirements-analysis.md`](docs/01-requirements-analysis.md) | Requirements matrix (M1–M7, G1–G2, B1–B3), FR/NFR, and conflicts |
| 02 | [`docs/02-system-architecture.md`](docs/02-system-architecture.md) | Modular monolith topology, module boundaries, end-to-end flows, trade-offs |
| 03 | [`docs/03-technology-stack-and-decisions.md`](docs/03-technology-stack-and-decisions.md) | Stack comparisons, verified Dec 2026 free-tier limits, CVEs, citations |
| 04 | [`docs/04-database-design.md`](docs/04-database-design.md) | 11-table PostgreSQL ER diagram (`7 of 11` live incl. `chat_messages`), constraints, SQL queries, loop model, Alembic `0001`–`0005` |
| 05 | [`docs/05-api-specification.md`](docs/05-api-specification.md) | Required REST contract (M1–M5 live) + additive extensions, schemas, status codes |
| 06 | [`docs/06-websocket-and-realtime-design.md`](docs/06-websocket-and-realtime-design.md) | Subscribe-buffer-replay-drain protocol, FIFO chunk-drain, `prediction_scored`, `chat`, Redis Pub/Sub (G1) |
| 07 | [`docs/07-ai-system-design.md`](docs/07-ai-system-design.md) | Provider adapter, quota math, commentary cache, Ask grounding, moderation |
| 08 | [`docs/08-frontend-and-pwa-design.md`](docs/08-frontend-and-pwa-design.md) | React/Vite design, routes, state, Workbox PWA, Web Push |
| 09 | [`docs/09-deployment-and-infrastructure.md`](docs/09-deployment-and-infrastructure.md) | ₹0 hosting comparison, OCI + Cloudflare Pages blueprint, Caddy, backups |
| 10 | [`docs/10-security-design.md`](docs/10-security-design.md) | Argon2id, PyJWT, RBAC, CORS, rate limits, SSRF protection, secrets |
| 11 | [`docs/11-testing-and-quality-assurance.md`](docs/11-testing-and-quality-assurance.md) | Evaluation-mapped test matrix & real M1–M5 / benchmark / backup-drill results |
| 12 | [`docs/12-development-roadmap.md`](docs/12-development-roadmap.md) | 12-phase execution schedule, dependencies, acceptance criteria, cut-line |
| 13 | [`docs/13-project-directory-structure.md`](docs/13-project-directory-structure.md) | Monorepo layout blueprint and vertical domain slice rationale |
| 14 | [`docs/14-ai-walkthrough-preparation.md`](docs/14-ai-walkthrough-preparation.md) | 20-minute walkthrough prep: replay proof, grounding, 100k scaling bottlenecks |
| 15 | [`docs/15-architecture-decision-records.md`](docs/15-architecture-decision-records.md) | ADR-001 through ADR-012 + 10 open decisions awaiting approval |
| 16 | [`docs/16-validation-report.md`](docs/16-validation-report.md) | Cross-document audit checklist, R-01..R-14 Risk Register, verified M3 fixes, sign-off items |

---

## Competition

Built for **India AI Open by AccioJob — Round 2 (Full Stack Developer · Build · Solo)**.

The challenge evaluates building an always-live, mobile-first cricket match centre backed by WebSockets, deterministic scoring, fan engagement, and grounded AI — tested on a live public URL and followed by a **15–20 minute AI walkthrough** of the codebase.

| Rubric Area | Points |
|---|---:|
| Realtime (50 WS clients `< 1s` + reconnect replay) | 20 |
| AI features (grounded commentary, *Ask the Match*, guardrails) | 18 |
| Predictions and leaderboard | 15 |
| Engineering (tests, docs, commits, responsive UX) | 15 |
| Live feed and data model | 12 |
| Auth and roles | 10 |
| Fan chat (realtime, rate limit, `HTTP 422` moderation) | 10 |
| Bonus (PWA offline, Web Push wickets, Voice Ask) | +30 *(capped at 100 total)* |

> **Final Round 2 weighting:** `50%` live deployed project + `50%` AI walkthrough.
> **Deadline note:** Source screenshots and pages show a discrepancy between **26 Dec** and **27 Dec 2026 (11:59 PM IST)**; planning targets the conservative **26 Dec** cutoff pending portal confirmation.

---

## Current Project Status

**Current phase: M1–M5 Merged (`main` @ `6d9836d`) + M6 AI Commentary, Grounded Ask & G2 Summary (`feat/ai-commentary-ask-match` — PR #7 pending)**

- **Implemented:**
  - Foundation (merged on `main` at `8cc2704`): `.gitignore`, `.env.example`, `docker-compose.yml`, `Makefile`, FastAPI app factory, structured JSON logs, centralized error envelope, CORS, async SQLAlchemy 2.0 `Base`, Alembic baseline `20261223_0001`, `/api/health`, `/api/health/ready`, React 19 + Vite shell with live connectivity indicator and `/system`.
  - M1 Auth & Users DB (merged via PR #2 at `1a21354`): `users` ORM model + migration `20261223_0002`, `pwdlib[argon2]`, pinned `HS256` `PyJWT`, hardened in-process `SlidingWindowRateLimiter`, `POST /api/auth/signup`, `POST /api/auth/login`, `GET /api/auth/me`, `GET /api/admin/status`, `backend/scripts/bootstrap_admin.py`, and React `/login`, `/signup`, `/profile`, `/admin` UI.
  - M2 Delivery Model & Scoring Engine (merged via PR #3 at `ae707c9`): `matches`, `innings`, `deliveries` ORM models + migration `20261225_0003`, pure deterministic `app/matches/scoring.py` (including MCC Law 21 `no_ball` bowler penalty fix), transactional `SELECT ... FOR UPDATE` delivery persistence, `history_truncated` fix for `since=0`, and `GET /api/matches`, `GET /api/matches/:id`, `GET /api/matches/:id/balls?since=<seq>`, `GET /api/matches/:id/scoreboard`.
  - M3 Live Simulator, WebSocket Hub & Frontend Integration (merged via PR #4 at `c191216`): idempotent `backend/scripts/seed_demo.py`, advisory-locked `SimulatorManager` (cycle rollover preserving monotonic `seq`), `POST /api/matches/{match_id}/simulate` (`require_admin`), `InMemoryBroker` (`--workers 1`), `WebSocketHub` with FIFO chunk-drain `BUFFERING → DRAINING → LIVE` replay (`4008` slow-client eviction, `25s` heartbeat, `100` per-IP cap), `uvicorn`+`websockets` test migration (0 warnings), `backend/scripts/ws_load_test.py`, live React `MatchCentrePage`, and Admin Simulator Controls.
  - M4 Over-Run Predictions & Live Leaderboard (merged via PR #5 at `490ee9c`, incl. `3e6009f`): `predictions` + `over_settlements` ORM models + migration `20261225_0004`, `backend/app/predictions/` (`4` SQL round-trips on submit, `FOR SHARE` lock check, atomic `ON CONFLICT DO NOTHING` settlement, `20/60s` per-`user_id` limit, atomic `func.count().over()` leaderboard), `prediction_scored` WS event, `PredictionsPanel` / `LeaderboardPanel` UI, and `backend/scripts/m4_benchmark.py`.
  - M5 Fan Chat, CI & Prod Ops (merged via PR #6 at `6d9836d`, incl. `d402d1d`): `chat_messages` (`20261226_0005`), homoglyph folding, full LLM outage policy tests, `5 / 10s` `429` + `Retry-After`, `422` moderation, WS `chat`, `ChatPanel`, `deploy/Caddyfile`, `docker-compose.prod.yml`, `.env.prod.example`, `backup_db.sh`/`restore_db.sh`, and `.github/workflows/ci.yml` (**CI run `51963054168` green**).
  - M6 AI Commentary, Grounded *Ask the Match* & G2 Innings Summary (`feat/ai-commentary-ask-match`): `ai_commentary_cache`, `innings_summaries`, `ai_usage_logs` (`20261226_0006`, **`10 of 11` tables live**), `LLMOrchestrator` (`groq → gemini → openrouter` + circuit breakers), bounded non-blocking `AIWorker`, 4-stage SQL-grounded `POST /api/matches/:id/ask`, idempotent `GET /api/matches/:id/summaries`, WS `commentary` & `innings_summary`, `AskPanel` UI, commentary provenance tags.
- **Tested and passing (2026-12-26):**
  - M6 Backend, Migrations & Docker (`krikbuzz_test_m6` + live rebuild): Ruff clean, Alembic `upgrade head → downgrade 20261226_0005 → upgrade head → alembic check` passed, **`201/201` Pytest passed in `25.48s` (`0` failed, `0` warnings)**; rebuilt `krikbuzz-api` healthy at `alembic_revision: "20261226_0006"`, `simulator: leader`, live commentary attaching to deliveries, live G2 summary auto-persisted on Cycle 25 Inn 1 completion (`107/3`, 3 highlights).
  - Post-M6 50-Client WS Loopback (`ws_load_test.py --clients 50 --balls 5`): `50/50` exact match, `10` reconnected, `0` duplicates/gaps/errors, `p50=29.76 ms`, `p95=48.27 ms`, `max=48.65 ms` *(loopback only — public `wss://` pending deploy)*.
  - Frontend & Live M6 Browser E2E (`http://127.0.0.1:5173/matches/demo`): `typecheck`/`lint`/`build` exited `0` (`dist/assets/index-Cp0fd9Nb.js 414.35 kB`, `913ms`). Desktop `1280×800` verified `Live WS`, `Template` commentary tags, grounded `top_scorer`, and `2011 World Cup` refusal; mobile `390×844` verified `375px` inside `390px` (zero horizontal overflow, `0` app console errors).
- **Not implemented / Not deployed / Blocked:**
  - `push_subscriptions` (`B2` Web Push), PWA offline cache (`B1`), Redis Pub/Sub (`G1`), automated Playwright CI, live external LLM API key verification (no `GROQ_API_KEY` / `GEMINI_API_KEY` in VM), external uptime monitoring, daily backup cron, and **public cloud deployment (`https://` + `wss://`, blocked on owner cloud credentials)**.
- **Recommended next phase:** Review/merge PR #7 (`feat/ai-commentary-ask-match`), execute [docs/09-deployment-and-infrastructure.md §8](docs/09-deployment-and-infrastructure.md) on a real VM + DNS + Cloudflare Pages + `.env.prod` secrets + LLM keys, then run the public 50-client `wss://` benchmark.

Key open decisions requiring owner approval (full list in [`docs/15-architecture-decision-records.md`](docs/15-architecture-decision-records.md)):
1. Submission deadline confirmation (`26 Dec` vs `27 Dec 2026`).
2. Hosting choice (**Option A** CF Pages + OCI VM vs **Option C** Single OCI VM) & Oracle Cloud card-verification availability.
3. Confirm M4 implemented defaults (`1`-indexed `over`, cumulative default leaderboard with `?cycle=`, and historical `is_active=False` retention).
4. Available free LLM API keys and live org quota verification.
5. Moderation outage fallback policy (fail-open past Layer 1 vs strict fail-closed).

---

## License

No license has been selected yet. Licensing terms are to be decided by the repository owner.
