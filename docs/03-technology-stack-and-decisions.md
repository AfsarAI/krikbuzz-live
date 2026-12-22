# 03 — Technology Stack & Decisions

| Metadata | Value |
|---|---|
| **Status** | Draft |
| **Last reviewed** | 2026-12-22 |
| **Source-of-truth tier** | Tier 3 (Verified Official Documentation) & Tier 4 (Engineering Evaluation) |
| **Related documents** | [02-system-architecture.md](02-system-architecture.md), [07-ai-system-design.md](07-ai-system-design.md), [09-deployment-and-infrastructure.md](09-deployment-and-infrastructure.md), [15-architecture-decision-records.md](15-architecture-decision-records.md) |
| **Open decisions** | Confirm primary LLM key available (Groq vs Gemini AI Studio), confirm whether to enable Redis container on VM immediately or phase 2 |

> All free-tier limits and library recommendations below were checked against official documentation or live checks on **2026-12-22**. Pricing categories are labeled strictly: **Always Free**, **Free Monthly Quota**, **Free Trial**, **Paid w/ Limited Free**, or **MIT Open Source**.

---

## 1. Selected Stack Summary

| Layer | Selected Choice | License / Cost Tier | One-Line Justification |
|---|---|---|---|
| **Frontend** | React 18/19 + Vite + TypeScript + Tailwind CSS | MIT / ₹0 | Fast SPA iteration, zero SSR overhead, trivial static deploy on Cloudflare Pages, clean PWA support |
| **Routing & State** | React Router + TanStack Query + Zustand | MIT / ₹0 | Clean separation: REST cache (TanStack Query) vs high-frequency WS stream (Zustand) without Redux boilerplate |
| **PWA & Offline** | `vite-plugin-pwa` (v1.3+, `injectManifest`) + Workbox 7.4.1 + IndexedDB (`idb`) | MIT / ₹0 | Supports custom `push`/`notificationclick` SW handlers + precaching + offline scoreboard snapshot |
| **Backend** | Python 3.12 + FastAPI + Uvicorn + Pydantic v2 | MIT / ₹0 | Strong typed contracts, native async WebSockets, clean OpenAPI generation, aligns with Python focus |
| **ORM & Migrations** | SQLAlchemy 2.0 (async) + `asyncpg` + Alembic | MIT / ₹0 | Explicit relational typing, async non-blocking PG queries, versioned reversible migrations |
| **Database** | PostgreSQL 16/17 | PostgreSQL License / ₹0 self-hosted | ACID transactions, row-level locks (`FOR UPDATE`), JSONB, advisory locks, strong aggregation SQL |
| **Realtime Protocol** | Native FastAPI WebSockets (`Starlette`/RFC 6455) | BSD/MIT / ₹0 | Directly matches required `/ws?matchId=<id>&since=<seq>` raw JSON contract (Socket.IO incompatible) |
| **Pub/Sub (G1)** | Redis 7 (self-hosted container, optional) via `redis.asyncio` | RSALv2/SSPL or Valkey BSD / ₹0 | Standard Pub/Sub for 2-instance fan-out behind `EventBroker` interface; **Valkey** is drop-in BSD alternative |
| **Password Hashing** | `pwdlib[argon2]` (Argon2id) | MIT / ₹0 | Official FastAPI security recommendation since v0.118.0; replaces unmaintained legacy `passlib` |
| **JWT Tokens** | `PyJWT` (`HS256` pinned) | MIT / ₹0 | Official FastAPI security recommendation since v0.111.1; avoids `python-jose` (`CVE-2026-85394`) |
| **HTTP Client** | `httpx` (AsyncClient) | BSD / ₹0 | Lightweight async client for LLM APIs & testing with explicit connect/read timeouts |
| **Rate Limiting** | In-process sliding-window (`deque`) / Redis sorted-set adapter | Internal / ₹0 | Exact 5-msgs-per-10s sliding window for chat + per-IP auth throttling; Redis-backed in multi-instance mode |
| **Web Push (B2)** | `pywebpush` + VAPID keys (RFC 8030) | MPL-2.0 / ₹0 | Zero-cost standards-based push without FCM/paid accounts; supports Chrome, Edge, Firefox, iOS 16.4+ PWA |
| **AI Providers** | Groq (primary) + Gemini Flash-Lite (fallback) + CF Workers AI / OpenRouter (emergency) + Template Fallback | Free Monthly/Daily Quotas / ₹0 | Decoupled behind `LLMProvider` interface; deterministic fallback guarantees live feed never breaks |
| **Testing** | Pytest + `pytest-asyncio` + HTTPX + Playwright + Locust | MIT/Apache / ₹0 | Covers unit, REST contract, WS replay, E2E responsive/offline UI, and 50-client WS load tests |
| **Reverse Proxy & TLS** | Caddy 2 | Apache-2.0 / ₹0 | Automatic Let's Encrypt HTTPS, native WebSocket upgrade support, tiny 10-line Caddyfile |
| **Package Mgmt** | `uv` (Python) + `pnpm` or `npm` (Frontend) | MIT/Apache / ₹0 | Reproducible lockfiles, very fast CI/Docker builds |

