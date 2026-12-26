# 05 — API Specification

| Metadata | Value |
|---|---|
| **Status** | Draft |
| **Last reviewed** | 2026-12-25 |
| **Source-of-truth tier** | Tier 1 (Required Compatibility Contract) + Tier 4 (Extensions) |
| **Related documents** | [01-requirements-analysis.md](01-requirements-analysis.md), [04-database-design.md](04-database-design.md), [06-websocket-and-realtime-design.md](06-websocket-and-realtime-design.md), [10-security-design.md](10-security-design.md) |
| **Open decisions** | Confirm `GET /api/matches` wrapper (`{ "matches": [...] }`) vs bare array; M4 implemented defaults: 1-indexed `over`, optional `cycle` guard, cumulative leaderboard (`?cycle=` opt-in) |

---

## 1. Compatibility Contract Guarantee

Every path, HTTP method, query parameter, request field, and response field mandated in [PROBLEM_STATEMENT.md](../initial-doc/PROBLEM_STATEMENT.md) is preserved **verbatim**. Additional fields/endpoints are purely additive.

### Base Conventions
- **Content-Type:** `application/json; charset=utf-8`
- **Auth header:** `Authorization: Bearer <jwt_token>`
- **Timestamps:** ISO-8601 UTC (`2026-12-22T14:30:05.123Z`)
- **IDs:** Match IDs are strings (`"demo"`); User/Innings/Prediction/Chat IDs are UUID v4 strings; `seq` is a positive integer (`BIGINT`).
- **Standard Error Envelope** (for all non-2xx responses):
```json
{
  "error": {
    "code": "PREDICTION_LOCKED",
    "message": "Over 3 has already started; predictions are locked.",
    "details": { "innings": 1, "over": 3 }
  }
}
```
*(FastAPI's standard validation errors are normalized into this shape or retain `detail` alongside `error` — verify whether tests inspect `detail`; keeping `"detail": "<human message>"` top-level alongside `"error"` provides maximum client clarity!)*

---

## 2. Official Required Endpoints Summary

| Method | Path | Auth | Success | Official Contract Requirement |
|---|---|---|---|---|
| `GET` | `/api/health` | Public | `200` | Returns `{ "status": "ok" }` *(Implemented)* |
| `POST` | `/api/auth/signup` | Public | `201` | `{ email, password, name }` → `{ token, user }` *(Implemented — M1)* |
| `POST` | `/api/auth/login` | Public | `200` | `{ email, password }` → `{ token, user }` *(Implemented — M1)* |
| `GET` | `/api/matches` | Public | `200` | Lists matches incl. always-live `demo` *(Implemented — M2/M3)* |
| `GET` | `/api/matches/:id/balls?since=<seq>` | Public | `200` | `{ "balls": [...] }` every ball with `seq > since` *(Implemented — M2)* |
| `POST` | `/api/matches/:id/predictions` | Bearer (`fan`/`admin`) | `201` | `{ innings, over, bucket }` (+ optional `cycle`); `20/60s` per-`user_id` limit *(Implemented — M4)* |
| `GET` | `/api/matches/:id/leaderboard` | Public | `200` | Live ranked fan leaderboard (`?cycle=&limit=&offset=`, zero PII) *(Implemented — M4)* |
| `POST` | `/api/matches/:id/chat` | Bearer (`fan`/`admin`) | `201` | `{ text }`; 5 msgs/10s (`429`); abuse blocked (`422`) *(Planned — M5)* |
| `POST` | `/api/matches/:id/ask` | Public or Bearer *(see note)* | `200` | `{ question }` → `{ "answer": "..." }` *(Planned — M6)* |
| `POST` | `/api/matches/:id/simulate` | Bearer (**`admin` only**) | `200` | Non-admin `403`, unauth `401` *(Implemented — M3)* |
| `WS` | `/ws?matchId=<id>&since=<seq>` | Optional (anonymous read allowed) | `101` | Raw JSON `{ "type": "ball", "seq": <int>, ... }` *(Implemented — M3; `prediction_scored` M4)* |

> **Important Note on `POST /api/matches/:id/ask` Auth:** Keeping `ask` accessible to anonymous **and** authenticated users (with stricter per-IP rate limiting for anonymous callers, e.g., 10 req/min/IP) ensures automated tests work whether or not they send a Bearer token, while protecting LLM quotas! Flagged for owner confirmation in Doc `15`.

---

## 3. Detailed Required Endpoint Specifications

### 3.1 `GET /api/health`
- **Auth:** None
- **Purpose:** Liveness probe strictly matching required contract.
- **Response `200 OK`:**
```json
{ "status": "ok" }
```
*(No extra heavy DB pings or changed keys on `/api/health`; rich readiness checks live on `GET /api/health/ready`.)*

---

### 3.2 `POST /api/auth/signup` *(Implemented — M1)*
- **Auth:** None (in-process sliding-window rate limit: default `10 / 60s / IP`, configurable via `AUTH_SIGNUP_RATE_LIMIT`)
- **Request Body:**
```json
{
  "email": "rohit@example.com",
  "password": "StrongPassword!123",
  "name": "Rohit Sharma"
}
```
- **Validation:** `email` syntax-validated (`email-validator`, DNS check disabled) & normalized lowercase/trimmed; `password` 8–128 non-blank chars, must not match email (NIST SP 800-63B guidance); `name` 1–100 chars trimmed, no ASCII control chars. **Server ignores extra fields (`extra="ignore"`) and unconditionally hardcodes `role="fan"`.**
- **Response `201 Created`:**
```json
{
  "token": "eyJhbGciOiJIUzI1NiIs...",
  "user": {
    "id": "b6c0e4f2-6d33-4a9a-9e08-19f8488c1a72",
    "email": "rohit@example.com",
    "name": "Rohit Sharma",
    "role": "fan",
    "is_active": true,
    "created_at": "2026-12-23T16:30:00Z",
    "updated_at": "2026-12-23T16:30:00Z"
  }
}
```
*(Additive fields `is_active` and `updated_at` included on `UserPublic`; `password_hash` is never serialized.)*
- **Errors:** `409 Conflict` (`EMAIL_ALREADY_EXISTS`, race-safe via PG `IntegrityError`), `422 Unprocessable Content` (`VALIDATION_ERROR`), `429 Too Many Requests` (`RATE_LIMITED` + `Retry-After`).

---

### 3.3 `POST /api/auth/login` *(Implemented — M1)*
- **Auth:** None (in-process sliding-window rate limit: default `15 / 60s / IP`, configurable via `AUTH_LOGIN_RATE_LIMIT`)
- **Request Body:**
```json
{
  "email": "rohit@example.com",
  "password": "StrongPassword!123"
}
```
- **Response `200 OK`:** Same `{ "token": "...", "user": { ... } }` envelope as signup.
- **Errors:** `401 Unauthorized` (generic `"Invalid email or password"` with `WWW-Authenticate: Bearer`; executes dummy Argon2id verify on unknown email), `403 Forbidden` (`ACCOUNT_DISABLED` if credentials match a disabled account), `422`, `429`.

---

### 3.4 `GET /api/matches` *(Implemented — M2)*
- **Auth:** None
- **Response `200 OK`:**
```json
{
  "matches": [
    {
      "id": "demo",
      "title": "IND XI vs AUS XI — Demo T10",
      "team_a": "IND XI",
      "team_b": "AUS XI",
      "status": "live",
      "is_demo": true,
      "overs_per_innings": 10,
      "current_cycle": 1,
      "current_innings": 1,
      "current_seq": 42,
      "open_prediction_over": 8,
      "scoreboard": {
        "batting_team": "IND XI",
        "bowling_team": "AUS XI",
        "runs": 64,
        "wickets": 2,
        "legal_balls": 39,
        "overs": "6.3",
        "run_rate": 9.85,
        "target_runs": null,
        "required_run_rate": null
      },
      "last_ball_at": "2026-12-22T14:32:06Z"
    }
  ]
}
```
> *Open Decision A7:* Wrapper `{ "matches": [...] }` matches `{ "balls": [...] }`. Returns `{"matches": []}` honestly when no matches are seeded (demo simulator seeding belongs to M3).

---

### 3.5 `GET /api/matches/:id/balls?since=<seq>&limit=<n>` *(Implemented — M2)*
- **Auth:** None
- **Query Params:**
  - `since` (integer ≥ 0, default `0`): return deliveries with `seq > since`.
  - `limit` (integer 1–500, default `200`): page size cap to prevent unbounded responses.
- **Response `200 OK`:**
```json
{
  "balls": [
    {
      "id": "2c5f9e0a-...",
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
        "run_rate": 9.82
      },
      "commentary": "Crisp cover drive through the gap for four!",
      "commentary_status": "ready",
      "commentary_source": "llm",
      "bowled_at": "2026-12-22T14:31:00Z"
    }
  ],
  "has_more": false,
  "latest_seq": 42,
  "earliest_available_seq": 1,
  "history_truncated": false
}
```
- **Errors:** `404 Not Found` (unknown match ID), `422` (negative/non-integer `since`).

---

### 3.6 `POST /api/matches/:id/predictions` *(Implemented — M4, `feat/predictions-leaderboard`)*
- **Auth:** Bearer required (`fan` or `admin`). Missing/invalid/expired/disabled token → `401`. (`user_id` is derived strictly from the authenticated token — never from request body.)
- **Rate Limit:** Sliding-window `20 / 60s` per `user_id` (`pred:create:{user_id}`; configurable via `predictions_rate_limit`, `predictions_rate_window_seconds`). Exceeded → `429 RATE_LIMITED` + `Retry-After`.
- **Path Param:** `match_id` (`min_length=1`, `max_length=64`).
- **Request Body (`PredictionCreateRequest`, `extra="ignore"`):**
```json
{
  "innings": 1,
  "over": 8,
  "bucket": "6-10",
  "cycle": 1
}
```
  *(The `cycle` field is **optional** — `{ "innings", "over", "bucket" }` remains fully valid per the official contract. The frontend passes displayed `current_cycle` so a demo-loop rollover returns `409 CYCLE_CHANGED` instead of silently betting on a new loop.)*
- **Validation & Server Rules:**
  - `innings`: `StrictInt`, `1` or `2` (rejects `bool`, `float`, `0`, `3` → `422`).
  - `over`: `StrictInt`, `1..50`, further validated against `match.overs_per_innings` (`422 INVALID_OVER`). **1-indexed**, matching `deliveries.over_number` and `open_prediction_over`.
  - `bucket`: `Literal["0-5", "6-10", "11+"]` (anything else → `422`).
  - `cycle`: optional `StrictInt >= 1`; if provided and `cycle != match.current_cycle` → `409 CYCLE_CHANGED`.
  - Match must be `live` (`409 MATCH_NOT_LIVE`); `innings < current_innings_number` → `409 INNINGS_CLOSED`; `innings > current_innings_number` → `409 INNINGS_NOT_STARTED`; `innings.status != "live"` → `409 INNINGS_CLOSED`.
  - Reject if **any** delivery (legal **or** illegal `wide`/`no_ball`) exists for `(innings_id, over)` → `409 PREDICTION_LOCKED`. Defense-in-depth check on `over_settlements` also returns `409 PREDICTION_LOCKED`.
  - Reject duplicate `(match_id, cycle_number, innings_number, over_number, user_id)` via SQLSTATE `23505` → `409 DUPLICATE_PREDICTION`.
  - **API vs UI note:** The API intentionally accepts **any unstarted future over** in the current live innings (`1..overs_per_innings`, and early innings completion voids unstarted future overs); the Match Centre UI presents only `open_prediction_over` (the next unstarted over).
- **Response `201 Created` (`PredictionCreateResponse`):**
```json
{
  "prediction": {
    "id": "e48c7a91-...",
    "match_id": "demo",
    "cycle": 1,
    "innings": 1,
    "over": 8,
    "bucket": "6-10",
    "status": "pending",
    "actual_runs": null,
    "points_awarded": null,
    "created_at": "2026-12-25T13:15:00Z",
    "scored_at": null
  }
}
```
- **Errors:** `401` (`AUTHENTICATION_REQUIRED` / `INVALID_TOKEN`), `404` (`MATCH_NOT_FOUND`), `409` (`PREDICTION_LOCKED`, `DUPLICATE_PREDICTION`, `CYCLE_CHANGED`, `MATCH_NOT_LIVE`, `INNINGS_CLOSED`, `INNINGS_NOT_STARTED`), `422` (`VALIDATION_ERROR`, `INVALID_OVER`), `429` (`RATE_LIMITED`).

---

### 3.7 `GET /api/matches/:id/leaderboard?cycle=<n>&limit=<n>&offset=<n>` *(Implemented — M4, `feat/predictions-leaderboard`)*
- **Auth:** None (public read — anonymous allowed).
- **Path Param:** `match_id` (`min_length=1`, `max_length=64`).
- **Query Params:**
  - `cycle` (optional `int >= 1`): defaults to cumulative across all cycles (`scope: "cumulative"`, `cycle: null`). When provided, filters to that cycle (`scope: "cycle"`, `cycle: <n>`).
  - `limit` (`int`, default `50`, `1 <= limit <= 100`).
  - `offset` (`int`, default `0`, `0 <= offset <= 1000`).
- **Ranking & Exclusions:** Only rows with `status = 'scored'` appear. Deterministic order: `points DESC, exact_hits DESC, adjacent_hits DESC, earliest_exact_at ASC NULLS LAST, user_id ASC`. 1-based positional `rank = offset + idx + 1`.
- **Privacy Guarantee (Zero PII):** `LeaderboardEntryResponse` returns **only** `rank`, `user_id`, `name`, `points`, `exact_hits`, `adjacent_hits`, and `predictions_scored` — never `email`, `password_hash`, `role`, `is_active`, `created_at`, or individual pending/unscored bets.
- **Response `200 OK` (`LeaderboardResponse`):**
```json
{
  "match_id": "demo",
  "scope": "cumulative",
  "cycle": null,
  "total_ranked": 12,
  "limit": 50,
  "offset": 0,
  "leaderboard": [
    {
      "rank": 1,
      "user_id": "b6c0e4f2-...",
      "name": "Rohit Sharma",
      "points": 23,
      "exact_hits": 2,
      "adjacent_hits": 1,
      "predictions_scored": 4
    }
  ]
}
```
- **Errors:** `404` (`MATCH_NOT_FOUND`), `422` (out-of-range query params).

---

### 3.8 `POST /api/matches/:id/chat` & `GET /api/matches/:id/chat` *(Implemented — M5)*
- **Auth:** `POST` requires Bearer (`fan` or `admin`; unauth → `401`). `GET` is public.
- **`POST /api/matches/{match_id}/chat` Request Body:**
```json
{
  "text": "What a yorker by Bumrah!"
}
```
- **Processing Order (Strict — zero DB connection held during LLM call!):**
  1. Validate non-empty trimmed `text`, length `1..500`, no control chars (`422` if invalid).
  2. Enforce **sliding-window rate limit: max `5` requests per `10` seconds per `(user_id, match_id)`**. Exceeded → `429 RATE_LIMITED` with `Retry-After: <seconds>` header. *(Counts attempts before moderation so abusers cannot burn LLM quota!)*
  3. Confirm `match_id` exists (`404 MATCH_NOT_FOUND`).
  4. Run **Two-Layer Moderation Pipeline** (Layer 1 deterministic normalization/rules → optional Layer 2 Groq/Gemini safeguard with `2.5s` timeout; `CHAT_MODERATION_FAIL_CLOSED` controls `503` vs Layer 1 fallback). If abusive → return **`422 CHAT_MODERATION_BLOCKED`**, do **not** persist, do **not** broadcast!
  5. Persist approved row in `chat_messages` (`moderation_status`: `"approved"` = LLM passed, `"rule_passed"` = Layer 1 deterministic passed).
  6. Publish WS event `{ "type": "chat", "match_id": "...", "message": { ... } }` strictly **post-commit**.
- **Response `201 Created`:**
```json
{
  "message": {
    "id": "9f1a...",
    "match_id": "demo",
    "user_id": "b6c0e4f2-...",
    "name": "Rohit Sharma",
    "text": "What a yorker by Bumrah!",
    "moderation_status": "rule_passed",
    "created_at": "2026-12-26T04:15:00Z"
  }
}
```
- **Errors:** `401`, `404`, `422` (`VALIDATION_ERROR` or **`CHAT_MODERATION_BLOCKED`**), `429` (`RATE_LIMITED` + `Retry-After`), `503` (`MODERATION_UNAVAILABLE` when `CHAT_MODERATION_FAIL_CLOSED=true`).
- **`GET /api/matches/{match_id}/chat?before=<cursor>&limit=<1..100>` (`200 OK`, Public):** Returns `{ "messages": [...], "next_cursor": "..." | null, "has_more": bool }` ordered chronologically ascending; deleted authors (`user_id IS NULL`) serialize as `"Deleted Fan"`. Bad cursor → `422 INVALID_CURSOR`.

---

### 3.9 `POST /api/matches/:id/ask` & `GET /api/matches/:id/summaries` *(Implemented — M6)*
- **Auth:** Optional Bearer (`optional_user`; per-IP limit for anonymous: `10/60s`; authenticated: `20/60s`). `GET /summaries` is public read.
- **Request Body:**
```json
{
  "question": "Who is the top scorer?"
}
```
- **Response `200 OK` (Grounded Answer):**
```json
{
  "answer": "V. Kohli is the top scorer in the current innings with 38 runs off 22 balls (3 fours, 2 sixes).",
  "grounded": true,
  "refused": false,
  "source": "llm",
  "sources": ["innings:1.1", "deliveries:seq=1..39"],
  "intent": "top_scorer"
}
```
- **Response `200 OK` (Unsupported Question — Explicit Refusal):**
```json
{
  "answer": "I can't determine that from the available match data. I can only answer questions about the recorded score, wickets, overs, run rate, target, batters, bowlers, extras, highest over, innings summary, and recent deliveries for this match.",
  "grounded": true,
  "refused": true,
  "source": "policy_refusal",
  "sources": [],
  "intent": "unsupported"
}
```
- **G2 Innings Summary (`GET /api/matches/{match_id}/summaries?cycle=<n>`):** Returns `{ "match_id": "...", "cycle": <n>, "summaries": [...] }` containing idempotently persisted 3-highlight recaps (`evidence_seq` refs, `source: "llm" | "template_fallback"`).
- **Errors:** `404` (unknown match), `422` (empty, control chars, or `> 400` char question), `429` (rate limit + `Retry-After`). Never returns `500` when LLM provider is down — degrades cleanly to deterministic SQL template (`source: "template_fallback"`).

---

### 3.10 `POST /api/matches/:id/simulate` (Admin Only)
- **Auth:** Bearer required + **`user.role == "admin"`**.
  - Missing/invalid token → **`401 Unauthorized`**.
  - Valid `fan` token → **`403 Forbidden`**.
- **Request Body (Optional! Defaults to `{"action": "step"}` if omitted/empty):**
```json
{
  "action": "step",
  "outcome": null,
  "interval_ms": 3000
}
```
- **Supported Actions:**
  - `"step"` (default): immediately generates/persists/broadcasts 1 delivery (optionally seeded with controlled `outcome` like `{"batter_runs": 0, "extras_type": "wide", "extra_runs": 1, "is_wicket": false}` for deterministic testing in dev/staging — disallow arbitrary injection? No, admin-only is safe and super useful for demos/tests!).
  - `"start"`: sets `simulator_enabled = true`.
  - `"pause"`: sets `simulator_enabled = false` *(warn in UI if pausing `demo`!)*.
  - `"set_interval"`: updates `simulator_interval_ms` (`500..10000`).
  - `"reset_cycle"`: advances `current_cycle + 1` and begins fresh Innings 1 while keeping `current_seq` monotonically increasing!
- **Response `200 OK`:**
```json
{
  "match_id": "demo",
  "action": "step",
  "simulator_enabled": true,
  "simulator_interval_ms": 3000,
  "ball": { "seq": 43, "overs_display": "6.4", "total_runs": 1, "is_legal": true, "is_wicket": false }
}
```
- **Errors:** `401`, `403`, `404`, `422`.

---

## 4. Additive Extension Endpoints (Non-Breaking)

| Method | Path | Auth | Status | Purpose |
|---|---|---|---|---|
| `GET` | `/api/health/ready` | Public | **Implemented** | Checks PostgreSQL `SELECT 1`, latency, and `alembic_revision` (`503` if DB down); reports `simulator: "not_configured"` until M2 |
| `GET` | `/api/auth/me` | Bearer | **Implemented (M1)** | Returns current active `UserPublic` object (`password_hash` excluded) |
| `GET` | `/api/admin/status` | Admin | **Implemented (M1)** | Minimal RBAC verification endpoint (`401`/`403`/`200`) returning real DB/env status (no fake metrics) |
| `GET` | `/api/matches/:id` | Public | **Implemented (M2)** | Detailed match state, current scoreboard, `open_prediction_over`, current-cycle `innings_list` |
| `GET` | `/api/matches/:id/scoreboard` | Public | **Implemented (M2)** | Authoritative batting scorecard, bowling figures, extras breakdown, fall of wickets, over-by-over summary (`?cycle=&innings=`) |
| `GET` | `/api/matches/:id/chat?limit=50&before=<iso>` | Public | Planned | Cursor-paginated approved chat history |
| `GET` | `/api/matches/:id/predictions/me` | Bearer | **Implemented (M4)** | Authenticated fan's predictions (pending/scored/void) and match score summary |
| `GET` | `/api/matches/:id/summaries` | Public | Planned | Persisted G2 3-highlight innings summaries |
| `GET` | `/api/push/vapid-public-key` | Public | Planned | Returns Base64url VAPID public key (or `503` if push unconfigured) |
| `POST` | `/api/push/subscribe` | Bearer | Planned | Stores browser `PushSubscription` (`endpoint`, `keys.p256dh`, `keys.auth`, optional `match_id`) |
| `DELETE` | `/api/push/subscribe` | Bearer | Planned | Marks/removes caller's push subscription by `endpoint` |
| `GET` | `/api/admin/metrics` | Admin | Planned | Operational snapshot: active WS count, queue depths, AI provider quota usage, simulator lag |

### 4.1 Scoreboard Accounting Semantics (`GET /api/matches/:id/scoreboard`)
No field names or response shapes change; the units and MCC Law 21 rules implemented in `backend/app/matches/scoring.py` are:

| Field | Semantics / Unit |
|---|---|
| `extras.total` | `extras.wides + extras.no_balls + extras.byes + extras.leg_byes + extras.penalties` (matches `SUM(deliveries.extra_runs)`). |
| `extras.wides` | Sum of `extra_runs` on `extras_type = "wide"` deliveries. |
| `extras.no_balls` | Sum of raw `extra_runs` on `extras_type = "no_ball"` deliveries (includes any bye/leg-bye runs off a no-ball so `SUM(batter_runs) + extras.total == runs` always holds). |
| `bowler.wides` | Sum of wide `extra_runs` charged to the bowler (runs, **not** delivery count). |
| `bowler.no_balls` | Count of no-ball deliveries bowled (`+1` per `extras_type = "no_ball"` delivery, **not** runs). |
| `bowler.runs_conceded` | `wide`: `extra_runs`; `no_ball`: `batter_runs + 1` (1-run no-ball penalty + bat runs — any `extra_runs - 1` from byes/leg-byes off the no-ball remain team extras only); `none` / `bye` / `leg_bye` / `penalty`: `batter_runs` (`0` for `bye`/`leg_bye`, and `extra_runs` are never charged to the bowler). |
| `batters[].balls_faced` | Counts every delivery where `extras_type != "wide"` (no-balls count as balls faced; wides do not). |

### 4.2 `GET /api/matches/:id/predictions/me` *(Additive — Implemented in M4, `feat/predictions-leaderboard`)*
- **Auth:** Bearer required (`get_current_user`; `401` if missing/invalid/disabled). Always scoped strictly to `current_user.id` — no `user_id` query parameter (zero IDOR).
- **Query Params:** `cycle` (optional `int >= 1`), `innings` (optional `1..2`), `status` (optional `"pending" | "scored" | "void"`), `limit` (`int`, default `50`, `1 <= limit <= 100`). Note: `summary` aggregates across the match (optionally filtered by `cycle`), while `predictions` additionally honors `innings`, `status`, and `limit` ordered by `created_at DESC, id DESC`.
- **Response `200 OK` (`MyPredictionsResponse`):**
```json
{
  "match_id": "demo",
  "summary": {
    "total_points": 23,
    "exact_hits": 2,
    "adjacent_hits": 1,
    "predictions_scored": 4,
    "predictions_pending": 1,
    "predictions_void": 0
  },
  "predictions": [ /* PredictionResponse[] */ ]
}
```
- **Errors:** `401`, `404` (`MATCH_NOT_FOUND`), `422`.

---

## 5. HTTP Status Code Contract

| Status | Meaning in Krikbuzz Live |
|---|---|
| `200 OK` | Successful read, login, ask, simulate |
| `201 Created` | Signup, prediction created, approved chat message created |
| `401 Unauthorized` | Missing, malformed, expired, or invalid Bearer token / bad credentials |
| `403 Forbidden` | Authenticated user lacks required role (e.g., `fan` calling `/simulate`) |
| `404 Not Found` | Unknown match ID or subscription |
| `409 Conflict` | Duplicate email, duplicate prediction, prediction locked after over started, cycle changed, match not live, innings closed/not started |
| `422 Unprocessable Entity` | Request schema invalid, invalid bucket/over, **OR abusive chat rejected by moderation** |
| `429 Too Many Requests` | Prediction `20 / 60s` per-user limit, chat `5 / 10s` exceeded, auth/ask rate limit hit (`Retry-After` header set) |
| `503 Service Unavailable` | `/api/health/ready` only (DB unreachable or simulator stalled) |
