# Krikbuzz Live — Architecture & Engineering Documentation

| Metadata | Value |
|---|---|
| **Status** | Draft (Awaiting Owner Review) |
| **Last reviewed** | 2026-12-26 |
| **Competition** | India AI Open by AccioJob — Round 2 (Full Stack Developer · Build · Solo) |
| **Project** | Krikbuzz Live (`demo` always-live cricket match centre with AI) |
| **Phase** | Foundation (`8cc2704`), M1 (`1a21354`), M2 (`ae707c9`), M3 (`c191216`), M4 (`490ee9c`), & M5 (`6d9836d`, CI run `51963054168`) merged on `main`; **M6 AI Commentary, Grounded Ask & G2 Innings Summary (`20261226_0006`, `10 of 11` tables live)** on `feat/ai-commentary-ask-match` (PR pending); live public deploy & live LLM API keys blocked on owner credentials |
| **Primary sources** | [PROBLEM_STATEMENT.md](../initial-doc/PROBLEM_STATEMENT.md), [ROUND_2_RULES_AND_BUILD_GUIDE.md](../initial-doc/ROUND_2_RULES_AND_BUILD_GUIDE.md) |
| **Important unresolved decisions** | Submission deadline (26 vs 27 Dec), Oracle Cloud card availability, Primary LLM quota ceiling *(M4 implemented defaults: cumulative leaderboard w/ `?cycle=`, 1-indexed `over`)* |

---

## 1. Project Overview

**Krikbuzz Live** is a real-time, mobile-first cricket match centre engineered for the **India AI Open Round 2 (Full Stack Developer · Build)** challenge. Its core engineering challenge is **reliable, low-latency real-time delivery** combined with **deterministic cricket scoring**, **grounded AI features**, and **₹0 total infrastructure cost** that remains live until **31 January 2027**.

This documentation set serves as the single reviewable blueprint alongside living status syncs as vertical slices land.

> **Review & Edit Workflow:** Every document in `docs/` is set to `Status: Draft`. Manually edit any decision directly in Markdown before asking to start implementation; subsequent sessions must re-read `docs/` and honor your edits rather than overwriting them. Do not mark a document `Approved` until you explicitly approve it.

---

## 2. Source-of-Truth Hierarchy

When resolving conflicts, follow this strict order:

1. **Official Problem Statement & API Contract** ([PROBLEM_STATEMENT.md](../initial-doc/PROBLEM_STATEMENT.md))
2. **Official Round 2 Rules & Competition Instructions** ([ROUND_2_RULES_AND_BUILD_GUIDE.md](../initial-doc/ROUND_2_RULES_AND_BUILD_GUIDE.md), [acciojob.com/aiopen/rules](https://acciojob.com/aiopen/rules), [indiaaiopen.acciojob.com/aiopen/](https://indiaaiopen.acciojob.com/aiopen/))
3. **Current Official Platform Documentation** (verified **2026-12-22**, cited with URLs inside each doc)
4. **Engineering Analysis & Recommendations** (clearly labeled as recommendations, not mandates)

---

## 3. Documentation Navigation

| # | Document | Purpose | Status | Dependencies |
|---|---|---|---|---|
| 00 | [README.md](README.md) | Index, navigation, reading order, decision status | Draft | All |
| 01 | [01-requirements-analysis.md](01-requirements-analysis.md) | Mandatory/G/Bonus requirements, point mapping, FR/NFR, ambiguities & conflicts | Draft | `initial-doc/*`, official site |
| 02 | [02-system-architecture.md](02-system-architecture.md) | Modular monolith topology, component boundaries, data flows, Mermaid diagrams | Draft | `01` |
| 03 | [03-technology-stack-and-decisions.md](03-technology-stack-and-decisions.md) | Verified stack comparisons, alternatives, exact rationale, official doc links | Draft | `01`, `02` |
| 04 | [04-database-design.md](04-database-design.md) | PostgreSQL ER diagram, **11-table schema** (6 implemented via `20261225_0004` incl. `over_settlements`), constraints, indexes, looping cycle model | Draft | `01`, `02`, `03` |
| 05 | [05-api-specification.md](05-api-specification.md) | Full REST contract (M1–M4 implemented + planned M5–M6/B2 extensions), schemas, status codes, errors | Draft | `01`, `04` |
| 06 | [06-websocket-and-realtime-design.md](06-websocket-and-realtime-design.md) | Race-free replay-to-live handoff, FIFO chunk-drain, `prediction_scored`, heartbeats, Redis Pub/Sub (G1) | Draft | `02`, `04`, `05` |
| 07 | [07-ai-system-design.md](07-ai-system-design.md) | Provider adapter, commentary caching for free-tier limits, grounded Ask the Match, moderation, G2 summary | Draft | `01`, `03`, `04` |
| 08 | [08-frontend-and-pwa-design.md](08-frontend-and-pwa-design.md) | React/Vite/TS/Tailwind architecture, routes, state, offline PWA, Web Push (VAPID) | Draft | `02`, `03`, `05`, `06` |
| 09 | [09-deployment-and-infrastructure.md](09-deployment-and-infrastructure.md) | ₹0 hosting comparison (3+ options), OCI + Cloudflare Pages blueprint, Docker/Caddy/HTTPS, backups | Draft | `02`, `03`, `04`, `06` |
| 10 | [10-security-design.md](10-security-design.md) | Argon2id (`pwdlib`), `PyJWT`, RBAC, CORS, rate limits, WS auth, secret management, push security | Draft | `04`, `05`, `06`, `08`, `09` |
| 11 | [11-testing-and-quality-assurance.md](11-testing-and-quality-assurance.md) | Evaluation-mapped test matrix (real M1–M4 results, `m4_benchmark.py` JSON, 0 fabricated results), 50-WS plan | Draft | `01`, `04`–`10` |
| 12 | [12-development-roadmap.md](12-development-roadmap.md) | 12-phase build plan (M1–M3 merged, M4 local PR pending, M5–M6/deploy pending) | Draft | `01`–`11` |
| 13 | [13-project-directory-structure.md](13-project-directory-structure.md) | Maintainable monorepo layout, module ownership, key files and rationale | Draft | `02`, `03`, `08`, `09`, `12` |
| 14 | [14-ai-walkthrough-preparation.md](14-ai-walkthrough-preparation.md) | 20-minute AI walkthrough prep: expected questions, architecture proofs, failure & 100k scaling analysis | Draft | `02`, `04`, `06`, `07`, `09` |
| 15 | [15-architecture-decision-records.md](15-architecture-decision-records.md) | ADR register (ADR-001 through ADR-012) + unresolved decisions awaiting approval | Draft | All |
| 16 | [16-validation-report.md](16-validation-report.md) | Cross-document consistency checklist, **R-01..R-14 Risk Register**, verified M3 fixes, approvals needed | Draft | All |

---

## 4. Recommended Reading Order

1. **Product & Scope (10 min):** `01` → `02` → `15` (summary of decisions)
2. **Core Technical Engine (25 min):** `04` → `05` → `06` → `07`
3. **Client & Delivery (20 min):** `03` → `08` → `09` → `10`
4. **Execution & Defense (15 min):** `11` → `12` → `13` → `14` → `16`

---

## 5. High-Level Architecture Decision Status

| Area | Proposed Decision | Status |
|---|---|---|
| Architecture Style | Modular Monolith (single FastAPI backend + PostgreSQL + optional Redis) | Proposed — Awaiting Approval |
| Frontend & Mobile | Single responsive React + Vite + TypeScript + Tailwind CSS + installable PWA (`vite-plugin-pwa`, `injectManifest`) | Proposed — Awaiting Approval |
| Backend | Python 3.12 + FastAPI + Uvicorn + SQLAlchemy 2.0 (async / `asyncpg`) + Alembic | Proposed — Awaiting Approval |
| Auth & Passwords | `pwdlib[argon2]` (Argon2id) + `PyJWT` (HS256 pinned) — *avoiding `passlib` and `python-jose`* | Proposed — Awaiting Approval |
| Database | PostgreSQL 16/17 with monotonic `matches.current_seq` row lock + immutable `deliveries` event log | Proposed — Awaiting Approval |
| Realtime & G1 | Native FastAPI WebSockets + subscribe-buffer-replay-drain handoff; optional `RedisPubSubBroker` | Proposed — Awaiting Approval |
| AI Providers | Provider-agnostic `LLMProvider` adapter: Groq primary → Gemini Flash-Lite fallback → Cloudflare Workers AI / OpenRouter emergency → deterministic template fallback | Proposed — Awaiting Approval |
| Commentary Quota Strategy | Event-template commentary cache + active-viewer gating + quota priority pool (solves 28,800 balls/day vs free-tier caps) | Proposed — Awaiting Approval |
| ₹0 Hosting | **Hybrid Primary:** Cloudflare Pages (Frontend) + Oracle Cloud Always Free VM (Backend, PG, Caddy, optional Redis) — *subject to card verification & A1 capacity* | Proposed — Needs Owner Confirmation |
| Bonus Features | Priority order: (1) PWA offline scoreboard, (2) Web Push wicket alerts (`pywebpush` + VAPID), (3) G2 innings summary; Voice Ask last | Proposed — Awaiting Approval |

---

## 6. Document Dependency Graph

```mermaid
flowchart TD
    SRC["initial-doc & Official Rules"] --> D01["01 Requirements Analysis"]
    D01 --> D02["02 System Architecture"]
    D01 --> D03["03 Tech Stack & Decisions"]
    D02 --> D04["04 Database Design"]
    D03 --> D04
    D04 --> D05["05 API Specification"]
    D04 --> D06["06 WebSocket & Realtime"]
    D05 --> D06
    D03 --> D07["07 AI System Design"]
    D04 --> D07
    D05 --> D08["08 Frontend & PWA Design"]
    D06 --> D08
    D02 --> D09["09 Deployment & Infra"]
    D03 --> D09
    D06 --> D09
    D05 --> D10["10 Security Design"]
    D06 --> D10
    D09 --> D10
    D06 --> D11["11 Testing & QA"]
    D07 --> D11
    D10 --> D11
    D11 --> D12["12 Development Roadmap"]
    D02 --> D13["13 Directory Structure"]
    D09 --> D13
    D06 --> D14["14 Walkthrough Prep"]
    D07 --> D14
    D09 --> D14
    D12 --> D15["15 ADR Register"]
    D14 --> D16["16 Validation Report"]
    D15 --> D16
```

---

## 7. Quick Fact Checks Discovered During Research (2026-12-22)

Four research findings materially shaped this blueprint:

1. **Oracle Cloud Always Free A1 was halved on 15 June 2026** from 4 OCPU / 24 GB RAM to **2 OCPUs / 12 GB RAM** (1,500 OCPU-hours / 9,000 GB-hours per month).
2. **Groq free-tier rate limits were tightened in mid-December 2026** (10 RPM / 100 RPD on `openai/gpt-oss-20b`, `openai/gpt-oss-120b`, `qwen/qwen3.8-27b` verified live Dec 22, down from 30 RPM / 1K RPD on Dec 13 docs; `llama-3.1-8b-instant` and `llama-3.3-70b-versatile` were shut down Aug 16, 2026). A naive 24/7 ball simulator emits **28,800 balls/day**, which exceeds every free-tier cloud LLM quota — hence our caching + gating + fallback architecture.
3. **Render Free Postgres expires in 30 days**, violating the requirement to keep the live link up until **31 Jan 2027** (**40 days** from 22 Dec 2026).
4. **Neon Free Postgres (100 CU-hours/month)** cannot stay awake 24/7 for a 3-second simulator (`720 h × 0.25 CU = 180 CU-hours/month` → exhausts around day 16–17).

Full citations and verification dates appear in [03-technology-stack-and-decisions.md](03-technology-stack-and-decisions.md), [07-ai-system-design.md](07-ai-system-design.md), and [09-deployment-and-infrastructure.md](09-deployment-and-infrastructure.md).
