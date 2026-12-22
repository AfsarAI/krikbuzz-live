# Krikbuzz Live — Round 2 Rules, FAQs & Build Guide
## Krikbuzz Live: a live cricket match centre with AI

> **Contest:** India AI Open by AccioJob  
> **Track / level:** Full Stack Developer · Build  
> **Project:** Krikbuzz Live  
> **Purpose:** Keep the contest instructions, FAQ details, deadline discrepancy, and clearly labelled build recommendations together.

---

## 1. Round 2 at a glance (as shown in the supplied dashboard screenshots)

### Congratulations / submission panel

- Shortlisted in Round 1.
- Build your project and submit it by **Sun 27 Dec, 11:59 PM**.
- Countdown panel displayed: **Sun 27 Dec · 11:59 PM IST**.

### How Round 2 works

| Item | Screenshot wording / meaning |
|---|---|
| Solo, 5 days | 21 Dec, 12 AM to 27 Dec, 11:59 PM IST. No teams. |
| Any stack, any AI tool | Cursor, Claude Code, Copilot, v0 and more. You must understand every line you ship. |
| Step-wise marking | Every requirement scores on its own. Mandatory items count only if they work on your live link. |
| 50% project + 50% walkthrough | They test your live link, then a 20-minute AI walkthrough of your code. Ranked within your level. |

## 2. Round 2: Build rules (as shown in the supplied screenshots)

- **Solo only.** No teams.
- **Any AI tools.** Use whatever helps. You will explain where and why in the walkthrough.
- **Your own work, built in the window.** Start a fresh repo after the brief unlocks on 21 Dec. They read the commit history.
- The rules card says: **Submit by 26 Dec, 11:59 PM:** a repo (or a doc for Data Analyst) and a live link, plus 3 lines on what you built.
- **Keep the live link up until 31 Jan.** Companies open it.

## 3. Round 2: AI walkthrough rules (as shown in the supplied screenshots)

- After you submit.
- 15–20 minutes, one attempt.
- They ask about your build: how your code is structured, what broke and how you fixed it, and where AI helped.
- Camera and mic on. They check it is you who built it.

## 4. FAQs (transcribed from the supplied screenshots)

### When is the last time to submit?

The FAQ says: **Sun 27 Dec, 11:59 PM IST.** Late submissions aren't accepted.

### Can I use AI tools? Can I work in a team?

AI tools, yes. Teams, no. Round 2 is solo.

### Can I change my links after submitting?

No. Links lock once you submit, so check them before you do. If they can't open your repo or live link, you get one chance to fix them and submit again.

### What happens in the AI walkthrough?

After you submit, their AI interviewer spends 20 minutes going through your code with you.

### Do I need to finish everything?

No. Every requirement scores on its own. Mandatory items only count if they work on your live link.

### Can I use code I wrote before?

Start a fresh repo after the brief unlocks. Commits should be spread across the 5 days.

### How is Round 2 scored?

100 core points plus up to 30 bonus, capped at 100. Final score is 50% project and 50% AI walkthrough, ranked within your level.

### How long must my live link stay up?

Until 31 Jan. Use any free tier listed in the brief.

### I'm working. Will my company know?

No. Your participation stays confidential.

### Who do I contact for help?

Tap the chat button. They're available 9 AM to 10 PM.

---

## 5. Deadline discrepancy — verify before submission

The supplied screenshots contain inconsistent dates:

| Source in the screenshots | Deadline shown |
|---|---|
| Shortlisted dashboard banner | Sun 27 Dec, 11:59 PM IST |
| “How Round 2 works” card | 21 Dec, 12 AM to 27 Dec, 11:59 PM IST |
| FAQ: “When is the last time to submit?” | Sun 27 Dec, 11:59 PM IST |
| “Round 2: Build” rules card | 26 Dec, 11:59 PM |

The public AccioJob rules page currently states **26 Dec, 11:59 PM IST** for Round 2 submission. The public event page describes the build + walkthrough window as 21–27 Dec. Because the logged-in dashboard is personalized and the screenshots explicitly show 27 Dec in the banner and FAQ, do not assume either date without checking the active submission page. **Use the deadline shown in your logged-in submission flow and, if possible, get written confirmation from the organizer. Aim to submit earlier than either date.**

Sources checked on 22 Dec 2026:
- Official rules: https://acciojob.com/aiopen/rules
- India AI Open page: https://acciojob.com/aiopen
- Dashboard / registration URL supplied by participant: https://indiaaiopen.acciojob.com/aiopen/

