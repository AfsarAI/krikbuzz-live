# 02 — System Architecture Overview

| Metadata | Value |
|---|---|
| **Status** | Draft |
| **Last reviewed** | 2026-12-22 |
| **Source-of-truth tier** | Tier 4 (Engineering Architecture Recommendation) satisfying Tiers 1–2 |
| **Related documents** | [01-requirements-analysis.md](01-requirements-analysis.md), [03-technology-stack-and-decisions.md](03-technology-stack-and-decisions.md), [06-websocket-and-realtime-design.md](06-websocket-and-realtime-design.md), [09-deployment-and-infrastructure.md](09-deployment-and-infrastructure.md) |
| **Open decisions** | Single-origin Caddy vs split Cloudflare Pages + OCI VM hosting; Redis enabled by default vs optional G1 profile |

---

## 1. Architectural Style: Modular Monolith

Krikbuzz Live is designed as a **single modular monolith backend** paired with a **single responsive React SPA / PWA**, backed by **PostgreSQL** as the sole source of truth and an **optional Redis Pub/Sub broker** for horizontal WebSocket scale-out (G1).

**Why NOT microservices, Kafka, or Kubernetes?**
- Solo 5–6 day build window with a **₹0 budget** and **15–20 minute walkthrough** favoring clarity and correctness.
- Every core requirement (atomic `seq` assignment, prediction lock + scoring, chat moderation, WS fan-out for 50–500 clients) runs well inside a single async Python process (~100–200 MB RAM) with PostgreSQL handling ACID guarantees.
- Internal module boundaries mirror future service boundaries (`auth`, `matches`, `scoring`, `simulator`, `realtime`, `predictions`, `chat`, `ai`, `notifications`), allowing clean extraction if real traffic ever warrants it.

---

## 2. High-Level System Architecture Diagram

```mermaid
flowchart LR
    subgraph Clients["Fan & Admin Clients"]
        PWA["React + Vite PWA<br/>(Desktop & Mobile)"]
        SW["Service Worker<br/>(Workbox Offline + Push)"]
        EVAL["Automated Evaluator<br/>(50 WS Clients + REST)"]
    end

    subgraph Edge["CDN / Edge / TLS"]
        CF["Cloudflare Pages<br/>(Static SPA Assets)"]
        CADDY["Caddy Reverse Proxy<br/>(Auto HTTPS + WSS)"]
    end

    subgraph Backend["FastAPI Modular Monolith (Docker)"]
        API["REST API Routers<br/>(Auth, Matches, Predictions, Chat, Ask, Admin)"]
        WSHUB["WebSocket Hub<br/>(Subscribe-Buffer-Replay-Drain)"]
        SIM["Match Simulator Task<br/>(Advisory Lock Leader)"]
        SCORE["Deterministic Scoring Engine<br/>(Legal Balls, RR, Prediction Scoring)"]
        AI["AI Orchestrator<br/>(Async Queue + Adapter + Grounding)"]
        PUSH["Web Push Dispatcher<br/>(pywebpush + VAPID)"]
        BROKER["EventBroker Interface<br/>(InMemory | RedisPubSub)"]
    end

    subgraph Data["Persistence & Broker"]
        PG[("PostgreSQL 16/17<br/>Source of Truth")]
        REDIS[("Redis 7 (Optional G1)<br/>Pub/Sub Fan-out")]
    end

    subgraph External["External Free-Tier Services"]
        LLM["LLM Providers<br/>(Groq → Gemini → Fallback)"]
        PUSHSVC["Browser Push Services<br/>(FCM / Mozilla / APNs)"]
    end

    PWA -->|"HTTPS Static"| CF
    PWA <-->|"HTTPS REST + WSS"| CADDY
    EVAL <-->|"HTTPS REST + WSS"| CADDY
    CADDY --> API
    CADDY --> WSHUB
    SW -.->|"Push Receive"| PUSHSVC
    PUSH -->|"RFC 8030 VAPID"| PUSHSVC

    SIM --> SCORE
    API --> SCORE
    SCORE -->|"ACID TX + Row Lock"| PG
    API --> PG
    WSHUB -->|"Replay SELECT"| PG
    SCORE -->|"After Commit"| BROKER
    API -->|"Approved Chat / Prediction"| BROKER
    BROKER <-->|"Optional G1"| REDIS
    BROKER --> WSHUB

    SCORE -.->|"Non-blocking Enqueue"| AI
    API -->|"Ask / Moderation"| AI
    AI <-->|"Cache & Logs"| PG
    AI -->|"HTTP Timeout + Fallback"| LLM
    AI -.->|"Commentary Ready Event"| BROKER
    SCORE -.->|"Wicket Event (Async)"| PUSH
    PUSH --> PG
```

