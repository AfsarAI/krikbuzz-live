# 01 — Requirements Analysis

| Metadata | Value |
|---|---|
| **Status** | Draft |
| **Last reviewed** | 2026-12-22 |
| **Source-of-truth tier** | Tier 1 (Official Problem Statement) & Tier 2 (Official Round 2 Rules) |
| **Related documents** | [02-system-architecture.md](02-system-architecture.md), [04-database-design.md](04-database-design.md), [05-api-specification.md](05-api-specification.md), [11-testing-and-quality-assurance.md](11-testing-and-quality-assurance.md) |
| **Open decisions** | Deadline confirmation (26 vs 27 Dec), `over` indexing (1-based vs 0-based), `demo` loop cycle leaderboard behavior, exact bonus scope |

---

## 1. Source Verification Summary

Sources inspected directly on **2026-12-22**:

| Source | Type | Key Content Verified |
|---|---|---|
| [PROBLEM_STATEMENT.md](../initial-doc/PROBLEM_STATEMENT.md) | Local official transcription | Full API contract, M1–M7, G1–G2, Bonus, 100+30 point rubric, walkthrough topics |
| [ROUND_2_RULES_AND_BUILD_GUIDE.md](../initial-doc/ROUND_2_RULES_AND_BUILD_GUIDE.md) | Local rules + FAQs transcription | Solo window, fresh repo, 31 Jan uptime, AI walkthrough rules, 26 vs 27 Dec discrepancy |
| [indiaaiopen.acciojob.com/aiopen/](https://indiaaiopen.acciojob.com/aiopen/) | Public landing page (live fetched 2026-12-22) | Shows "Round 2 · Build + walkthrough 21–27 Dec", timeline "27 Dec", final results "11 Jan", company interviews "from 12 Jan" |
| [acciojob.com/aiopen/rules](https://acciojob.com/aiopen/rules) | Public rules page (live fetched 2026-12-22) | Shows "**26 Dec, 11:59 PM:** Round 2 submission", fresh repo after 21 Dec, live link up until 31 Jan, 15–20 min AI walkthrough, camera & mic on |

> Note: `https://indiaaiopen.acciojob.com/aiopen/rules` returned HTTP 404 on 2026-12-22; the active rules page is hosted at `https://acciojob.com/aiopen/rules`. Private logged-in dashboard pages were not accessed.

---

## 2. Official Conflicts & Discrepancies (Preserved Explicitly)

| # | Topic | Conflict Found | Action / Policy |
|---|---|---|---|
| C1 | **Submission Deadline** | `26 Dec 2026, 11:59 PM IST` (public rules page `acciojob.com/aiopen/rules` and "Round 2: Build" rules card) **vs** `27 Dec 2026, 11:59 PM IST` (`indiaaiopen.acciojob.com/aiopen/`, shortlisted dashboard banner, "How Round 2 works" card, and FAQ) | **Flagged.** Treat **26 Dec 2026, 11:59 PM IST** as the hard internal cutoff (target submission earlier on 26 Dec). Confirm the exact timestamp in the logged-in submission portal and ask AccioJob support (9 AM–10 PM) in writing. |
| C2 | **Bonus Cap vs Rubric** | Evaluation table lists 100 core points + **+30 bonus**; FAQ states: *"100 core points plus up to 30 bonus, **capped at 100**."* | Bonus points help recover missed core points rather than pushing total above 100. Therefore, **core mandatory items must still come first** because they are the lowest-risk path to 100. |
| C3 | **Window Length ("5 days" vs "6 days" vs "21–27 Dec")** | Rules guide says "Solo, 5 days: 21 Dec, 12 AM to 27 Dec, 11:59 PM IST" (actually 7 calendar days); public landing FAQ says "six days" (matches 21–26 Dec inclusive). | Reinforces C1 — plan engineering execution strictly for completion before **26 Dec evening IST**. |

---

## 3. Problem Statement Interpretation

Krikbuzz Live is **not** a static scoreboard dashboard. The organizer explicitly tests:

1. **Automated contract compliance** against exact REST endpoints and WebSocket query/event contracts.
2. **Real-time delivery correctness** with **50 concurrent WebSocket clients** on the deployed public URL (< 1 second delivery per ball, zero dropped or duplicated balls on reconnect).
3. **Deterministic correctness** of cricket scoring (legal balls vs extras), prediction locking/scoring, rate limiting, and role enforcement on the server.
4. **AI discipline & guardrails**: non-blocking per-ball commentary grounded only in ball data, grounded "Ask the Match" that refuses unsupported queries instead of fabricating numbers, and chat moderation returning HTTP 422.
5. **Solo ownership & walkthrough comprehension**: 50% of the Round 2 score is a 15–20 minute AI walkthrough checking that the builder understands every architectural trade-off and line of code.

---

## 4. Official Mandatory Requirements (M1–M7)

| ID | Area | Official Requirement | Engineering Interpretation & Pass Condition |
|---|---|---|---|
| **M1** | Auth & Roles | Sign up and log in; roles `fan` and `admin` enforced on the server; Bearer token auth. | Secure Argon2id password hashing (`pwdlib`), signed JWT (`PyJWT`), signup always assigns `fan`, admin seeded via env/CLI, protected endpoints return `401` if unauthenticated and `403` if insufficient role. |
| **M2** | Live Feed & Scoring | Always-live `demo` match (≥ 1 ball every 3s, looping forever); every delivery persisted with monotonic `seq`; scoreboard shows runs, wickets, overs (legal balls only), run rate — correct to the ball. | Atomic DB transaction locks `matches` row, increments `current_seq`, computes `is_legal` (`false` for `wide`/`no_ball`), computes running totals, persists delivery before broadcast. |
| **M3** | Realtime | WebSocket at `/ws?matchId=<id>&since=<seq>`; JSON events with `"type": "ball"` and increasing integer `"seq"`; < 1 s delivery to every fan; reconnecting client sends last `seq` and receives every missed ball in order before live ones. | Subscribe-buffer-replay-drain protocol prevents replay-to-live race conditions; client deduplicates by `seq`; slow clients are dropped cleanly without blocking fast clients. |
| **M4** | Predictions & Leaderboard | Predict runs bucket (`0-5`, `6-10`, `11+`) before each over; locked when over starts; one prediction per fan per over; scored after over ends (`10` exact, `3` adjacent, `0` otherwise); live leaderboard. | Adjacent pairs: `0-5 ↔ 6-10` and `6-10 ↔ 11+` (`0-5 ↔ 11+` = `0` pts). DB `UNIQUE` constraint prevents duplicates even under concurrent requests; server checks lock status before accepting. |
| **M5** | Fan Chat | Match-specific realtime chat; persistent storage; rate limit **5 messages per 10 seconds**; AI moderation blocks abuse with **HTTP 422**. | Sliding-window rate limit (`429`) keyed by `(user_id, match_id)` (or `user_id` globally — see Ambiguity A6); moderation runs *before* broadcasting; rejected text never reaches other fans. |
| **M6(a)** | AI Commentary | One line of AI commentary for every ball, generated from ball data only, never blocking the live feed; graceful LLM failure handling. | Ball persists and broadcasts immediately (`commentary_status: "pending"`); async background worker attaches commentary via a follow-up `commentary` WS event; cache + template fallback guarantee every ball gets grounded text even under quota exhaustion or outage. |
| **M6(b)** | Ask the Match | Answer questions like *"who is the top scorer?"*, current score, wickets, run rate strictly from stored match data; never invent a number; refuse questions stored data cannot answer. | Deterministic intent/SQL fact retrieval layer builds an authoritative `MatchFacts` JSON snapshot; LLM phrases only those facts; post-generation numeric verifier checks every number in output against `MatchFacts` or falls back to deterministic template/refusal. |
| **M7** | Product Quality | Mobile-first responsive UI; loading, empty, error states; reconnection indicator; keyboard accessibility; screen-reader basics. | Single responsive React PWA; ARIA live regions for score/wickets (polite/assertive), focus management, skip links, visible connection/offline banners, explicit retry/empty states. |

---

## 5. Good-to-Have & Bonus Requirements

| ID | Feature | Official Classification | Priority & Feasibility Assessment |
|---|---|---|---|
| **G1** | Scale WebSocket hub across 2 instances with Redis Pub/Sub | Good to have (no separate line in rubric; strengthens Engineering & Walkthrough) | **Medium.** Abstract `EventBroker` interface from Day 1; implement `RedisPubSubBroker` behind env toggle `REDIS_URL` once core is verified. |
| **G2** | AI innings summary with 3 highlights when an innings ends | Good to have (strengthens AI Features) | **High-value / Low-effort.** Only 1 LLM call per innings end (negligible quota impact), stored in `innings_summaries`, grounded in SQL innings aggregates + key wicket/boundary `seq` citations. |
| **B1** | Offline scoreboard using PWA | Bonus (part of +30 pool, capped at 100) | **Highest ROI Bonus.** Built directly into the single React Vite app using `vite-plugin-pwa` (`injectManifest`) + Workbox + IndexedDB snapshot cache. Clearly marks cached data as Offline. |
| **B2** | Push notifications for wickets | Bonus (part of +30 pool, capped at 100) | **High ROI / Zero-Cost Bonus.** Standard Web Push (RFC 8030) + VAPID + `pywebpush` + Service Worker. Works on Chrome/Edge/Firefox desktop & Android, and iOS 16.4+ **Home Screen** PWAs only. |
| **B3** | Voice "Ask the Match" | Bonus (part of +30 pool, capped at 100) | **Lowest Priority.** Browser Web Speech API (`SpeechRecognition`) has uneven Firefox/mobile support; Groq Whisper free tier is now capped at 100 RPD (Dec 2026). Defer unless core + B1 + B2 + G2 are 100% live and tested. |

---

## 6. Evaluation Rubric Mapping

| Area | Points | Mapped Requirements | Highest-Risk Failure Modes |
|---|---:|---|---|
| **Realtime** | **20** | M3, G1 | WS disconnect on sleep/proxy timeout, replay-to-live gap/duplicate, >1 s fan-out under 50 clients, slow client blocking broadcast |
| **AI features** | **18** | M6(a), M6(b), G2 | LLM hallucinating stats, blocking ball broadcast, failing silently on HTTP 429/outage, exhausting free-tier RPD on looping demo |
| **Predictions & leaderboard** | **15** | M4 | Race-condition duplicate predictions, wrong adjacent-bucket logic, accepting prediction after over starts, scoring before over finishes |
| **Engineering** | **15** | M7, tests, docs, commits | Missing contract tests, broken mobile UX, no accessibility, single giant commit, missing README / `.env.example` |
| **Live feed & data model** | **12** | M2 | Counting wides/no-balls as legal balls, non-monotonic `seq`, scoreboard drifting from deliveries, demo simulator stopping |
| **Auth & roles** | **10** | M1 | Accepting `role: "admin"` on signup, client-only admin check, missing 401/403, weak/broken password hashing |
| **Fan chat** | **10** | M5 | Wrong rate-limit window (e.g., per-minute instead of 5/10s), returning 400 instead of 422 on abuse, broadcasting unmoderated text |
| **Bonus** | **+30** *(capped at 100 total)* | B1, B2, B3 | Unfinished bonus UI buttons that fail live — **only ship bonuses verified on the public link** |
| **Core Total** | **100** | | **Final Round 2 = 50% Project + 50% AI Walkthrough** |

---

## 7. Functional Requirements (FR)

- **FR-01:** Users can register (`email`, `password`, `name`), always receiving role `fan`, and authenticate via email/password returning a Bearer JWT.
- **FR-02:** An admin user exists (provisioned securely via env vars / seed CLI, never hardcoded in repo) and is the only role allowed to call `POST /api/matches/:id/simulate` and admin endpoints.
- **FR-03:** Match `demo` is automatically seeded and kept continuously live, emitting at least 1 persisted delivery every 3 seconds and looping cleanly after Innings 2 ends.
- **FR-04:** Each delivery assigns a unique, strictly increasing `seq` (`BIGINT`) per match and records batter, non-striker, bowler, batter runs, extra runs, extras type, legal flag, wicket details, running totals, and UTC timestamp.
- **FR-05:** Scoreboard derives runs, wickets, legal balls, overs display (`X.Y`), run rate, current innings, target/required run rate (Innings 2), batting scorecard, and bowling figures strictly from persisted deliveries.
- **FR-06:** REST endpoint `GET /api/matches/:id/balls?since=<seq>` returns all balls with `seq > since` in ascending order; WebSocket `/ws?matchId=<id>&since=<seq>` replays missed balls in order before streaming live balls without gap or duplication.
- **FR-07:** Fans submit one prediction per `(match, cycle, innings, over)` with bucket `0-5`, `6-10`, or `11+` strictly before the first delivery of that over is persisted.
- **FR-08:** Predictions lock immediately when the target over begins (first delivery of that over — legal or illegal — starts the over) and score automatically upon completion of that over (6 legal balls, or innings ended early).
- **FR-09:** Leaderboard ranks users deterministically from persisted scored predictions.
- **FR-10:** Authenticated fans post match-scoped chat messages subject to a 5 messages / 10 seconds sliding-window limit (`HTTP 429`) and content moderation (`HTTP 422` for abusive/hate/harassment/explicit content). Approved messages persist and broadcast in real time.
- **FR-11:** Every delivery triggers asynchronous, non-blocking commentary generation grounded only in that delivery's persisted data (plus optional match state context like current score/batter/bowler).
- **FR-12:** `POST /api/matches/:id/ask` accepts natural-language questions, retrieves deterministic facts from PostgreSQL, refuses unsupported questions (weather, injury history, future predictions, external stats not in DB), and never invents statistics.
- **FR-13:** Innings end generates and persists a 3-highlight grounded summary (G2).
- **FR-14:** Users can install the app as a PWA, view the last cached scoreboard offline with an explicit stale indicator (B1), and opt in/out of wicket Web Push notifications (B2).

---

## 8. Non-Functional Requirements (NFR)

| Category | Target | Verification / Notes |
|---|---|---|
| **Realtime Latency** | < 1,000 ms (p95 & max target) from DB commit to client WS receipt across **50 concurrent clients** on the live public URL | Automated WS load test (50 clients) — *not yet executed* |
| **Correctness & Durability** | Zero lost deliveries on server restart (persist-before-broadcast); zero duplicate `seq` per match; zero duplicate predictions per user/over | DB unique constraints + transactional tests |
| **Resilience** | Live feed continues at 1 ball / 3s even when LLM provider returns 429/500/timeout or Redis is down (single-instance fallback) | Fault-injection tests |
| **Availability Window** | Live public link continuously reachable until **31 Jan 2027** (≥ 40 days from 22 Dec 2026) | Free-tier expiry & sleep audit; uptime monitor |
| **Cost Target** | **₹0** total infrastructure expenditure | Verified free-tier quotas (see Doc `09`) |
| **Security** | Argon2id password hashing, pinned JWT algo, server-side RBAC, CORS allowlist, parameterized SQL, XSS-safe React rendering, secret-free repo | Security review & negative auth tests |
| **Accessibility** | WCAG 2.1 AA basics: keyboard navigation, visible focus ring, contrast ≥ 4.5:1, ARIA live regions, semantic landmarks | Manual + Lighthouse/axe check |
| **Responsive UX** | Usable from `360px` mobile portrait to `1440px+` desktop widescreen from a single codebase | Playwright viewport checks |
| **Throughput Honesty** | Explicitly designed & target-tested for **50–500 concurrent WS clients** on a single small VM; **no unverified 100k-user claim** | Scaling bottleneck math documented in Doc `06` & `14` |

---

## 9. Ambiguities, Edge Cases & Open Questions

These items are **not** completely pinned down by the official brief. Our proposed defaults are noted and open for your edit:

| ID | Ambiguity | Proposed Default | Impact if Changed |
|---|---|---|---|
| **A1** | **Over numbering in `POST /api/matches/:id/predictions` (`over` field)** — Is the first over `0` (0.1–0.6) or `1` (0.1–0.6)? | **1-indexed (`1..N`)**, matching how fans say "predict Over 1" and `over_number=1` covering balls `0.1`–`0.6`. Expose `open_prediction_over` in `GET /api/matches`. | Affects validation tests if organizer tests pass `over: 0` or `over: 1`! Document clearly in README and API spec; verify against UI. |
| **A2** | **Demo match looping vs `predictions` uniqueness** — When `demo` loops forever, can fans predict Over 2 again in Loop 2 without hitting duplicate error? | Track internal `cycle_number` on `matches`, `innings`, and `predictions`; `UNIQUE(match_id, cycle_number, innings_number, over_number, user_id)`. | Without `cycle_number`, predictions freeze forever after the first ~10 minutes! |
| **A3** | **Leaderboard scope across `demo` loops** — Cumulative all-time points vs current cycle only? | **Cumulative across cycles** for `demo` (so evaluators checking the leaderboard after a loop transition still see earned points!), with optional `?cycle=<n>` query param. Reset only on explicit admin wipe. | Needs approval; see ADR-006. |
| **A4** | **When does an over "start" (prediction lock) and "end" (scoring)?** | Locks as soon as **any delivery** (including wide/no-ball) for `(cycle, innings, over)` is persisted — so you cannot predict Over 2 after Over 2's first wide! Scores immediately when the 6th legal ball of that over is persisted OR the innings ends early (all-out). | Ensures zero live-betting arbitrage on wides/no-balls. |
| **A5** | **Adjacent bucket scoring** — Confirm boundary rules. | Buckets ordered `[0-5, 6-10, 11+]`. Distance `0` → `10` pts; distance `1` → `3` pts (`0-5 ↔ 6-10` or `6-10 ↔ 11+`); distance `2` → `0` pts (`0-5 ↔ 11+`). | Straightforward from M4 wording. |
| **A6** | **Chat rate-limit scope & HTTP status** — Per-user per-match vs global per-user? | **Per-user per-match** (`5` accepted/attempted messages per rolling `10s` window → HTTP `429 Retry-After`). Count blocked moderation attempts? **Recommendation:** count *all* non-empty attempts so abusers cannot spam the LLM moderation endpoint at zero cost! | Protects free-tier moderation quota. |
| **A7** | **Wrapper shape for `GET /api/matches` and `GET /api/matches/:id/leaderboard`** | Official brief mandates `{ "balls": [...] }`, `{ "answer": "..." }`, `{ "status": "ok" }`, `{ "token", "user" }`. For matches & leaderboard, match that exact envelope style: `{ "matches": [...] }` and `{ "leaderboard": [...] }`. | Document clearly so automated/manual reviewers see consistent JSON shapes. |
| **A8** | **WebSocket authentication** — Does the automated 50-client test open `/ws?matchId=demo&since=0` **without** a token? | **Allow anonymous read-only WebSocket connections** for live scoreboard, balls, commentary, and approved chat broadcast! Optionally accept `?token=<jwt>` or auth subprotocol/first-frame auth for user-specific events (e.g., personal prediction receipts). | **Critical:** Never reject anonymous `/ws?matchId=demo&since=<seq>` with `403`, or the automated 50-client grading test will fail! |
| **A9** | **What if an innings ends early (all out) during a partial over?** | Score predictions on that partial over using total runs scored in that over before all-out (per standard cricket prediction rules), OR void if zero balls were bowled in that over. Documented clearly in `04` and `05`. | Clean edge-case handling. |
| **A10** | **`POST /api/matches/:id/simulate` payload shape** — Brief does not specify body fields. | Make body **optional** (`{}` or empty body = bowl 1 delivery immediately!). Also accept optional `{ "action": "step" | "start" | "pause" | "set_interval" | "reset_cycle", "interval_ms": 3000, "outcome": ... }` for admin control & deterministic test seeding. | Ensures compatibility whether called with empty body or structured control payload. |
| **A11** | **Demo match length per loop** | **10 overs per innings (T10, 2 innings = ~120 legal balls, ~130–145 total deliveries with extras ≈ 6.5–7.5 min per loop at 3s/ball)** — or T20 (20 overs = ~13 min per loop). **Recommendation: 10 overs per innings** (or 6 overs? T10 = fast enough for evaluators to see over transitions, predictions scoring, innings break + G2 AI innings summary, and full loop during a single 10-minute session!). | Easy config parameter (`overs_per_innings`). |
| **A12** | **What constitutes "Abusive content" for chat moderation?** | Profanity/slurs, hate speech, harassment/threats, doxxing, sexually explicit content, and violent incitement → HTTP `422`. Normal cricket banter ("what a terrible shot!", "RCB choked again!") MUST be allowed! | Prompt tuned explicitly to avoid false positives on sports banter. |