## 6. What matters most in the evaluation

The point allocation in the problem statement totals 100 core points, with up to 30 bonus points (overall cap 100 as stated in the FAQ).

| Priority | Area | Points | Practical meaning |
|---:|---|---:|---|
| 1 | Realtime | 20 | 50 clients; every ball reaches every client within 1 second; reconnect replay works. |
| 2 | AI features | 18 | Commentary and answers are grounded; guardrails prevent fabricated stats. |
| 3 | Predictions and leaderboard | 15 | Correct locking, scoring, and prevention of duplicate predictions. |
| 4 | Engineering | 15 | Contract tests, unit tests, docs, commits, and UX. |
| 5 | Live feed and data model | 12 | Sequenced balls, replay, correct scoreboard. |
| 6 | Auth and roles | 10 | Secure auth and server-enforced roles. |
| 7 | Fan chat | 10 | Realtime delivery, rate limit, AI moderation. |
| — | Bonus | +30 | Any bonus feature that actually works live; total score capped at 100. |

**Key implication:** A polished UI alone will not compensate for a broken live link, missing API contract, incorrect replay, or AI that invents statistics. Every mandatory item must work on the deployed application.

---

# 7. Suggested implementation strategy (recommendations, not official requirements)

## 7.1 Recommended stack

A practical stack for this brief, especially if you want to focus on Python backend engineering:

| Layer | Recommendation | Why |
|---|---|---|
| Frontend | React + Vite + TypeScript | Fast iteration, component-based mobile-first UI. Next.js is also acceptable. |
| Styling | Tailwind CSS | Rapid responsive UI work and consistent design tokens. |
| Backend | Python + FastAPI | Async-friendly APIs and WebSocket support. |
| Database | PostgreSQL | Reliable relational model for users, matches, deliveries, predictions, and chat. |
| ORM / migrations | SQLAlchemy 2 + Alembic | Explicit data model and versioned schema. |
| Realtime | FastAPI WebSockets | Directly satisfies the required WebSocket hub for a single instance. |
| Cache / scale-out | Redis Pub/Sub | Add if you run multiple backend instances; aligns with G1. |
| Authentication | Password hashing + bearer access token | Secure signup/login and protected endpoints. |
| AI provider | Groq or OpenRouter (or another available provider) | LLM for commentary, Q&A, and moderation; isolate provider behind an adapter. |
| Deployment | Any reliable free tier that supports persistent backend processes and WebSockets | The live demo and WebSocket connection must remain available. Verify free-tier sleep limits and WebSocket support before choosing. |

You do not need to use every suggested technology in the brief. Prefer the smallest architecture that reliably passes the contract and live tests.

## 7.2 Build order — prioritize the scoring contract

1. **Project skeleton and health check:** create the fresh repository, frontend/backend structure, environment configuration, `GET /api/health`, and deployment smoke test.
2. **Database and auth:** users, roles, password hashing, signup/login, bearer-token dependency, and server-side authorization.
3. **Match and ball model:** match, innings, delivery, sequence number, legal-ball flag, runs, extras, wicket, and timestamp.
4. **Scoring engine:** derive runs, wickets, overs, and run rate from stored deliveries. Test wides/no-balls and legal deliveries.
5. **Simulator:** admin-only endpoint; seed/run the `demo` match; emit at least one ball every 3 seconds; loop forever.
6. **WebSocket and replay:** persist then publish; support `since` replay in sequence order; prove no gap between replay and live subscription.
7. **Predictions and leaderboard:** one prediction per fan per over, lock at over start, score at over end, and deterministic leaderboard ordering.
8. **Fan chat:** persist messages, broadcast them, enforce 5 messages per 10 seconds, and return HTTP 422 when moderation blocks abuse.
9. **AI features:** asynchronous ball commentary; data-grounded “Ask the match”; safe refusal when stored data cannot answer.
10. **Frontend polish and verification:** responsive scoreboard, ball feed, prediction UI, leaderboard, chat, Ask panel, loading/empty/error states, accessibility basics.
11. **Deployment and evidence:** deploy, run tests against the public URL, test from multiple browser sessions/devices, document setup and API contract.

## 7.3 Architecture principles to get right