---

## 3. Component Responsibilities & Boundaries

| Module | Owns | Must NOT Do |
|---|---|---|
| `core/` | Settings (Pydantic), logging, correlation IDs, exceptions, DB session factory, security helpers (`pwdlib`, `PyJWT`) | Contain cricket rules or HTTP route logic |
| `auth/` | Signup/login/me, role dependency (`require_user`, `require_admin`), token creation & verification | Trust client-supplied `role` or skip server-side checks |
| `matches/` | Match metadata, `demo` seed, innings lifecycle, match summary endpoints | Directly broadcast WS events before DB commit |
| `scoring/` | Pure deterministic cricket engine: legal delivery accounting, over/run-rate math, batting/bowling aggregation, running totals, prediction bucket scoring | Call LLMs, touch WebSockets, or depend on FastAPI request objects |
| `simulator/` | Always-live `demo` loop (≥1 ball / 3s), realistic T10 ball generator, admin `simulate` actions (`step`, `pause`, `start`, `reset_cycle`), PostgreSQL advisory lock for single-leader safety | Run duplicate loops across multiple backend instances |
| `realtime/` | `WebSocketHub`, per-connection state machine (`BUFFERING → DRAINING → LIVE`), bounded send queues, ping/pong heartbeats, `EventBroker` (`InMemoryBroker`, `RedisPubSubBroker`) | Block the broadcast loop on slow clients or DB writes |
| `predictions/` | Validation (`0-5`, `6-10`, `11+`), lock enforcement, DB-constrained unique creation, over-end settlement trigger, deterministic leaderboard SQL query | Allow prediction after first delivery of target over |
| `chat/` | Match chat persistence, pagination, sliding-window rate limiter (`5 / 10s`), synchronous moderation hook before persist/broadcast | Broadcast abusive or unmoderated text |
| `ai/` | `LLMProvider` adapter chain, async commentary queue worker, `ai_commentary_cache`, deterministic fact builder for Ask the Match, post-LLM numeric grounding verifier, moderation classifier, innings summary generator (G2) | Block `scoring` or `realtime` ball delivery; invent numbers absent from `MatchFacts` |
| `notifications/` | VAPID key config, push subscription CRUD, async wicket notification fan-out, automatic `404`/`410` endpoint pruning | Delay wicket ball broadcast waiting on push services |
| `frontend/` | Single React + Vite + TS + Tailwind PWA, WS reconnect hook with `lastSeenSeq`, offline IndexedDB snapshot cache, accessible UI | Enforce admin permissions only by hiding buttons |

---

## 4. Critical End-to-End Flows

### 4.1 Ball Lifecycle (Persist → Publish → Async AI & Push)

```mermaid
sequenceDiagram
    participant Sim as Simulator / Admin
    participant SC as Scoring Engine
    participant DB as PostgreSQL
    participant BR as EventBroker
    participant WS as WebSocket Hub
    participant Fans as 50+ Clients
    participant AI as AI Commentary Queue
    participant Push as Web Push Worker

    Sim->>SC: record_delivery(match_id="demo", ball_input)
    SC->>DB: BEGIN TX; SELECT matches FOR UPDATE
    DB-->>SC: current_seq=10, cycle=1, innings=1
    SC->>DB: INSERT delivery (seq=11, running totals) + UPDATE matches.current_seq=11
    opt Over complete or innings ended
        SC->>DB: Score locked predictions for completed over
    end
    SC->>DB: COMMIT
    Note over SC,BR: Persist-before-broadcast strictly enforced
    SC->>BR: publish(type="ball", seq=11, ...)
    BR->>WS: fan-out event
    WS-->>Fans: {"type":"ball","seq":11,...} (< 1s)
    SC--)AI: enqueue(delivery_id, seq=11) [non-blocking]
    opt is_wicket == true
        SC--)Push: enqueue_wicket_alert(match_id, seq=11) [non-blocking]
    end
    AI->>DB: Check cache / call LLM (timeout 4s) / fallback template
    AI->>DB: UPDATE delivery commentary_text, commentary_status
    AI->>BR: publish(type="commentary", seq=11, text=...)
    BR->>WS: fan-out commentary patch
    WS-->>Fans: {"type":"commentary","seq":11,"commentary":"..."}
```

