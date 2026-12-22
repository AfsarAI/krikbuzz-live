<div align="center">

<img src="docs/assets/krikbuzz-hero.jpg" alt="Krikbuzz Live — night cricket stadium with glowing electric green real-time trajectory pulse lines" width="100%" />

# Krikbuzz Live

**Every Ball. Every Fan. In Real Time.**

A real-time, mobile-first cricket match centre powered by WebSockets and AI, engineered for **India AI Open Round 2** *(Full Stack Developer · Build · Solo)*.

<p>
  <img src="https://img.shields.io/badge/Status-Architecture_%26_Docs-f59e0b?style=flat-square" alt="Status: Architecture and Documentation Phase" />
  <img src="https://img.shields.io/badge/India_AI_Open-Round_2_Build-10b981?style=flat-square" alt="Competition: India AI Open Round 2" />
  <img src="https://img.shields.io/badge/Frontend-React_%2B_Vite_%2B_TS_(Proposed)-334155?style=flat-square" alt="Proposed Frontend: React, Vite, TypeScript" />
  <img src="https://img.shields.io/badge/Backend-FastAPI_%2B_Python_3.12_(Proposed)-334155?style=flat-square" alt="Proposed Backend: FastAPI, Python 3.12" />
  <img src="https://img.shields.io/badge/Data-PostgreSQL_16%2F17_(Proposed)-334155?style=flat-square" alt="Proposed Database: PostgreSQL 16/17" />
  <img src="https://img.shields.io/badge/Realtime-Native_WebSockets_(Proposed)-334155?style=flat-square" alt="Proposed Realtime: Native WebSockets" />
</p>

<p>
  <a href="#about-the-project">About</a> &middot;
  <a href="#core-features">Features</a> &middot;
  <a href="#high-level-system-architecture">Architecture</a> &middot;
  <a href="#how-real-time-updates-work">Real-Time Flow</a> &middot;
  <a href="#ai-powered-experience">AI Layer</a> &middot;
  <a href="#database-overview">Database</a> &middot;
  <a href="#documentation">Docs</a> &middot;
  <a href="#development-roadmap">Roadmap</a>
</p>

</div>

---

> **Current Phase — Architecture Research & Documentation**
>
> Application implementation has **not** started yet. Zero application code, migrations, Dockerfiles, or live deployments exist in this repository. Every technology, schema, API extension, and hosting choice below reflects the **proposed blueprint** inside [`docs/`](docs/README.md) (`Status: Draft`, awaiting owner review and approval).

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

All capabilities below are **planned** for implementation once the architecture docs are approved. None are implemented yet.

| # | Feature | Tier | Key Planned Behavior | Status |
|---:|---|---|---|---|
| 1 | **Real-time live scoreboard** | M2 | Runs, wickets, legal-ball overs (`X.Y`), CRR, target, RRR, derived strictly from persisted deliveries | Planned |
| 2 | **Ball-by-ball commentary feed** | M2 / M6(a) | Ordered delivery log with batter, bowler, extras, wickets, running score, and filter pills (`All`, `4s/6s`, `W`, `Extras`) | Planned |
| 3 | **WebSocket-powered live updates** | M3 | Native `/ws?matchId=<id>&since=<seq>` JSON fan-out targeting `< 1s` latency across 50+ concurrent clients | Planned |
| 4 | **Gap-free reconnection & replay** | M3 | Persist-before-broadcast with monotonic `seq`, `since=<seq>` catch-up, dedupe, and client gap self-healing | Planned |
| 5 | **Over-run predictions** | M4 | Predict `0-5`, `6-10`, or `11+` before an over starts; DB-locked against duplicates; scored `10` exact / `3` adjacent / `0` otherwise | Planned |
| 6 | **Live fan leaderboard** | M4 | Deterministic SQL ranking (`total_points`, exact hits, adjacent hits, earliest exact timestamp) | Planned |
| 7 | **Realtime fan chat** | M5 | Persistent per-match chat broadcast over WebSocket with server-enforced `5 messages / 10s` sliding-window limit (`HTTP 429`) | Planned |
| 8 | **AI-powered chat moderation** | M5 | Two-layer pipeline (deterministic filter + LLM safeguard) blocking abuse with `HTTP 422` before persistence or broadcast | Planned |
| 9 | **AI-generated ball commentary** | M6(a) | One grounded line per ball generated asynchronously via bounded `asyncio.Queue` — never blocks score updates | Planned |
| 10 | **Grounded *Ask the Match*** | M6(b) | Four-stage SQL fact retrieval + constrained LLM phrasing + numeric verifier + explicit refusal for unsupported queries | Planned |
| 11 | **Mobile-first responsive UI** | M7 | Single React PWA (`360px` mobile bottom tabs + `≥1024px` desktop grid), loading/empty/error/reconnect states, ARIA & keyboard support | Planned |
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