- **Persist before broadcast:** save a delivery and assign its `seq` before sending the WebSocket event.
- **Replay before live:** a reconnecting client provides its last seen sequence; return all persisted deliveries with greater sequence numbers in ascending order before streaming newer deliveries. Design the replay-to-live handoff so a ball cannot fall into a gap.
- **One sequence authority:** sequence numbers must be unique and increasing within a match. Do not generate them independently in each worker.
- **Correct cricket accounting:** overs are based on legal balls, not simply the number of deliveries. Wides and no-balls are not legal balls.
- **Do not block the feed on AI:** publish the ball and update the scoreboard immediately. Generate commentary in a background task/worker and attach it when ready.
- **Ground Q&A in database facts:** calculate top scorer, team total, wickets, and other statistics from stored records. Give the model retrieved facts, not permission to guess. If the answer is absent, return a clear “I can’t determine that from the available match data.”
- **Enforce roles and limits on the server:** hiding an admin button in the UI is not authorization.
- **Make the live link the real product:** mandatory criteria count only when they work on the deployed link.

## 7.4 Data model starting point

This is a suggested schema, not a mandated one:

- `users`: id, name, email, password_hash, role, created_at
- `matches`: id, title, status, current_innings, created_at
- `innings`: id, match_id, innings_number, batting_team, bowling_team
- `balls` / `deliveries`: id, match_id, innings_id, seq, over_number, ball_in_over, batter, bowler, batter_runs, extra_runs, extras_type, total_runs, is_wicket, wicket_type, is_legal, commentary_status, created_at
- `predictions`: id, match_id, innings_number, over_number, user_id, bucket, points_awarded, created_at
- `chat_messages`: id, match_id, user_id, text, moderation_status, created_at

Use database constraints/unique indexes for one prediction per user per match/innings/over and for unique sequence numbers per match. Adapt the model to your scoring rules and test data.

---

# 8. Creative feature ideas (optional; build only after mandatory requirements work)

The following are suggestions, not requirements from the organizer. Pick a small number that make the match centre more useful and demonstrably work.

## High-value additions

1. **Wicket alerts:** in-app toast and optional browser notification when a wicket event arrives.
2. **Offline scoreboard PWA:** cache the latest scoreboard and last received balls; clearly show “offline / last updated” rather than pretending data is live.
3. **Over momentum graph:** visualize runs per over and wickets, derived from stored deliveries.
4. **Win-probability / chase tracker:** show a clearly labelled estimate based on current score, target, overs remaining, and a transparent simple model. Label it as an estimate, not a fact.
5. **Ball detail panel:** show batter runs, extras, wicket, bowler figures, and the commentary for a selected delivery.
6. **AI innings recap:** three evidence-linked highlights when an innings ends (also aligns with G2).
7. **Fan reactions:** lightweight emoji reactions to a ball, rate-limited and persisted.
8. **Match share card:** generate a shareable score summary from actual stored match data.

## Avoid these until the core is stable

- Microservices, Kubernetes, complex event streaming, or elaborate infrastructure that does not improve the required single-live-demo experience.
- Multiple LLM agents or expensive AI calls for every UI interaction.
- Fake “100,000 users supported” claims without load-test evidence.
- AI-generated scores, player statistics, or commentary that cannot be traced to actual ball data.

## Bonus feature recommendation

A strong, feasible combination is:

- **PWA/offline scoreboard** (explicit bonus in the brief),
- **wicket notifications** (explicit bonus),
- **AI innings summary with three highlights** (G2).

Implement one completely before starting another. A working bonus on the public link is worth more than several unfinished feature buttons.

---

# 9. Testing checklist

## Required API and access

- [ ] `GET /api/health` returns exactly the expected healthy status shape.
- [ ] Signup and login return a token and user object.
- [ ] Protected routes reject missing/invalid bearer tokens.
- [ ] Fan cannot call the admin-only simulate endpoint.
- [ ] Admin can operate the simulator.

## Ball feed and scoreboard

- [ ] Demo match exists and continues producing balls at the required cadence.
- [ ] Every delivery is persisted with an increasing `seq`.
- [ ] `GET /api/matches/:id/balls?since=N` returns only balls after N.
- [ ] Runs, wickets, overs, and run rate match the delivery history.
- [ ] Wides/no-balls do not increment legal-ball count.

## Realtime and recovery

- [ ] Multiple browser clients receive each ball.
- [ ] Measure event-to-client latency; target is under 1 second.
- [ ] Disconnect a client, allow balls to arrive, reconnect with last `seq`.
- [ ] Missed balls replay in order before live events resume.
- [ ] No duplicate or missing sequence numbers during reconnect.