---

## 2. Layer-by-Layer Alternatives Evaluated

### 2.1 Frontend: React + Vite vs Next.js vs SvelteKit

| Criterion | **React + Vite (Selected)** | Next.js (App Router) | SvelteKit |
|---|---|---|---|
| SEO / SSR need | None (live interactive dashboard, auth + WS) | Strong (unused here) | Strong (unused here) |
| Zero-cost static hosting | Pure static files → Cloudflare Pages (unlimited static bandwidth) | Needs Node runtime or static export restrictions | Static adapter OK |
| PWA + Custom Push SW | First-class `vite-plugin-pwa` `injectManifest` | Extra config friction with App Router caching | Good |
| Ecosystem & walkthrough | Largest React pool; simplest mental model | Adds RSC/hydration complexity irrelevant to brief | Smaller talent pool |

**Verdict:** React + Vite + TypeScript minimizes accidental complexity while keeping mobile PWA and Web Push clean.

### 2.2 Backend: FastAPI (Python) vs Node.js (Express/NestJS) vs Spring Boot

| Criterion | **FastAPI (Selected)** | Node.js (Express / NestJS) | Java (Spring Boot) |
|---|---|---|---|
| Async WS & concurrency | Very good (`asyncio`, easily handles 500–2,000 idle/broadcast WS on 1 GB RAM) | Excellent native event loop | Good (Virtual Threads), high RAM footprint (300–500 MB+) |
| Contract validation | Pydantic v2 automatic validation + OpenAPI | Needs Zod/class-validator + Swagger glue | Verbose DTOs |
| RAM footprint (₹0 VM) | ~60–120 MB per Uvicorn worker | ~50–100 MB | ~300–600 MB (tight on free tiers) |
| AI/LLM ecosystem | Best-in-class Python tooling | Strong | Moderate |
| Solo velocity | Highest (aligned with Python backend preference) | High | Lower |

**Verdict:** FastAPI gives the best blend of type safety, async WS efficiency, low memory footprint, and solo speed.

### 2.3 Realtime: Native FastAPI WebSockets vs Socket.IO vs SSE

| Criterion | **Native WebSockets (Selected)** | Socket.IO (`python-socketio`) | Server-Sent Events (SSE) |
|---|---|---|---|
| Contract compatibility | **Exact match:** `/ws?matchId=<id>&since=<seq>`, raw JSON `{ "type": "ball", "seq": ... }` | **Incompatible** (requires Engine.IO handshake/framing; breaks raw WS test clients!) | **Incompatible** (not WebSocket) |
| Overhead per frame | Minimal raw JSON text frame | Extra packet type prefix & polling fallback overhead | HTTP/1.1 connection cap issues without HTTP/2 |
| Scaling | Easy with Redis Pub/Sub adapter | Requires `AsyncRedisManager` | Easy with Redis |

**Verdict:** **Native WebSockets are mandatory** to pass the organizer's raw WebSocket contract without protocol translation hacks.

### 2.4 Database: PostgreSQL vs MongoDB vs SQLite

| Criterion | **PostgreSQL 16/17 (Selected)** | MongoDB | SQLite |
|---|---|---|---|
| Strict `seq` monotonicity | `SELECT ... FOR UPDATE` on `matches` row (rock solid) | Requires atomic `$inc` counter doc | Single writer lock; poor under concurrent PG-like scale |
| Multi-table ACID TX (ball + scoreboard + prediction scoring) | Native, battle-tested | Multi-doc TX heavier | Good single-node only; no multi-instance (G1) |
| Unique prediction constraint & leaderboard SQL | Native `UNIQUE` + `GROUP BY` + window functions | Possible, weaker joins | Works locally, blocks G1 horizontal scaling |
| Ask the Match aggregations | Rich SQL (`SUM`, `FILTER`, `RANK`, `COALESCE`) | Aggregation pipeline verbose | Good |