> **All items below are proposed selections** documented in [`docs/03-technology-stack-and-decisions.md`](docs/03-technology-stack-and-decisions.md) and **awaiting owner approval**. No application dependencies are installed yet. Items marked *(pending)* require explicit owner confirmation before implementation.

| Layer | Proposed Technologies | Rationale / Status |
|---|---|---|
| **Frontend** | React 18/19, Vite, TypeScript, Tailwind CSS | Fast SPA build, zero SSR overhead, static CDN deployable |
| **State & Routing** | React Router, TanStack Query, Zustand | Separates REST cache/loading states from high-frequency WebSocket updates |
| **PWA & Offline** | `vite-plugin-pwa` (`injectManifest`), Workbox 7.4.1, IndexedDB (`idb`) | Custom `push` / `notificationclick` service worker + offline scoreboard snapshot |
| **Backend** | Python 3.12, FastAPI, Uvicorn, Pydantic v2, `uv` | Typed REST contracts, native async WebSockets, low RAM footprint (~60–120 MB) |
| **ORM & Migrations** | SQLAlchemy 2.0 (async / `asyncpg`), Alembic | Explicit `Mapped[T]` typing, non-blocking DB I/O, reversible versioned migrations |
| **Database** | PostgreSQL 16/17 | ACID transactions, `FOR UPDATE` row locks, advisory locks, SQL aggregations |
| **Realtime & Scale-Out** | Native FastAPI WebSockets (`Starlette` / RFC 6455); **Redis 7 / Valkey** *(optional G1)* | Exact raw JSON `/ws?matchId=<id>&since=<seq>` contract (Socket.IO incompatible); Redis only enabled for multi-instance mode |
| **Auth & Security** | `pwdlib[argon2]` (Argon2id), `PyJWT` (`HS256` pinned), `httpx` | Official FastAPI security stack; avoids legacy `passlib` and `python-jose` (`CVE-2026-85394`) |
| **AI Layer** | Provider-agnostic `LLMProvider` adapter: Groq *(primary)* → Gemini Flash-Lite *(fallback)* → OpenRouter / Cloudflare Workers AI *(emergency)* → deterministic templates | Decoupled from vendor SDKs; resilient to free-tier 429s and outages *(exact keys pending)* |
| **Push Notifications** | `pywebpush` + VAPID (RFC 8030) | Zero-cost standards-based browser push without FCM account lock-in |
| **Infrastructure** | Docker, Docker Compose, Caddy 2, Cloudflare Pages + Oracle Cloud Always Free VM *(proposed)* | Always-on persistent VM + auto TLS/WSS + static CDN *(hosting Option A vs C pending)* |
| **Testing & Load** | Pytest, `pytest-asyncio`, HTTPX, `respx`, Vitest, Playwright, `@axe-core/playwright`, custom `asyncio` + `websockets` harness *(+ optional Locust)* | Covers unit, contract, race-condition, AI grounding, E2E/a11y, and 50-client WS latency *(0 tests run yet)* |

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
| **PostgreSQL 16/17** | Single source of truth for all 10 tables, monotonic `matches.current_seq`, prediction uniqueness, replay history, and Ask aggregations |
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

Ten normalized PostgreSQL tables (zero redundant `leaderboard` table — derived via indexed SQL aggregation). Detailed column definitions, constraints, canonical SQL queries, and retention math live in [`docs/04-database-design.md`](docs/04-database-design.md).