## Predictions and chat

- [ ] Prediction accepts only `0-5`, `6-10`, `11+`.
- [ ] One prediction per fan per over.
- [ ] Prediction locks when the over starts.
- [ ] Points are awarded correctly after the over.
- [ ] Leaderboard updates from persisted scores.
- [ ] Chat rate limit is 5 messages per 10 seconds.
- [ ] Abusive content is blocked with HTTP 422.

## AI and product quality

- [ ] Commentary is based only on the ball data.
- [ ] AI latency/failure never blocks the live feed.
- [ ] Ask Match returns correct stored facts.
- [ ] Ask Match refuses questions the stored data cannot answer.
- [ ] Loading, empty, error, and reconnect states are visible.
- [ ] Keyboard navigation and screen-reader labels work on core flows.

## Deployment and submission

- [ ] Public frontend URL works in an incognito browser.
- [ ] Backend and WebSocket URLs are publicly reachable.
- [ ] Demo simulator keeps running after deployment.
- [ ] Live link remains available; monitor free-tier sleep/expiry behavior.
- [ ] Repository contains setup instructions, environment example, tests, and useful commit history.
- [ ] Submission description contains the requested three lines.
- [ ] Repository and live link are checked before final submission.

---

# 10. Walkthrough preparation

Be ready to explain, with your own code open:

1. **Reconnect correctness:** how does a client send its last `seq`, receive every missed ball in order, and then continue live without a race condition?
2. **AI grounding:** how do you prevent “Ask the match” from inventing a top scorer or a score that is not in the database?
3. **Failure handling:** what happens if the LLM provider is down, Redis is unavailable, the database is slow, or a WebSocket client disconnects?
4. **Scaling:** what becomes the bottleneck first at 100,000 fans? Discuss connection count, fan-out, database writes, pub/sub, backpressure, and horizontal scaling.
5. **AI tool use:** which parts did AI help with, what did you verify, what did you reject, and why?
6. **Trade-offs:** why did you choose this stack and data model for the time available?

Do not memorize a scripted explanation that you cannot support by navigating to the implementation. Understand the code you submit.

---

# 11. YouTube / learning search plan

Search for these topics in this order. Learn the concept, implement a small version, then integrate it into Krikbuzz Live.

| Build task | YouTube search phrases |
|---|---|
| FastAPI fundamentals | `FastAPI complete tutorial Python REST API`, `FastAPI dependency injection authentication` |
| SQLAlchemy and migrations | `SQLAlchemy 2.0 FastAPI PostgreSQL tutorial`, `Alembic migrations FastAPI` |
| Authentication | `FastAPI JWT bearer authentication password hashing` |
| WebSockets | `FastAPI WebSocket real time chat tutorial`, `WebSocket reconnect replay sequence number system design` |
| Background jobs | `FastAPI background tasks vs Celery Redis`, `asyncio task queue Python` |
| Redis pub/sub | `Redis Pub Sub Python tutorial`, `FastAPI WebSocket Redis pubsub multiple workers` |
| Cricket scoring model | `cricket scoring rules legal delivery wide no ball over calculation` |
| React frontend | `React TypeScript Vite dashboard tutorial`, `React WebSocket reconnect hook` |
| PWA | `Vite React PWA service worker offline caching tutorial` |
| LLM grounded Q&A | `LLM structured output tool calling database grounded answers`, `RAG hallucination guardrails structured data` |
| Rate limiting | `FastAPI Redis rate limiting sliding window` |
| Testing | `pytest FastAPI async testing WebSocket`, `Locust WebSocket load testing tutorial` |
| Deployment | `deploy FastAPI PostgreSQL WebSocket production`, `deploy React Vite FastAPI full stack` |

Prefer recent tutorials that use current library versions. Do not copy a tutorial architecture blindly; keep the organizer's API contract as the source of truth.

---

## 12. Suggested project folder layout

```text
krikbuzz-live/
├── README.md
├── PROBLEM_STATEMENT.md
├── ROUND_2_RULES_AND_BUILD_GUIDE.md
├── docs/
│   ├── architecture.md
│   ├── api-contract.md
│   ├── data-model.md
│   └── walkthrough-notes.md
├── frontend/
├── backend/
├── tests/
├── .env.example
└── .gitignore
```

Keep secrets in environment variables; never commit `.env` or API keys. Add decisions to `docs/architecture.md` as you make them so you can explain the reasoning in the walkthrough.