**Verdict:** PostgreSQL directly matches transactional integrity, analytical Q&A, leaderboard ranking, and multi-instance G1 readiness.

### 2.5 Password Hashing & JWT: `pwdlib` + `PyJWT` vs `passlib` + `python-jose`

- **Rejected `python-jose`:** Unmaintained (last release May 2025 v3.5.0); affected by unresolved **`CVE-2026-85394`** (CVSS v4.0 9.3, signature forgery risk with unpinned DER keys). FastAPI switched official docs to **`PyJWT`** in v0.111.1 ([release notes](https://fastapi.tiangolo.com/release-notes)).
- **Rejected legacy `passlib` for new project:** Compatibility breakage with modern `bcrypt` releases; FastAPI switched official docs to **`pwdlib[argon2]`** (Argon2id, RFC 9106) in v0.118.0 ([FastAPI OAuth2/JWT docs](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt), [OWASP FastAPI Security Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/FastAPI_Security_Cheat_Sheet.html)).
- **Note on Argon2id RAM cost:** Default `memory_cost=65536` (64 MiB) is great on a 2–12 GB OCI VM, **but** watch concurrency on a 512 MB/1 GB VM (`4` simultaneous signups = 256 MiB spike!). Use an `asyncio.Semaphore(2)` / threadpool around hashing + tune `memory_cost` carefully if running on 1 GB RAM (see Doc `10`).

### 2.6 Notifications: Web Push (VAPID + `pywebpush`) vs Firebase Cloud Messaging (FCM)

| Criterion | **Standard Web Push + VAPID (`pywebpush`) (Selected)** | Firebase Cloud Messaging (FCM) |
|---|---|---|
| Account / SDK lock-in | None — generate ECDSA P-256 VAPID keypair locally | Requires Google Firebase project + service account + client SDK |
| Cost | ₹0 forever (RFC 8030 uses browser vendors' own push relays free) | ₹0 free tier |
| Browser support | Chrome, Edge, Firefox, Safari macOS 16.1+, iOS/iPadOS 16.4+ **Home Screen PWA** | Same underlying Web Push on browsers + native mobile apps |
| Walkthrough clarity | Simple, standards-based, zero black-box SDK | Extra cloud console setup to explain |

**Verdict:** Standard Web Push + `pywebpush` (requires Python ≥ 3.10, latest verified on [PyPI](https://pypi.org/project/pywebpush) 2026-08-29) is cleaner, zero-dependency on vendor consoles, and 100% ₹0.

### 2.7 State Management (Frontend): Zustand + TanStack Query vs Redux Toolkit vs React Context

- **React Context alone:** Bad for a ball-by-ball / chat WebSocket stream (re-renders every consumer on every tick).
- **Redux Toolkit:** Heavy boilerplate for a solo 5-day build.
- **Selected: TanStack Query (server REST cache/loading/error states) + Zustand (live WS balls, scoreboard snapshot, chat feed, auth session, connection state).** Zustand allows selective atomic subscriptions (`useMatchStore(s => s.score.runs)`) so a chat message never re-renders the scoreboard!

### 2.8 LLM Providers (Verified Free-Tier Quotas — 2026-12-22)

| Provider | Free Tier Classification | Models & Verified Free Limits (Dec 2026) | Data Privacy / Gotchas |
|---|---|---|---|
| **Groq** | Free Plan (no card) | **Conflict / tightening spotted!** Live headers verified 2026-12-22 (`shahriarlabs.com` / `money-lab.app` Dec 16): **`openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.8-27b`**: **10 RPM / 100 RPD / 8K TPM / 200K TPD**; `openai/gpt-oss-safeguard-20b`: 3 RPM / 100 RPD / 2K TPM; `meta-llama/llama-prompt-guard-2-22m/-86m`: 10 RPM / 100 RPD / 15K TPM / 500K TPD; `whisper-large-v3-turbo`: 10 RPM / 100 RPD. *(Note: `console.groq.com/docs/rate-limits` cached snapshot from 2026-12-13 still listed 30 RPM / 1K RPD! **`llama-3.1-8b-instant` & `llama-3.3-70b-versatile` were shut down Aug 16, 2026.**)* | No default retention for training; up to 30d system reliability/abuse logs (opt-out available in Data Controls). Always verify your org's live caps at `console.groq.com/settings/limits`. |
| **Google Gemini API** | Free Tier (no card, requires GCP project) | Flash and Flash-Lite models available free. **Google no longer publishes fixed per-model RPM/RPD in docs** — check your project in Google AI Studio (`aistudio.google.com/rate-limit`). RPD resets midnight Pacific Time; limits apply per project, not per key. | **Important:** Unpaid Gemini API **uses submitted inputs/outputs to improve Google products** and human reviewers may read them ([Gemini Terms](https://ai.google.dev/gemini-api/terms)). **Never send user emails/PII or sensitive data.** |
| **OpenRouter (`:free`)** | Free Quota (no card) | **20 RPM / 50 RPD** if < $10 all-time credits purchased (rises to 1,000 RPD after $10 purchase). Failed attempts count toward the daily cap. | Emergency fallback only; check ZDR/privacy toggle in OpenRouter settings. |
| **Cloudflare Workers AI** | Free Allocation (no card) | **10,000 Neurons/day**, resets 00:00 UTC; fails hard on exhaustion. | Good backup for short classification/1-line commentary tasks using small open models. |
| **Cerebras** | **Free Trial ONLY** (NOT permanent free!) | $5 one-time credit (expires 30 days), **requires verified payment method**. | Do **not** rely on Cerebras for long-term ₹0 uptime past 30 days (live link required until 31 Jan!). |

**Key Engineering Takeaway:** A continuous `demo` match (1 ball every 3 seconds) emits **28,800 balls/day**. Even combining multiple free LLM providers will **not** cover 28,800 uncached calls/day. Therefore **caching + active-viewer gating + priority quota pools + grounded template fallback** (detailed in [07-ai-system-design.md](07-ai-system-design.md)) is a **mandatory architectural requirement**, not an optimization.

---

## 3. Hosting Platforms Snapshot (Summary — Full Comparison in Doc 09)

| Platform | Classification | Key Limits Verified 2026-12-22 | Verdict for Krikbuzz Live |
|---|---|---|---|
| **Cloudflare Pages** | Always Free | Unlimited static requests/bandwidth, 500 builds/mo, 20k files, 100 custom domains, no card | **Selected for Frontend** |
| **Oracle Cloud Always Free** | Always Free (card verification required) | **Ampere A1 halved June 2026:** 2 OCPUs / 12 GB RAM (1,500 OCPU-h / 9,000 GB-h), up to 2× AMD Micro (1/8 OCPU, 1 GB RAM), 200 GB block storage (min 47 GB boot/VM), 10 TB egress/mo. Idle reclamation if 7d p95 CPU, network, & (A1) memory all < 20%. | **Selected for Backend + PG + Caddy (+ optional Redis)** |
| **Render Free** | Free Quota w/ Sleep & Expiry | Web: 0.1 CPU / 512 MB, 750 h/mo, sleeps after 15m without *inbound* HTTP/WS traffic (~1 min wake). **Postgres: expires after 30 days (+14d grace)!** Key Value: 25 MB non-persistent. | **Rejected as Primary** (30d DB expiry < 40d window to 31 Jan; cold starts hurt live demo) |
| **Railway Free** | Free Monthly Credit (no card) | Updated 2026-12-04: **$5/mo credit**, sleeps 5–10m without outbound traffic, max 0.5 GB RAM / 1 vCPU / 0.5 GB vol. RAM costs $10/GB-mo → 500 MB always-on burns entire $5/mo leaving $0 for CPU/PG. | **Rejected as Primary** (budget exhausts fast if always-on) |
| **Fly.io Free** | Trial / Card-Required Credit | Re-launched 2026-11-23: $1 for 7d w/o card (stops after 5m runtime!); $5/mo w/ card, crossing $5 bills Developer from $0! | **Rejected** (risk of accidental billing past $5) |
| **Vercel Hobby** | Free Tier (non-commercial) | WebSockets GA Oct 2026 **but capped at 300s max duration on Hobby** (closes socket → 504). No persistent simulator loop. | **Rejected for Backend** (usable as alt static frontend) |
| **Neon Free** | Always Free w/ Usage Cap | 1 GB/project, 100 CU-h/mo, scales to zero after 5m, no inactivity pause. **24/7 simulator = 720h × 0.25 CU = 180 CU-h/mo > 100 CU-h!** | **Not usable for 24/7 writer**; viable only if simulator pauses when idle |
| **Supabase Free** | Free Tier w/ Pause | 500 MB DB, 5 GB egress, pauses after 7d low activity (simulator keeps active). 1.15M unpruned balls ≈ 350 MB. | Viable backup DB *only with row pruning* |
| **Koyeb Free** | Free Tier | 1 web service (512 MB / 0.1 vCPU); free Postgres limited to **5 hours active time**. | **Rejected** for DB |
| **Upstash Redis Free** | Free Tier (no card) | 250 MB, **500K commands/mo**, 10 GB bandwidth; deletes after ~30d zero activity. | Not ideal for high-freq chat/ball Pub/Sub loop; self-host Redis/Valkey on OCI VM instead |

---

## 4. Verified Official Documentation References (Checked 2026-12-22)

- FastAPI Security (OAuth2 + `PyJWT` + `pwdlib`): https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt
- FastAPI Release Notes: https://fastapi.tiangolo.com/release-notes
- OWASP FastAPI Security Cheat Sheet: https://cheatsheetseries.owasp.org/cheatsheets/FastAPI_Security_Cheat_Sheet.html
- `pwdlib` on PyPI: https://pypi.org/project/pwdlib
- `pywebpush` on PyPI: https://pypi.org/project/pywebpush
- `vite-plugin-pwa`: https://github.com/vite-pwa/vite-plugin-pwa
- W3C Push API: https://www.w3.org/TR/push-api/
- MDN Push API: https://developer.mozilla.org/en-US/docs/Web/API/Push_API
- Apple Web Push Docs: https://developer.apple.com/documentation/usernotifications/sending-web-push-notifications-in-web-apps-and-browsers
- WebKit Safari 26 Features: https://webkit.org/blog/17333/webkit-features-in-safari-26-0
- Groq Rate Limits: https://console.groq.com/docs/rate-limits
- Groq Data Retention: https://console.groq.com/docs/your-data
- Gemini API Pricing & Terms: https://ai.google.dev/gemini-api/docs/pricing | https://ai.google.dev/gemini-api/terms
- Gemini API Rate Limits: https://ai.google.dev/gemini-api/docs/rate-limits
- OpenRouter Limits & Privacy: https://openrouter.ai/docs/api_reference/limits | https://openrouter.ai/docs/guides/privacy/data-collection
- Cloudflare Workers AI Pricing: https://developers.cloudflare.com/workers-ai/platform/pricing
- Cerebras Rate Limits: https://inference-docs.cerebras.ai/support/rate-limits
- Cloudflare Pages Limits: https://developers.cloudflare.com/pages/platform/limits/
- Oracle Cloud Always Free Resources: https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm
- Oracle Cloud Free FAQ: https://www.oracle.com/cloud/free/faq
- Render Free Tier Docs: https://render.com/docs/free | https://render.com/changelog/free-web-services-now-remain-active-while-receiving-websocket-messages
- Railway Free Plan & Pricing: https://docs.railway.com/pricing/free-plan | https://docs.railway.com/pricing/plans
- Fly.io Free Plan & WebSockets: https://docs.fly.io/about/free-plan | https://docs.fly.io/networking/websockets
- Vercel WebSockets Limit: https://vercel.com/kb/guide/do-vercel-serverless-functions-support-websocket-connections
- Neon Free Plan & Plans: https://neon.com/faqs/free-plan-limits-and-quotas | https://neon.com/docs/introduction/plans
- Supabase Free Pausing & Billing: https://supabase.com/docs/guides/platform/free-project-pausing | https://supabase.com/docs/guides/platform/billing-on-supabase
- Upstash Redis Billing: https://upstash.com/docs/redis/overall/billing
- Koyeb Pricing FAQ: https://www.koyeb.com/docs/faqs/pricing
- Let's Encrypt Rate Limits: https://letsencrypt.org/docs/rate-limits
