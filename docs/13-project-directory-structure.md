# 13 — Project Directory Structure

| Metadata | Value |
|---|---|
| **Status** | Draft |
| **Last reviewed** | 2026-12-22 |
| **Source-of-truth tier** | Tier 4 (Repository Organization Blueprint) |
| **Related documents** | [02-system-architecture.md](02-system-architecture.md), [09-deployment-and-infrastructure.md](09-deployment-and-infrastructure.md), [12-development-roadmap.md](12-development-roadmap.md) |
| **Open decisions** | Keep `initial-doc/` untouched vs also copy summary into root `README.md` |

> **Reminder:** Only `initial-doc/` and `docs/` exist right now. **None of the application directories below have been created yet.**

---

## 1. Proposed Monorepo Layout

```text
krikbuzz-live/
├── README.md                          # Public-facing overview, live URL, quickstart, API summary, test report link
├── .gitignore                         # Ignores .env, node_modules, .venv, dist, dumps, *.pem, __pycache__
├── .env.example                       # Complete placeholder env template (never real secrets!)
├── docker-compose.yml                 # Local dev & prod compose (db, api, caddy; optional `scale` profile w/ redis)
│
├── initial-doc/                       # UNTOUCHED official source transcripts from competition
│   ├── PROBLEM_STATEMENT.md
│   └── ROUND_2_RULES_AND_BUILD_GUIDE.md
│
├── docs/                              # Architecture & planning blueprint (this directory — 00..16)
│   ├── README.md
│   ├── 01-requirements-analysis.md
│   ├── 02-system-architecture.md
│   ├── 03-technology-stack-and-decisions.md
│   ├── 04-database-design.md
│   ├── 05-api-specification.md
│   ├── 06-websocket-and-realtime-design.md
│   ├── 07-ai-system-design.md
│   ├── 08-frontend-and-pwa-design.md
│   ├── 09-deployment-and-infrastructure.md
│   ├── 10-security-design.md
│   ├── 11-testing-and-quality-assurance.md
│   ├── 12-development-roadmap.md
│   ├── 13-project-directory-structure.md
│   ├── 14-ai-walkthrough-preparation.md
│   ├── 15-architecture-decision-records.md
│   └── 16-validation-report.md
│
├── backend/
│   ├── pyproject.toml                 # Dependencies & tool config (ruff, pytest, mypy), managed by `uv`
│   ├── uv.lock
│   ├── Dockerfile                     # Multi-stage python:3.12-slim non-root image
│   ├── alembic.ini
│   ├── alembic/
│   │   ├── env.py                     # Async SQLAlchemy migration runner
│   │   └── versions/                  # Sequential reversible migrations (0001_initial_schema.py, ...)
│   ├── app/
│   │   ├── main.py                    # FastAPI app factory, CORS, exception handlers, lifespan (sim/AI/broker)
│   │   ├── core/
│   │   │   ├── config.py              # Pydantic Settings (validates JWT_SECRET length in prod!)
│   │   │   ├── database.py            # Async engine, sessionmaker, pool config
│   │   │   ├── security.py            # pwdlib Argon2id (semaphore), PyJWT HS256 helpers
│   │   │   ├── rate_limit.py          # Sliding-window limiter (in-memory & Redis adapter)
│   │   │   ├── exceptions.py          # Standard error envelope + domain errors
│   │   │   └── logging.py             # Structured JSON logging w/ secret redaction
│   │   ├── auth/
│   │   │   ├── models.py              # User ORM model
│   │   │   ├── schemas.py             # Signup/Login/UserPublic Pydantic DTOs
│   │   │   ├── dependencies.py        # get_current_user, optional_user, require_admin
│   │   │   └── router.py              # /api/auth/signup, /login, /me
│   │   ├── matches/
│   │   │   ├── models.py              # Match, Innings, Delivery, InningsSummary ORM models
│   │   │   ├── schemas.py             # Match, Ball, Scoreboard, Summary DTOs
│   │   │   ├── queries.py             # Parameterized SQL aggregations (scorecard, top batters/bowlers)
│   │   │   └── router.py              # /api/matches, /:id, /:id/scoreboard, /:id/balls, /:id/summaries
│   │   ├── scoring/
│   │   │   ├── engine.py              # Pure deterministic cricket math (NO FastAPI/LLM imports!)
│   │   │   ├── buckets.py             # Prediction bucket classification & 10/3/0 scoring
│   │   │   └── service.py             # Transactional record_delivery() w/ FOR UPDATE + over settlement
│   │   ├── simulator/
│   │   │   ├── generator.py           # Realistic weighted T10 delivery script/generator
│   │   │   ├── runner.py              # Async always-live demo loop + pg_try_advisory_lock leader
│   │   │   └── router.py              # Admin-only POST /api/matches/:id/simulate
│   │   ├── realtime/
│   │   │   ├── broker.py              # EventBroker Protocol + InMemoryBroker + RedisPubSubBroker (G1)
│   │   │   ├── hub.py                 # WebSocketHub: BUFFERING -> DRAINING -> LIVE, bounded queues
│   │   │   └── router.py              # WS /ws?matchId=<id>&since=<seq>
│   │   ├── predictions/
│   │   │   ├── models.py              # Prediction ORM model
│   │   │   ├── schemas.py
│   │   │   ├── service.py             # Lock check, unique insert, deterministic leaderboard query
│   │   │   └── router.py              # POST /:id/predictions, GET /:id/predictions/me, GET /:id/leaderboard
│   │   ├── chat/
│   │   │   ├── models.py              # ChatMessage ORM model
│   │   │   ├── schemas.py
│   │   │   ├── moderation.py          # Layer 1 deterministic filter + Layer 2 LLM safeguard
│   │   │   └── router.py              # POST /:id/chat, GET /:id/chat
│   │   ├── ai/
│   │   │   ├── models.py              # AICommentaryCache, AIUsageLog ORM models
│   │   │   ├── providers.py           # LLMProvider protocol + Groq/Gemini/OpenAICompat adapters
│   │   │   ├── orchestrator.py        # Circuit breaker, budget tracker, priority pool, fallback chain
│   │   │   ├── prompts.py             # Versioned system prompts for commentary/ask/moderation/summary
│   │   │   ├── commentary_worker.py   # Bounded asyncio.Queue worker + cache + template fallback
│   │   │   ├── ask_service.py         # 4-stage pipeline: intent -> SQL facts -> LLM -> numeric verifier
│   │   │   ├── summary_service.py     # G2 3-highlight innings recap generator
│   │   │   └── router.py              # POST /api/matches/:id/ask
│   │   ├── notifications/
│   │   │   ├── models.py              # PushSubscription ORM model
│   │   │   ├── ssrf.py                # HTTPS + official browser push-relay domain allowlist
│   │   │   ├── dispatcher.py          # Async pywebpush sender + 404/410 auto-pruning
│   │   │   └── router.py              # GET vapid-public-key, POST/DELETE /api/push/subscribe
│   │   └── health/
│   │       └── router.py              # GET /api/health, GET /api/health/ready, GET /api/admin/metrics
│   └── tests/
│       ├── conftest.py                # Real disposable Postgres fixtures + async client + mocked LLM
│       ├── unit/                      # Scoring math, buckets, numeric verifier, Layer 1 moderation, SSRF
│       ├── contract/                  # Exact official REST contract + error codes
│       ├── integration/               # Concurrent seq/prediction races, WS replay-to-live, G1 Redis
│       └── ai/                        # Hallucination catching, prompt injection, outage fallback
│
├── frontend/
│   ├── package.json
│   ├── tsconfig.json
│   ├── vite.config.ts                 # Vite + Tailwind + vite-plugin-pwa (injectManifest)
│   ├── index.html
│   ├── public/
│   │   ├── icons/                     # PWA icons (192, 512, maskable, apple-touch-icon 180)
│   │   └── _headers                   # Cloudflare Pages security headers (CSP, X-Content-Type-Options)
│   └── src/
│       ├── main.tsx
│       ├── App.tsx                    # React Router routes + QueryClientProvider + ErrorBoundary
│       ├── sw.ts                      # Custom Workbox precache + push & notificationclick handlers
│       ├── api/                       # Typed REST client (fetch wrapper w/ Bearer token + error mapping)
│       ├── stores/                    # Zustand stores (authStore, matchLiveStore)
│       ├── hooks/                     # useMatchSocket (reconnect/replay/dedupe), useOfflineSnapshot, usePush
│       ├── lib/                       # idb offline store, formatters, cricket helpers, a11y announcer
│       ├── types/                     # Shared TS interfaces matching OpenAPI schemas
│       ├── components/                # Reusable UI: ScoreboardHeader, BallRow, OverChart, ConnectionPill...
│       └── pages/                     # MatchCentre, Predictions, Leaderboard, Chat, Ask, Auth, Profile, Admin
│
├── infrastructure/
│   ├── caddy/
│   │   └── Caddyfile                  # Auto TLS, WSS proxy, security headers, query-string log redaction
│   └── scripts/
│       ├── backup_db.sh               # Daily pg_dump -Fc + retention rotation
│       └── prune_demo.sh              # Safe rolling cleanup keeping current_cycle & monotonic seq
│
└── scripts/
    ├── seed_demo.py                   # Idempotent demo match + env admin user provisioning
    ├── load_test_ws.py                # 50 concurrent WS client latency & replay verifier
    └── smoke_test_live.py             # Post-deploy public URL contract smoke check
```

---

## 2. Why This Structure Works

1. **Single Monorepo, Zero Cross-Repo Drift:** Backend API schemas, frontend TypeScript types, deployment config, load tests, and architecture docs evolve atomically in one commit history (clean for evaluators inspecting Git history!).
2. **Feature-Based Vertical Slices (`backend/app/<domain>/`):** Easier to navigate during the 20-minute AI walkthrough than horizontal `models/`, `views/`, `controllers/` folders where opening one feature means jumping across 5 distant directories.
3. **Pure `scoring/` Isolation:** Cricket rules and prediction bucket math have zero HTTP/LLM dependencies — instant deterministic unit testing.
4. **Clean `initial-doc/` Separation:** Competition originals remain untouched and distinguishable from our authored architecture (`docs/`).
5. **No Empty Microservice Boilerplate:** One `backend/`, one `frontend/`, one `infrastructure/` — minimal accidental complexity.

---

## 3. Root Files vs `initial-doc/` Note

`PROBLEM_STATEMENT.md` and `ROUND_2_RULES_AND_BUILD_GUIDE.md` currently live inside `initial-doc/`. We intentionally leave them untouched per the instruction not to modify `initial-doc/` and reference them directly from `README.md` and `docs/`.
