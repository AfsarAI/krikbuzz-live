# 14 — AI Walkthrough Preparation Guide

| Metadata | Value |
|---|---|
| **Status** | Draft |
| **Last reviewed** | 2026-12-22 |
| **Source-of-truth tier** | Tier 1 (Walkthrough Topics) + Tier 2 (50% of Final Score!) |
| **Related documents** | [02-system-architecture.md](02-system-architecture.md), [04-database-design.md](04-database-design.md), [06-websocket-and-realtime-design.md](06-websocket-and-realtime-design.md), [07-ai-system-design.md](07-ai-system-design.md), [09-deployment-and-infrastructure.md](09-deployment-and-infrastructure.md) |
| **Format** | 15–20 minutes, one attempt, camera & mic on, live code explanation |

> **Remember:** The AI walkthrough is **50% of your final Round 2 score**! Never memorize canned buzzwords — after building, open the exact files named below and practice walking through real code paths you wrote and tested.

---

## 1. The 3 Explicitly Announced Walkthrough Questions

From [PROBLEM_STATEMENT.md](../initial-doc/PROBLEM_STATEMENT.md):

### Q1: "How does a reconnecting fan get missed balls (without gaps, duplicates, or race conditions)?"
- **Core proof to walk through (`realtime/hub.py`, `matches/router.py`, `frontend/src/hooks/useMatchSocket.ts`):**
  1. Every ball is **persisted to PostgreSQL BEFORE publishing**, assigned a monotonic `seq` via `SELECT ... FROM matches WHERE id = :id FOR UPDATE`.
  2. Client tracks highest contiguous `lastSeenSeq` in memory + IndexedDB (e.g., `10`).
  3. On reconnect to `/ws?matchId=demo&since=10`:
     - Server **FIRST registers the socket in `BUFFERING` mode** (holding a per-connection buffer) **BEFORE querying PostgreSQL**.
     - Server runs `SELECT * FROM deliveries WHERE match_id='demo' AND seq > 10 ORDER BY seq ASC` (returns `11, 12, 13, 14`).
     - If ball `15` commits during that query, it is appended to the connection's buffer instead of racing ahead of `11..14`.
     - Server replays `11..14` in ascending order (`high_water_seq = 14`).
     - In a **single non-awaiting asyncio loop turn**, server drains the buffer, **dropping any event with `seq <= 14`** (handles overlap!) and forwarding `seq > 14` (`15`), then transitions to `LIVE` and emits `replay_complete`.
  4. **Defense in depth on client:** ignores `seq <= lastSeenSeq`, and if `seq > lastSeenSeq + 1` in live mode, triggers REST catch-up `GET /api/matches/demo/balls?since=<lastSeenSeq>`.
- **Follow-up to nail:** *"What changes if you have 2 backend instances?"* → Redis Pub/Sub is *at-most-once*, NOT a replay buffer; Instance B **must** await Redis `SUBSCRIBE` ACK *before* running the PostgreSQL replay `SELECT`, while PostgreSQL stays the durable source of truth!

### Q2: "How do you stop the AI from inventing stats?"
- **Core proof to walk through (`ai/ask_service.py`, `ai/commentary_worker.py`, `matches/queries.py`):**
  1. **Zero LLM math & zero LLM-generated SQL.** Deterministic parameterized SQL computes exact runs, wickets, overs (legal balls only), run rate, top batters, top bowlers, extras, and recent balls into a `MatchFacts` JSON object.
  2. **Stage 1 Scope Classifier:** Out-of-scope questions (*"2011 World Cup"*, *"pitch weather"*, *"next ball?"*) are refused deterministically before calling the LLM (`refused: true`).
  3. **Stage 3 Constrained Phrasing:** LLM receives only `MatchFacts` JSON at low temperature (`0.1`) with explicit refusal instruction.
  4. **Stage 4 Numeric Grounding Verifier:** Extracts numeric tokens from the LLM's reply via regex and checks every number against the allowlist from `MatchFacts`. If **any** number does not match (or player name isn't in `MatchFacts`), we discard the LLM text and return a deterministic template built strictly from `MatchFacts`!
  5. **Commentary (`M6(a)`):** Grounded strictly in the single ball JSON, async in `asyncio.Queue` so the live feed NEVER waits for the LLM, cached by event signature to stay inside free-tier quotas, with numeric check + template fallback!

### Q3: "What breaks first at 100,000 concurrent fans?"
Walk through the **exact ordered bottleneck chain** (no fake claims!):