```mermaid
erDiagram
    users ||--o{ predictions : "places"
    users ||--o{ chat_messages : "sends"
    users ||--o{ push_subscriptions : "registers"

    matches ||--o{ innings : "contains"
    matches ||--o{ deliveries : "records"
    matches ||--o{ predictions : "scopes"
    matches ||--o{ chat_messages : "hosts"
    matches ||--o{ push_subscriptions : "targets"
    matches ||--o{ innings_summaries : "summarizes"

    innings ||--o{ deliveries : "groups"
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

The tree below shows the **planned monorepo structure** from [`docs/13-project-directory-structure.md`](docs/13-project-directory-structure.md). Only `README.md`, `initial-doc/`, and `docs/` (including `docs/assets/`) exist today.

```text
krikbuzz-live/
├── README.md                          # [Exists] Project overview & entry point
├── initial-doc/                       # [Exists] Untouched official competition source docs
│   ├── PROBLEM_STATEMENT.md
│   └── ROUND_2_RULES_AND_BUILD_GUIDE.md
├── docs/                              # [Exists] 17 architecture & planning docs (Draft)
│   ├── assets/                        # [Exists] Hero artwork & vector diagrams
│   └── 01-.. through 16-..            # Complete blueprint (see Documentation table below)
│
├── .env.example                       # [Planned] Placeholder environment template
├── docker-compose.yml                 # [Planned] api, db, caddy + optional `scale` profile (redis)
├── backend/                           # [Planned] Modular monolith FastAPI backend (Python 3.12 / uv)
│   ├── alembic/                       # Async SQLAlchemy schema migrations
│   ├── app/
│   │   ├── core/                      # Config, DB pool, Argon2id/PyJWT, rate limiter, logging
│   │   ├── auth/                      # Signup/login/me + server-side RBAC dependencies
│   │   ├── matches/                   # Match metadata, scoreboard & SQL aggregation queries
│   │   ├── scoring/                   # Pure deterministic cricket engine + atomic transactions
│   │   ├── simulator/                 # Always-live demo T10 loop + pg_try_advisory_lock leader
│   │   ├── realtime/                  # EventBroker + WebSocketHub + /ws router
│   │   ├── predictions/               # Lock check, unique insert, leaderboard query
│   │   ├── chat/                      # Rate limit + 2-layer moderation + chat router
│   │   ├── ai/                        # LLMProvider chain, cache, Ask verifier, summary worker
│   │   ├── notifications/             # Web Push VAPID dispatcher + SSRF allowlist
│   │   └── health/                    # /api/health, /api/health/ready, admin metrics
│   └── tests/                         # Planned Pytest suites (unit, contract, integration, ai)
├── frontend/                          # [Planned] React + Vite + TypeScript + Tailwind PWA
│   ├── public/                        # PWA icons & Cloudflare Pages `_headers`
│   └── src/                           # sw.ts, api, stores, hooks, lib, components, pages
├── infrastructure/                    # [Planned] Caddyfile, daily pg_dump backup & prune scripts
└── scripts/                           # [Planned] seed_demo.py, 50-client load_test_ws.py, smoke check
```

*(Note: Backend tests are organized under `backend/tests/` per `docs/13-project-directory-structure.md` rather than a top-level `tests/` directory.)*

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

Planned 12-phase execution sequence from [`docs/12-development-roadmap.md`](docs/12-development-roadmap.md). No phase is marked complete yet — **architecture review comes first.**

- [ ] Architecture review and approval (`docs/` + unresolved ADRs)
- [ ] Repository, Docker Compose, health check, and infrastructure setup
- [ ] Database schema, Alembic migrations, and authentication (RBAC)
- [ ] Deterministic cricket scoring engine and read APIs
- [ ] Looping `demo` ball simulator and admin control endpoint
- [ ] WebSocket hub, gap-free replay, and early live deployment
- [ ] Over-run predictions, atomic settlement, and live leaderboard
- [ ] Fan chat, `5 / 10s` rate limiting, and 2-layer moderation (`HTTP 422`)
- [ ] AI commentary worker, grounded *Ask the Match*, and G2 summary
- [ ] Frontend integration, responsive mobile UI, and accessibility
- [ ] PWA offline scoreboard (B1), Web Push alerts (B2), and optional Redis G1
- [ ] Testing, 50-client live WS verification, final deployment, and walkthrough prep

---

## Documentation

### Official Competition Sources (Untouched)

| Document | Description |
|---|---|
| [`initial-doc/PROBLEM_STATEMENT.md`](initial-doc/PROBLEM_STATEMENT.md) | Transcribed official problem statement, required REST/WS contract, M1–M7, G1–G2, bonus items, and point rubric |
| [`initial-doc/ROUND_2_RULES_AND_BUILD_GUIDE.md`](initial-doc/ROUND_2_RULES_AND_BUILD_GUIDE.md) | Official Round 2 rules, FAQs, 50/50 walkthrough scoring, deadline discrepancy notes, and build guidance |

### Architecture & Engineering Blueprint (`docs/` — All `Draft`)

| # | Document | Focus |
|---:|---|---|
| 00 | [`docs/README.md`](docs/README.md) | Documentation index, reading order, dependency graph, and research fact-checks |
| 01 | [`docs/01-requirements-analysis.md`](docs/01-requirements-analysis.md) | Requirements matrix (M1–M7, G1–G2, B1–B3), FR/NFR, and conflicts |
| 02 | [`docs/02-system-architecture.md`](docs/02-system-architecture.md) | Modular monolith topology, module boundaries, end-to-end flows, trade-offs |
| 03 | [`docs/03-technology-stack-and-decisions.md`](docs/03-technology-stack-and-decisions.md) | Stack comparisons, verified Dec 2026 free-tier limits, CVEs, citations |
| 04 | [`docs/04-database-design.md`](docs/04-database-design.md) | 10-table PostgreSQL ER diagram, constraints, SQL queries, loop model, Alembic |
| 05 | [`docs/05-api-specification.md`](docs/05-api-specification.md) | Required REST contract + additive extensions, schemas, status codes |
| 06 | [`docs/06-websocket-and-realtime-design.md`](docs/06-websocket-and-realtime-design.md) | Subscribe-buffer-replay-drain protocol, heartbeats, Redis Pub/Sub (G1) |
| 07 | [`docs/07-ai-system-design.md`](docs/07-ai-system-design.md) | Provider adapter, quota math, commentary cache, Ask grounding, moderation |
| 08 | [`docs/08-frontend-and-pwa-design.md`](docs/08-frontend-and-pwa-design.md) | React/Vite/Tailwind design, routes, Zustand/Query, Workbox PWA, Web Push |
| 09 | [`docs/09-deployment-and-infrastructure.md`](docs/09-deployment-and-infrastructure.md) | ₹0 hosting comparison, OCI + Cloudflare Pages blueprint, Caddy, backups |
| 10 | [`docs/10-security-design.md`](docs/10-security-design.md) | Argon2id, PyJWT, RBAC, CORS, rate limits, SSRF protection, secrets |
| 11 | [`docs/11-testing-and-quality-assurance.md`](docs/11-testing-and-quality-assurance.md) | Evaluation-mapped test matrix *(Planned — 0 tests run)* & 50-client harness |
| 12 | [`docs/12-development-roadmap.md`](docs/12-development-roadmap.md) | 12-phase execution schedule, dependencies, acceptance criteria, cut-line |
| 13 | [`docs/13-project-directory-structure.md`](docs/13-project-directory-structure.md) | Monorepo layout blueprint and vertical domain slice rationale |
| 14 | [`docs/14-ai-walkthrough-preparation.md`](docs/14-ai-walkthrough-preparation.md) | 20-minute walkthrough prep: replay proof, grounding, 100k scaling bottlenecks |
| 15 | [`docs/15-architecture-decision-records.md`](docs/15-architecture-decision-records.md) | ADR-001 through ADR-012 + 10 open decisions awaiting approval |
| 16 | [`docs/16-validation-report.md`](docs/16-validation-report.md) | Cross-document audit checklist, risks, assumptions, and sign-off items |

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

**Current phase: Architecture Research & Documentation**

- **Implemented:** Architecture documentation (`docs/README.md`, `01`–`16`), visual assets (`docs/assets/`), and this root `README.md`.
- **Not started:** Frontend, backend, database migrations, Dockerfiles, tests, CI/CD, and cloud deployment.
- **Why this is intentional:** Technical trade-offs, API shapes, free-tier limits, and hosting constraints are verified and reviewed **before** writing application code.

Key open decisions requiring owner approval (full list in [`docs/15-architecture-decision-records.md`](docs/15-architecture-decision-records.md)):
1. Submission deadline confirmation (`26 Dec` vs `27 Dec 2026`).
2. Hosting choice (**Option A** CF Pages + OCI VM vs **Option C** Single OCI VM) & Oracle Cloud card-verification availability.
3. Over numbering (`1`-indexed vs `0`-indexed) and `demo` loop leaderboard scope (cumulative vs current-cycle).
4. Available free LLM API keys and live org quota verification.
5. Moderation outage fallback policy (fail-open past Layer 1 vs strict fail-closed).

---

## License

No license has been selected yet. Licensing terms are to be decided by the repository owner.
