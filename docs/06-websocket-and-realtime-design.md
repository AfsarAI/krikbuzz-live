# 06 — WebSocket & Realtime System Design

| Metadata | Value |
|---|---|
| **Status** | Implemented — Single-Instance (`InMemoryBroker` + `WebSocketHub`, PR #4 merged `c191216`; M4 `prediction_scored` on `feat/predictions-leaderboard`); Redis G1 Planned |
| **Last reviewed** | 2026-12-25 |
| **Source-of-truth tier** | Tier 1 (M3 Realtime — 20 Evaluation Points!) + Tier 4 (G1 Scaling Architecture) |
| **Related documents** | [02-system-architecture.md](02-system-architecture.md), [04-database-design.md](04-database-design.md), [05-api-specification.md](05-api-specification.md), [09-deployment-and-infrastructure.md](09-deployment-and-infrastructure.md) |
| **Implemented defaults** | `ws_replay_chunk_size=200`, `ws_send_queue_size=128`, `ws_replay_buffer_size=512`, `ws_heartbeat_interval_seconds=25`, `ws_max_connections_per_ip=100` |

---

## 1. Why This Component Matters Most

Realtime carries **20 points** — the single largest category in the Round 2 evaluation:
> *"Our test: 50 clients on your live link, every ball to every client within 1 s; reconnect replay."*

Additionally, the AI walkthrough specifically asks:
> *"How a reconnecting fan gets missed balls ... and what breaks first at 100,000 fans."*

---

## 2. Endpoint, Query Parameters & Authentication

**Endpoint:** `WS /ws?matchId=<id>&since=<seq>` (optionally `&token=<jwt>`)

| Param | Required | Default | Semantics |
|---|---|---|---|
| `matchId` | Yes | — | Must match an existing match (`"demo"`). Unknown → close with code `4004`. |
| `since` | No | `0` | Last integer `seq` successfully processed by client. Server replays all deliveries with `seq > since` in ascending order. Negative or non-integer → close with code `4000`. |
| `token` | No | `None` | **Anonymous read-only connections MUST be allowed** so automated 50-client grading tests connect cleanly without credentials! If `token` is supplied and valid, server attaches `user_id` for optional personal notifications (e.g., own prediction receipts); invalid token does **not** expose private data (close `4001` only if explicitly invalid token sent). |

> **Security Note:** `WS /ws` is **anonymous by default** — the frontend connects with no `token` query parameter, and anonymous read-only connections are required for automated evaluators and public fans. Because the browser `WebSocket` API cannot set custom `Authorization` headers, any future authenticated WebSocket usage (e.g., private per-user notifications) should **prefer a post-connect `{ "type": "auth", "token": "..." }` frame** over `?token=` query parameters to avoid exposing JWTs in URLs, browser history, referrer headers, or proxy logs. Where `?token=` is accepted, reverse-proxy access logs **must** redact query strings (`token=`), matching the backend's structured log redaction (`backend/app/core/logging.py`), and token values are never echoed in error frames. See [10-security-design.md](10-security-design.md).

---

## 3. Event Message Contracts

All server → client frames are UTF-8 JSON with a mandatory `"type"` field.

### 3.1 Ball Event (Required Official Contract)
```json
{
  "type": "ball",
  "match_id": "demo",
  "cycle": 1,
  "innings": 1,
  "seq": 11,
  "over": 2,
  "delivery_in_over": 5,
  "legal_ball_number": 5,
  "overs_display": "1.5",
  "batter": "V. Kohli",
  "non_striker": "R. Sharma",
  "bowler": "M. Starc",
  "batter_runs": 4,
  "extra_runs": 0,
  "extras_type": "none",
  "total_runs": 4,
  "is_legal": true,
  "is_wicket": false,
  "wicket_type": null,
  "dismissed_batter": null,
  "fielder": null,
  "score": {
    "runs": 18,
    "wickets": 0,
    "legal_balls": 11,
    "overs": "1.5",
    "run_rate": 9.82,
    "target_runs": null,
    "required_run_rate": null
  },
  "commentary": null,
  "commentary_status": "pending",
  "replayed": false,
  "bowled_at": "2026-12-22T14:31:00.120Z"
}
```
> Every replayed ball carries `"type": "ball"` and integer `"seq"` (identical schema, optional `"replayed": true`).

### 3.2 Additional Event Types
| `type` | Payload Summary | Notes |
|---|---|---|
| `replay_complete` | `{ "type": "replay_complete", "replayed_through_seq": 14, "history_truncated": false }` | Signals client switched from replay → live |
| `commentary` | `{ "type": "commentary", "match_id": "...", "cycle": 1, "innings": 1, "seq": 11, "commentary": "...", "commentary_status": "ready\|fallback", "commentary_source": "llm\|cached_llm\|template_fallback" }` | *(Implemented — M6)* Non-blocking patch after LLM/cache/fallback completes; `event_seq = None` in broker so it never collides with ball replay dedupe |
| `chat` | `{ "type": "chat", "match_id": "...", "message": { "id", "match_id", "user_id", "name", "text", "moderation_status", "created_at" } }` | *(Implemented — M5)* Approved/`rule_passed` messages only; published post-commit, zero email PII |
| `prediction_scored` | 11-field cache-invalidation envelope (see §3.3 below; zero PII / no `user_id`) | Published post-commit after `ball` when an over settles |
| `innings_summary` | `{ "type": "innings_summary", "id": "...", "innings_id": "...", "match_id": "...", "cycle": 1, "innings": 1, "highlights": [...], "source": "llm\|template_fallback", "model_used": "..." }` | *(Implemented — M6 / G2)* 3-highlight grounded recap emitted once per completed innings |
| `cycle_started` | `{ "type": "cycle_started", "cycle": 2, "innings": 1, "seq": 125 }` | Signals `demo` looped cleanly while `seq` keeps rising |
| `ping` / `pong` | `{ "type": "ping", "ts": ... }` | Application heartbeat (supplements RFC 6455 control frames) |
| `error` | `{ "type": "error", "code": "...", "message": "..." }` | Fatal or notice message |

### 3.3 `prediction_scored` Contract, Post-Commit Order & Reconnect Safety *(Implemented — M4)*
Exact 11-field payload produced by `build_prediction_scored_event()` (`backend/app/realtime/events.py`) — constant frame size, zero `user_id` or `email` PII, and no per-user prediction lists:
```json
{
  "type": "prediction_scored",
  "match_id": "demo",
  "cycle": 1,
  "innings": 1,
  "over": 2,
  "actual_runs": 8,
  "winning_bucket": "6-10",
  "settlement_reason": "over_completed",
  "predictions_scored": 4,
  "settled_at_seq": 12,
  "settled_at": "2026-12-25T13:15:00Z"
}
```
- **Post-commit publish order (`SimulatorManager.step_once()`):** strictly after PostgreSQL commits the delivery + `over_settlements` + `predictions` updates:
  1. `cycle_started` (if a demo loop rolled over — published immediately after the reset transaction commits so a follow-up delivery failure cannot drop it)
  2. `ball`
  3. `prediction_scored` (only when `recorded.prediction_settlement is not None`, i.e., `over_completed` or `innings_completed` settled the over for the first time)
  - Any `STALE_MATCH_CONTEXT` retry or settlement failure rolls back the transaction and publishes zero events.
  - Any future caller invoking `record_delivery()` directly outside `SimulatorManager.step_once()` must publish `build_prediction_scored_event()` after commit.
- **Broker & FIFO drain behavior:** `InMemoryBroker.publish()` reads `payload.get("seq")`, so non-`ball` frames (`cycle_started`, `prediction_scored`) receive `event_seq = None`. During `BUFFERING`, `WebSocketHub` appends all incoming events into one FIFO `conn.buffer` (`(event_seq, raw_json)`), emits `replay_complete` once before chunk-draining, and then flushes buffered events in exact FIFO order (deduplicating only `ball` frames where `event_seq <= last_sent_seq` or `<= high_water_seq`), preserving interleaved `prediction_scored` frames strictly after `replay_complete`.
- **Client cache-invalidation reconnect pattern (zero duplicate points):** `prediction_scored` is strictly a cache-invalidation signal — the frontend **never** performs `points += 10` client-side. On `prediction_scored`, `useMatchStream` increments `predictionVersion`; on `replay_complete` after reconnect, it increments `syncVersion`. `MatchCentrePage.tsx` (gated to live state, not per-ball) invalidates `['leaderboard', id]` and (when authenticated) `['predictions', 'me', id]` on `predictionVersion`, `cycleVersion`, or `syncVersion > 1`. Reconnecting replays only persisted `ball` rows and refetches authoritative leaderboard/history totals from PostgreSQL, making duplicate points impossible on reconnect or duplicate event delivery.

---

## 4. The Race-Free Subscribe-Buffer-Replay-Drain Protocol

### 4.1 The Classic Bug (What Happens If Done Naively)
If a server does:
1. `SELECT * FROM deliveries WHERE seq > 10` → gets `11, 12, 13, 14`
2. *<--- Ball `15` commits and broadcasts RIGHT HERE while client is not subscribed yet! --->*
3. Subscribe client to live room → **Ball `15` is LOST forever!**

Conversely, if you subscribe *first* and forward immediately while also querying DB, **Ball `14` arrives *before* `11, 12, 13` (out of order!) or arrives twice!**

### 4.2 Our Solution: Concrete Walkthrough (`since=10`, balls `11..14`, live `15` mid-replay)

Each connection holds a state machine: `BUFFERING` → `DRAINING` → `LIVE`.

```mermaid
sequenceDiagram
    participant C as Client (lastSeenSeq=10)
    participant H as WS Hub (per-match room)
    participant Q as Conn Buffer & Send Queue
    participant DB as PostgreSQL
    participant S as Simulator

    C->>H: Connect /ws?matchId=demo&since=10
    Note over H,Q: Step 1: Register in BUFFERING mode BEFORE DB query
    H->>Q: state = BUFFERING, buffer = []
    H->>DB: Step 2: SELECT deliveries WHERE match_id='demo' AND seq > 10 ORDER BY seq ASC
    Note over S,DB: Concurrent write! Ball 15 commits during SELECT
    S->>DB: COMMIT seq=15
    S->>H: publish(ball seq=15)
    H->>Q: Client is BUFFERING → append seq=15 to buffer (NOT sent yet!)
    DB-->>H: Returns rows [11, 12, 13, 14]
    Note over H,C: Step 3: Stream DB replay strictly in order
    H-->>C: send ball seq=11, 12, 13, 14 (high_water_seq = 14)
    Note over H,Q: Step 4: Single event-loop turn — DRAIN & switch to LIVE
    H->>Q: Drain buffer: drop any seq <= 14 (dedup!), enqueue seq=15
    H->>Q: state = LIVE
    H-->>C: send replay_complete (replayed_through_seq=14)
    H-->>C: send ball seq=15 (replayed=false)
    Note over C: Client sees 11, 12, 13, 14, 15 — ZERO gap, ZERO dup, IN ORDER!
```

### 4.3 Why This Works Even If Ball `14` Was in BOTH DB and Buffer
Suppose the DB `SELECT` snapshot *included* `14` AND the broadcast for `14` arrived right after `BUFFERING` registration:
- Step 3 sends `11, 12, 13, 14` and sets `high_water_seq = 14`.
- Step 4 inspects buffered `[14, 15]`. Because `14 <= high_water_seq (14)`, **`14` is dropped**! Only `15` is sent!
- **Edge Case — Non-ball events during buffering** (e.g., `commentary` for `seq=11` or `chat`): non-ball events are placed in the buffer and drained *after* `replay_complete` so the client already holds ball `11` before receiving commentary patch for `11`!

### 4.4 Subtle Edge Case: Single-Loop Atomicity & Multi-Worker Ordering
- Within one Python `asyncio` event loop, switching `state = LIVE` after draining `buffer` contains **no `await`**, so it executes atomically with respect to every `publish()` call!
- What if a *second* DB write committed `16` before `15` finished broadcasting? (`EventBroker` ordering hazard when two concurrent writers commit out of order across workers.) Because `matches` row lock serializes writers and `publish()` happens right after `COMMIT` — rare out-of-order publishes are caught on the client via sequence-gap detection (if client receives `seq=16` when expecting `15`, client triggers a quick REST catch-up `GET /api/matches/demo/balls?since=14` and reconciles!). **Defense in depth on both server and client.**

### 4.5 Large Replay Cap & Bounded `BUFFERING` Chunk-Drain
- If `latest_seq - since > 500`, WS replay streams in **paginated chunks of `ws_replay_chunk_size` (`200`) rows** directly from DB until caught up (`high_water_seq` advances per chunk) while checking buffer size, so memory stays bounded. If live events exceed `ws_replay_buffer_size` (`512`) during replay (impossible at 1 ball/3s unless stalled > 25 min mid-replay), close with `4008` (`replay_buffer_overflow`) so the client uses REST pagination and reconnects with updated `since`.
- **Bounded `BUFFERING` chunk-drain (when `send_queue_size < len(buffer) <= max_buffer_size`):** Default `ws_replay_buffer_size` (`512`) is intentionally larger than `ws_send_queue_size` (`128`). If more than `send_queue_size` events arrive while `BUFFERING`, the hub does **not** falsely evict the client with `4008 slow_consumer`; instead it drains excess buffered items in bounded chunks **while remaining in `BUFFERING`**, yielding between chunks so the per-connection writer flushes `send_queue` (deduplicating `event_seq <= high_water_seq`, advancing `high_water_seq`, and respecting `evicted` / `send_timeout_seconds`). Once `1 + len(buffer) <= free`, the hub executes the zero-`await` `DRAINING -> LIVE` flip, emitting `replay_complete` first followed by remaining buffered events in **FIFO order** (preserving interleaved non-ball events such as `cycle_started` between balls).

---

## 5. Connection Lifecycle, Heartbeats & Slow-Client Isolation

1. **Per-Connection Writer Task:** `publish()` NEVER calls `await websocket.send_text(...)` inline in a loop over 50 clients! If Client #3 has 3G packet loss taking 5 seconds to flush TCP buffers, inline `await` would stall Clients #4–#50 past the 1-second SLA!
   - Instead, each client has a dedicated bounded `asyncio.Queue(maxsize=128)` + dedicated writer coroutine.
   - Broadcast simply iterates over clients calling `queue.put_nowait(json_str)` (pre-serialized **once** per event for all 50 clients — saves 50× CPU serialization!).
   - If `asyncio.QueueFull` → **evict slow client** (`close(code=4008, reason="slow_consumer")`). Client reconnects with its `lastSeenSeq` and replays missed balls cleanly!
2. **Heartbeats:** Server sends RFC 6455 ping (via Uvicorn `--ws-ping-interval 20 --ws-ping-timeout 20`) plus optional JSON heartbeat every 25s when idle, ensuring Caddy/NAT proxies never silently drop idle connections.
3. **Cleanup:** `try / finally` always unregisters the connection from the match room, cancels the writer task, and releases references (zero memory leak across thousands of reconnects).
4. **Client-Side Reconnect Strategy:**
   - Exponential backoff with full jitter: `min(30s, 0.5s * 2^attempt) + random(0, 0.5s)`.
   - Immediate reconnect attempt on browser `online` event or `visibilitychange` (tab wake).
   - Always pass the highest **contiguous** `lastSeenSeq` stored in memory + `localStorage`/IndexedDB (persisting `lastSeenSeq` gives catch-up even after a full browser refresh!).
   - Client deduplicates any incoming ball where `event.seq <= lastSeenSeq`.

---

## 6. Horizontal Scaling Across 2+ Instances (G1 — Redis Pub/Sub)

> **Round 2 Single-Instance Constraint (`--workers 1`):** For Round 2 launch, the backend **deliberately runs single-instance with `--workers 1` and `InMemoryBroker`** (`backend/scripts/entrypoint.sh`). Do **not** run `--workers > 1` or multiple API replicas while `InMemoryBroker` is active — isolated worker processes do not share in-memory WebSocket subscriber sets or in-process sliding-window rate limits, which would break event fan-out and rate limiting. Setting `REDIS_URL` before G1 is implemented does **not** activate Redis Pub/Sub (the backend logs a startup `WARNING` and remains on `InMemoryBroker`). Horizontal scaling follows the G1 migration path below.

### 6.1 Single-Instance vs Multi-Instance Topology

```mermaid
flowchart TB
    LB["Caddy / Load Balancer"]
    LB --> I1["Backend Instance 1<br/>(WS Hub A + API)"]
    LB --> I2["Backend Instance 2<br/>(WS Hub B + API)"]
    I1 <-->|"PUBLISH / SUBSCRIBE<br/>match:demo:events"| R[("Redis 7 Pub/Sub")]
    I2 <-->|"PUBLISH / SUBSCRIBE<br/>match:demo:events"| R
    I1 --> PG[("PostgreSQL<br/>(Single Source of Truth)")]
    I2 --> PG
    SIM["Simulator Leader<br/>(pg_try_advisory_lock)"] -.->|"Runs on 1 instance only"| I1
```

### 6.2 Exact Changes When Moving from 1 Instance → 2 Instances

| Concern | Single Instance (`InMemoryBroker`) | Two+ Instances (`RedisPubSubBroker`) |
|---|---|---|
| **Event fan-out** | Direct Python call into local match room | Writer instance calls `PUBLISH match:{id}:events <json>`; every instance subscribes once per active match (multiplexed!) and fans out to local clients |
| **Replay durability** | PostgreSQL `SELECT seq > since` | **Unchanged!** Redis Pub/Sub is *at-most-once*; PostgreSQL remains the durable replay store |
| **Replay-to-live handoff** | Register `BUFFERING` → DB `SELECT` → drain | **Ensure Redis `SUBSCRIBE` is already active** *before* DB `SELECT` (if first client for that match on Instance B, await Redis `SUBSCRIBE` ACK before querying DB!) |
| **Demo simulator** | Starts on app lifespan | Guarded by **PostgreSQL session advisory lock** (`pg_try_advisory_lock(hashtext('sim:' || match_id))`) so only **1 leader** bowls balls; standby retries periodically for automatic failover! |
| **Chat rate limit (5 / 10s)** | In-process per-user `deque` | Move to **Redis sorted-set Lua script** (`ZREMRANGEBYSCORE` + `ZCARD` + `ZADD` + `EXPIRE`) so a user cannot send 5 msgs to Instance 1 + 5 msgs to Instance 2! |
| **Failure mode if Redis drops** | N/A | Degrade cleanly: log alert, continue local broadcast + REST polling fallback; auto-reconnect Redis subscriber with backoff |

> **Honest Capacity Note:** We do **not** claim 100,000 concurrent WebSocket users on a single free VM. On an OCI Always Free A1 VM (2 OCPU / 12 GB RAM) or 1 GB Micro VM, a single FastAPI/Uvicorn worker realistically targets **50–500+ concurrent WS clients**. Scaling to 100,000 fans is analyzed honestly in [14-ai-walkthrough-preparation.md](14-ai-walkthrough-preparation.md).
>
> **Local Verified Benchmark (2026-12-25 — Loopback Docker Compose, `backend/scripts/ws_load_test.py`):**
> - **50 / 50 clients connected** anonymously against `ws://127.0.0.1:8000/ws?matchId=demo&since=<start_seq>`.
> - **12 deliveries stepped** (10 clients intentionally dropped mid-run and reconnected with `lastSeenSeq`).
> - **50 / 50 exact match**, **0 duplicates**, **0 gaps / ordering issues**, **0 errors** (`560` live latency samples).
> - **End-to-end DB `bowled_at` → client `recv()` latency:** `p50 = 21.62 ms`, `p95 = 27.69 ms`, `p99 = 29.14 ms`, `max = 29.71 ms`.
> - **Container RSS memory:** `krikbuzz-api` `64.53 MiB → 71.14 MiB`; `krikbuzz-db` `32.91 MiB → 54.93 MiB`.
> - *Caveat:* Measured on loopback without public internet WAN/TLS RTT or reverse proxy overhead; must be re-run against the deployed `wss://` URL once hosted.