| Order | Bottleneck | Why It Breaks First | How to Fix at Real Scale |
|---:|---|---|---|
| **1st** | **Single VM file descriptors, RAM & outbound bandwidth** | 100k TLS WebSockets × ~20–50 KB kernel + Python object overhead = **~2–5 GB RAM** just for sockets + `ulimit -n` cap (default 1,024–65,535). One Uvicorn event loop stalls broadcasting 100k `put_nowait` calls! | Horizontal **stateless WS Gateway fleet** (e.g., 10–20 nodes in Go/Rust/Elixir or partitioned Uvicorn pods behind L4/L7 LB), OS `sysctl` tuning (`fs.file-max`, `somaxconn`), CDN/edge WS tier (e.g., Cloudflare Durable Objects / managed pub-sub). |
| **2nd** | **Reconnect Thundering Herd on PostgreSQL** | If 100k fans drop briefly (ISP blip / pod restart) and reconnect with `?since=X` simultaneously → **100,000 SQL `SELECT` queries hit PostgreSQL at once** → connection pool & CPU collapse! | **Jittered exponential backoff**, cache hot recent window (`last 200 balls` per match) in **Redis Stream / Ring Buffer** so 99% of reconnect replays NEVER touch PostgreSQL, plus PgBouncer + read replicas! |
| **3rd** | **Single-match Fan-out / Serialization** | Even serializing JSON once per ball, pushing to 100k sockets on 1 node blocks event loop; single Redis Pub/Sub channel fan-out starts saturating single-threaded Redis network egress at large subscriber node counts. | Hierarchical / sharded Pub/Sub (Redis Cluster / NATS / Kafka → Regional WS Gateways), pre-encoded binary/bytes frames broadcast once per gateway node. |
| **4th** | **Write-path Contention & Side Effects** | Note: *cricket writes are actually tiny* (1 ball/3s per match!), **EXCEPT** chat bursts, prediction spikes right before over locks (50k fans pressing submit in the final 2 seconds!), and Ask the Match / LLM quotas! | Partition/shard **predictions & chat writes** (queue-based ingestion / Redis rate limiting / read-replica leaderboard via Redis `ZSET`), cache popular Ask-the-Match intents (e.g., *"current score"*, *"top scorer"*) for 3 seconds instead of calling LLM per fan! |
| **5th** | **Free-Tier LLM & Push Limits** | 100k Web Push HTTP calls per wicket sequentially takes minutes; free LLM quotas die in seconds. | Async batched push worker fleet (parallel HTTP/2, priority queue); cache commentary & Ask answers globally per ball `seq`! |

---

## 2. Additional High-Probability Questions

| Question | Key Talking Point |
|---|---|
| **Why not just compute overs as `total_deliveries / 6`?** | Wides and no-balls are illegal deliveries and do NOT increment the legal-ball count; only `is_legal=true` deliveries advance `legal_balls`, and display uses integer math `legal_balls // 6` and `legal_balls % 6` (never float `.6`!). |
| **How do you prevent double predictions under race conditions?** | Not just an `if exists` check (TOCTOU race!). We enforce a DB `UNIQUE(match_id, cycle_number, innings_number, over_number, user_id)` constraint AND take a match row lock before checking whether the first delivery of that over exists — mapping `UniqueViolationError` cleanly to `409 Conflict`. |
| **Why did you choose `cycle_number`?** | Because the `demo` match loops forever while `seq` MUST stay monotonically increasing! Scoping `innings` and `predictions` to `cycle_number` resets the scoreboard cleanly and unlocks new predictions each loop without ever resetting `seq` or colliding with Loop 1 predictions. |
| **What happens when Groq returns 429 or goes down?** | Circuit breaker trips open (respecting `retry-after`), cascades to Gemini Flash-Lite → CF AI/OpenRouter → deterministic grounded template fallback. Live WS ball feed never slows down; Ask the Match still answers exact SQL stats; Layer 1 moderation stays active. |
| **Why did you NOT call the LLM for every ball of the 24/7 demo?** | Show the math! `1 ball/3s = 28,800 balls/day`, while Groq free tier allows `100 RPD` (live Dec 22 check). Calling uncached 24/7 guarantees failure. Slot-keyed caching + active-viewer gating + priority reserve keeps real AI working when humans/evaluators watch! |
| **Why native WebSockets instead of Socket.IO?** | The grading contract requires raw WebSocket `/ws?matchId=<id>&since=<seq>` emitting raw JSON `{ "type": "ball", "seq": ... }`; Socket.IO wraps frames in Engine.IO protocol and breaks standard WS test clients. |
| **Why `pwdlib[argon2]` + `PyJWT` instead of `passlib` + `python-jose`?** | Both are current FastAPI official recommendations; `python-jose` is unmaintained with unresolved `CVE-2026-85394`, and `passlib` breaks with recent `bcrypt` releases. |
| **What broke during development & how did you fix it?** | *(Keep a genuine bug log during Phases 1–11! Do NOT invent fake bugs — note real issues you hit and fixed, e.g. OCI iptables, race conditions found by tests, or LLM prompt false positives!)* |
| **Where did you use AI tools vs where did you deliberately NOT use them?** | Used AI for architecture research, boilerplate scaffolding, test drafts, UI refinement; **verified** free-tier quotas/CVEs manually against primary docs; deliberately **excluded** AI from score calculation, sequence generation, prediction settlement, authorization, rate limiting, and SQL execution! |

---

## 3. Pre-Walkthrough Checklist (Night Before / Day Of)

- [ ] Open repo cleanly in IDE with `hub.py`, `service.py`, `ask_service.py`, `commentary_worker.py`, `moderation.py`, `useMatchSocket.ts` ready in tabs.
- [ ] Review your real commit history (`git log --oneline`) so you recall exact decisions and bug fixes.
- [ ] Keep live URL open in browser tab and verify `demo` is actively ticking.
- [ ] Test camera, microphone, quiet environment, and stable internet (one attempt only!).
- [ ] Review the raw numbers from your actual `scripts/load_test_ws.py` run so every metric you quote is real and verified.