### 4.2 Grounded "Ask the Match" Flow

1. Client calls `POST /api/matches/:id/ask` `{ "question": "Who is the top scorer?" }`.
2. Backend runs **deterministic intent & entity classifier** (fast regex/keyword + optional structured intent parser).
3. If out-of-scope (e.g., weather, player biography, future match outcome, external historical stats): immediately return explicit refusal without calling LLM.
4. Otherwise, backend runs **parameterized SQL queries** against PostgreSQL (`deliveries`, `innings`, `matches`) to build a compact `MatchFacts` JSON object (e.g., team score, wickets, overs, run rate, top 5 batters, top 5 bowlers, last 6 balls, recent wickets, current cycle).
5. LLM receives `MatchFacts` + strict system prompt (*"Answer ONLY using facts in JSON. Never calculate or invent missing stats. If missing, reply EXACTLY with refusal sentinel."*).
6. **Numeric Grounding Verifier** extracts numeric tokens from the LLM answer and checks each against the allowlist derived from `MatchFacts` (allowing exact matches & trivial formatted forms like `45/2` or `7.50`). Any mismatch triggers **safe deterministic template answer** built directly from `MatchFacts`!
7. Returns `{ "answer": "...", "grounded": true, "sources": ["deliveries:seq=1..42"], "refused": false }`.

---

## 5. Key Trade-Offs Summary

| Choice | What We Gain | What We Trade Off | Mitigation |
|---|---|---|---|
| **Modular Monolith over Microservices** | Zero network hops for core path, atomic DB transactions, easy debugging & walkthrough | Backend shares one CPU/RAM budget; AI/push tasks share event loop | Strict async non-blocking I/O, bounded queues, provider timeouts, optional separate worker process later |
| **PostgreSQL Row Lock for `seq`** | Guaranteed strictly monotonic, gap-free `seq` per match; zero external sequence coordinator | Hot-row lock contention on a *single* match at extreme write rates (> 1,000 balls/sec) | Cricket emits 1 ball every 3s (0.33 writes/sec per match); multi-match scales independently per row |
| **Running Totals on `deliveries` Rows** | O(1) scoreboard read + exact historical score snapshot on WS replay | Slight write-time denormalization | Computed in same transaction; invariant unit test verifies `cumulative_*` equals raw SQL `SUM/COUNT` |
| **Hybrid Hosting (CF Pages + OCI VM)** | Unlimited free static CDN + 24/7 non-sleeping backend + non-expiring PG + 10 TB egress | Requires Oracle account (card verification) & manual Docker/Caddy ops; A1 capacity can be scarce | Document fallback paths (AMD Micro, Render/Supabase/Neon caveats) transparently in Doc `09` |
| **Commentary Caching + Gating** | Real LLM commentary stays inside strict free-tier RPD limits on a 24/7 loop | Repeated demo loop cycles reuse cached commentary lines | Admin-triggered custom deliveries always get fresh generation; transparent `commentary_source` metadata |
| **No Client-Side Auth-Only Gates** | Server enforces roles on every route | Slight boilerplate for FastAPI `Depends` guards | Centralized `require_user` / `require_admin` dependencies + automated negative tests |

---

## 6. Explicit Non-Goals (Out of Scope for Round 2)

- Real third-party live cricket feeds (CricAPI/Sportmonks) — brief mandates our own always-live `demo` simulator.
- Microservices, Kafka, Kubernetes, multi-region active-active database replication.
- Real-money wagering or payments (predictions are points-only).
- Separate React Native / Flutter mobile codebases (single responsive PWA instead).
- Fabricated "100,000 concurrent users supported" claims without load-test evidence.
