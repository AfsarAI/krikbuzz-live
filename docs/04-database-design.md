# 04 — Database Design

| Metadata | Value |
|---|---|
| **Status** | Draft *(10 of 11 tables implemented through migration `20261226_0006`; only optional B2 `push_subscriptions` remains)* |
| **Last reviewed** | 2026-12-26 |
| **Source-of-truth tier** | Tier 4 (Schema Design) enforcing Tier 1 (Official Contract & Scoring Rules) |
| **Related documents** | [01-requirements-analysis.md](01-requirements-analysis.md), [05-api-specification.md](05-api-specification.md), [06-websocket-and-realtime-design.md](06-websocket-and-realtime-design.md), [07-ai-system-design.md](07-ai-system-design.md) |
| **Open decisions** | Demo retention pruning policy (keep last 20,000 deliveries vs keep all on OCI 200 GB disk); M4 implemented defaults: cumulative leaderboard (`?cycle=` opt-in) and 1-indexed `over_number` |

---

## 1. Design Principles

1. **PostgreSQL as Single Source of Truth:** Every delivery, prediction, over settlement, chat message, summary, and subscription is committed to PostgreSQL before being exposed or broadcast.
2. **Monotonic Sequence Authority:** `matches.current_seq` (`BIGINT`) is incremented inside a `SELECT ... FOR UPDATE` transaction on the match row — guaranteeing gap-free, strictly increasing `seq` per match even across concurrent requests or multiple instances.
3. **Immutable Event Log + Write-Time Snapshots:** `deliveries` rows are append-only (except async `commentary_*` updates). Running totals (`cumulative_runs`, `cumulative_wickets`, `cumulative_legal_balls`) are computed atomically in the insert transaction for O(1) scoreboard reads and exact historical WS replay snapshots.
4. **Loop-Safe Demo Architecture (`cycle_number`):** Because `demo` loops forever while `seq` keeps growing monotonically, `innings`, `predictions`, and `over_settlements` include `cycle_number`. Loop 2 resets the scoreboard cleanly and unlocks fresh predictions **without** resetting `seq`!
5. **No Unnecessary Tables:** No standalone `leaderboard` table (derived via indexed SQL aggregation on `predictions`); no bloated event-bus tables. Exactly **11 tables**, each tied directly to a requirement (the original 10 plus `over_settlements` added in M4 migration `20261225_0004` as the durable single-row settlement idempotency/audit marker, even when zero fans predicted an over).

---

## 2. Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o{ predictions : "places"
    users ||--o{ chat_messages : "sends"
    users ||--o{ push_subscriptions : "registers"

    matches ||--o{ innings : "contains"
    matches ||--o{ deliveries : "records"
    matches ||--o{ predictions : "scopes"
    matches ||--o{ over_settlements : "settles"
    matches ||--o{ chat_messages : "hosts"
    matches ||--o{ push_subscriptions : "targets"
    matches ||--o{ innings_summaries : "summarizes"

    innings ||--o{ deliveries : "groups"
    innings ||--o{ predictions : "scopes_context"
    innings ||--o{ over_settlements : "records_settlement"
    innings ||--o| innings_summaries : "summarized_by"

    users {
        uuid id PK
        varchar email UK
        varchar name
        text password_hash
        varchar role
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    matches {
        varchar id PK
        varchar title
        varchar team_a
        varchar team_b
        int overs_per_innings
        varchar status
        int current_cycle
        int current_innings_number
        bigint current_seq
        boolean is_demo
        boolean simulator_enabled
        int simulator_interval_ms
        timestamptz last_ball_at
        timestamptz created_at
        timestamptz updated_at
    }

    innings {
        uuid id PK
        varchar match_id FK
        int cycle_number
        int innings_number
        varchar batting_team
        varchar bowling_team
        int target_runs
        int total_runs
        int wickets
        int legal_balls
        varchar status
        timestamptz started_at
        timestamptz ended_at
    }

    deliveries {
        uuid id PK
        varchar match_id FK
        uuid innings_id FK
        int cycle_number
        int innings_number
        bigint seq
        int over_number
        int delivery_in_over
        int legal_ball_number
        varchar batter
        varchar non_striker
        varchar bowler
        int batter_runs
        int extra_runs
        varchar extras_type
        int total_runs
        boolean is_legal
        boolean is_wicket
        varchar wicket_type
        varchar dismissed_batter
        varchar fielder
        int cumulative_runs
        int cumulative_wickets
        int cumulative_legal_balls
        text commentary_text
        varchar commentary_status
        varchar commentary_source
        varchar event_signature
        timestamptz bowled_at
    }

    innings_summaries {
        uuid id PK
        uuid innings_id FK
        varchar match_id FK
        jsonb highlights
        varchar source
        varchar model_used
        timestamptz created_at
    }

    predictions {
        uuid id PK
        varchar match_id FK
        int cycle_number
        smallint innings_number
        smallint over_number
        uuid user_id FK
        varchar bucket
        varchar status
        int actual_runs
        smallint points_awarded
        timestamptz created_at
        timestamptz scored_at
    }

    over_settlements {
        uuid id PK
        varchar match_id FK
        uuid innings_id FK
        int cycle_number
        smallint innings_number
        smallint over_number
        int actual_runs
        varchar winning_bucket
        smallint deliveries_count
        smallint legal_balls
        varchar settlement_reason
        bigint trigger_seq "no FK to deliveries"
        int predictions_scored
        timestamptz settled_at
    }

    chat_messages {
        uuid id PK
        varchar match_id FK
        uuid user_id FK
        varchar display_name_snapshot
        text text
        varchar moderation_status
        boolean is_visible
        timestamptz created_at
    }

    push_subscriptions {
        uuid id PK
        uuid user_id FK
        varchar match_id FK
        text endpoint UK
        text p256dh
        text auth
        varchar user_agent
        boolean is_active
        int failure_count
        timestamptz last_success_at
        timestamptz created_at
    }

    ai_commentary_cache {
        varchar cache_key PK
        text commentary_text
        varchar model_used
        int hit_count
        timestamptz created_at
    }

    ai_usage_logs {
        bigserial id PK
        varchar task_type
        varchar provider
        varchar model
        varchar status
        int latency_ms
        int prompt_tokens
        int completion_tokens
        timestamptz created_at
    }
```

---

## 3. Detailed Table Specifications

> Note on enums: prefer `VARCHAR` + PostgreSQL `CHECK` constraints (or SQLAlchemy `native_enum=False`) over native PostgreSQL `ENUM` types so Alembic migrations remain painless when adding values later.

### 3.1 `users` *(Implemented — Migration `20261223_0002`)*
- **Purpose:** Authenticated fans and admins.
- **Relationships:** Future 1:N to `predictions`, `chat_messages`, `push_subscriptions` (not yet created).
- **Implemented ORM & migration:** `backend/app/auth/models.py` (`User`), `backend/alembic/versions/20261223_0002_create_users_table.py`.

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | `PK` (`pk_users`) |
| `email` | `VARCHAR(254)` | NO | — | `UNIQUE` (`uq_users_email`), `CHECK (email = lower(btrim(email)) AND char_length(email) BETWEEN 3 AND 254)` (`ck_users_email_normalized`) |
| `name` | `VARCHAR(100)` | NO | — | `CHECK (char_length(btrim(name)) BETWEEN 1 AND 100)` (`ck_users_name_non_empty`) |
| `password_hash` | `TEXT` | NO | — | Argon2id hash string from `pwdlib[argon2]` (never serialized!) |
| `role` | `VARCHAR(16)` | NO | `'fan'` | `CHECK (role IN ('fan', 'admin'))` (`ck_users_role_valid`) |
| `is_active` | `BOOLEAN` | NO | `true` | Allows soft account disable without breaking history |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | From `TimestampMixin` |
| `updated_at` | `TIMESTAMPTZ` | NO | `now()` | From `TimestampMixin` (`onupdate=func.now()`) |

- **Indexes:** Functional unique index `uq_users_email_lower` on `lower(email)` (defense in depth alongside `uq_users_email` and `ck_users_email_normalized`).
- **Remaining 5 planned tables (`innings_summaries`, `chat_messages`, `push_subscriptions`, `ai_commentary_cache`, `ai_usage_logs`):** *Planned for subsequent vertical slices (M5–M6, B2).* (`predictions` and `over_settlements` are implemented in migration `20261225_0004`.)

### 3.2 `matches` *(Implemented — Migration `20261225_0003`)*
- **Purpose:** Match configuration, live simulator control, and authoritative monotonic `seq` counter.
- **Implemented ORM & migration:** `backend/app/matches/models.py` (`Match`), `backend/alembic/versions/20261225_0003_create_matches_innings_deliveries.py`.
- **Relationships:** 1:N to `innings`, `deliveries` *(implemented)*; `predictions`, `chat_messages`, `innings_summaries`, `push_subscriptions` *(planned)*.
- **Design note on teams/players:** Teams (`team_a`, `team_b`, `batting_team`, `bowling_team`) and player names (`batter`, `non_striker`, `bowler`, `dismissed_batter`, `fielder`) are stored as trimmed string columns rather than separate `teams`/`players` tables, preserving the lean 11-table architecture.

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `VARCHAR(64)` | NO | — | `PK` — slug such as `'demo'` (directly matches API `:id`), non-empty CHECK |
| `title` | `VARCHAR(160)` | NO | — | Non-empty CHECK |
| `team_a` | `VARCHAR(64)` | NO | — | Non-empty CHECK; distinct case-insensitively from `team_b` |
| `team_b` | `VARCHAR(64)` | NO | — | Non-empty CHECK |
| `overs_per_innings` | `SMALLINT` | NO | `10` | `CHECK (overs_per_innings BETWEEN 1 AND 50)` |
| `status` | `VARCHAR(24)` | NO | `'scheduled'` | `CHECK (status IN ('scheduled','live','innings_break','completed'))` |
| `current_cycle` | `INT` | NO | `1` | Increments when `demo` loops back to Innings 1 (`>= 1`) |
| `current_innings_number` | `SMALLINT` | NO | `1` | `CHECK (current_innings_number IN (1, 2))` |
| `current_seq` | `BIGINT` | NO | `0` | Monotonic sequence authority (`SELECT ... FOR UPDATE`, `>= 0`) |
| `is_demo` | `BOOLEAN` | NO | `false` | `true` enables infinite looping (M3 simulator) |
| `simulator_enabled` | `BOOLEAN` | NO | `false` | Reserved for admin `POST /api/matches/:id/simulate` (M3) |
| `simulator_interval_ms` | `INT` | NO | `3000` | `CHECK (simulator_interval_ms BETWEEN 500 AND 10000)` |
| `last_ball_at` | `TIMESTAMPTZ` | YES | `NULL` | Heartbeat/watchdog checks staleness |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | From `TimestampMixin` |
| `updated_at` | `TIMESTAMPTZ` | NO | `now()` | From `TimestampMixin` |

### 3.3 `innings` *(Implemented — Migration `20261225_0003`)*
- **Purpose:** One row per innings within a match loop cycle; stores denormalized quick-read summary updated inside the ball commit transaction.
- **Implemented ORM & migration:** `backend/app/matches/models.py` (`Innings`), `backend/alembic/versions/20261225_0003_create_matches_innings_deliveries.py`.

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | `PK` |
| `match_id` | `VARCHAR(64)` | NO | — | `FK -> matches.id ON DELETE CASCADE` |
| `cycle_number` | `INT` | NO | `1` | `>= 1` |
| `innings_number` | `SMALLINT` | NO | — | `CHECK (innings_number IN (1, 2))` |
| `batting_team` | `VARCHAR(64)` | NO | — | Non-empty CHECK; distinct from `bowling_team` |
| `bowling_team` | `VARCHAR(64)` | NO | — | Non-empty CHECK |
| `target_runs` | `INT` | YES | `NULL` | Set for Innings 2 (`innings_1.total_runs + 1`), `>= 1` when present |
| `total_runs` | `INT` | NO | `0` | `>= 0` (reconciles with `SUM(deliveries.total_runs)`) |
| `wickets` | `SMALLINT` | NO | `0` | `CHECK (wickets BETWEEN 0 AND 10)` |
| `legal_balls` | `INT` | NO | `0` | `>= 0` (reconciles with `COUNT(*) WHERE is_legal`) |
| `status` | `VARCHAR(24)` | NO | `'live'` | `CHECK (status IN ('live','completed'))` |
| `started_at` | `TIMESTAMPTZ` | NO | `now()` | |
| `ended_at` | `TIMESTAMPTZ` | YES | `NULL` | |

- **Unique Constraint:** `UNIQUE (match_id, cycle_number, innings_number)` (`uq_innings_match_cycle_number`).

### 3.4 `deliveries` (Core Event Log) *(Implemented — Migration `20261225_0003`)*
- **Purpose:** Immutable persisted record for every single ball bowled (legal or illegal), ordered strictly by `seq`.
- **Implemented ORM & migration:** `backend/app/matches/models.py` (`Delivery`), `backend/alembic/versions/20261225_0003_create_matches_innings_deliveries.py`.
- **Additional DB CHECK invariants enforced in PostgreSQL:**
  - `(is_legal AND legal_ball_number BETWEEN 1 AND 6) OR (NOT is_legal AND legal_ball_number IS NULL)`
  - `extras_type NOT IN ('wide','bye','leg_bye') OR batter_runs = 0`
  - `(extras_type = 'none' AND extra_runs = 0) OR (extras_type <> 'none' AND extra_runs >= 1)`
  - `(is_wicket AND wicket_type IS NOT NULL AND dismissed_batter IS NOT NULL AND dismissed_batter IN (batter, non_striker)) OR (NOT is_wicket AND wicket_type IS NULL AND dismissed_batter IS NULL AND fielder IS NULL)`
  - `wicket_type` domain uses `retired_out` (not `retired_hurt`) so every `is_wicket = true` row increments team wickets unambiguously.

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | `PK` |
| `match_id` | `VARCHAR(64)` | NO | — | `FK -> matches.id ON DELETE CASCADE` |
| `innings_id` | `UUID` | NO | — | `FK -> innings.id ON DELETE CASCADE` |
| `cycle_number` | `INT` | NO | — | Denormalized from `innings` for fast filtered queries |
| `innings_number` | `SMALLINT` | NO | — | `1` or `2` |
| `seq` | `BIGINT` | NO | — | Monotonically increasing per match (`>= 1`) |
| `over_number` | `SMALLINT` | NO | — | **1-indexed (`1..overs_per_innings`)** — see Ambiguity A1 |
| `delivery_in_over` | `SMALLINT` | NO | — | Raw ordinal inside over (`1, 2, 3, ...`, includes extras) |
| `legal_ball_number` | `SMALLINT` | YES | `NULL` | `1..6` when `is_legal=true`; `NULL` for wide/no-ball |
| `batter` | `VARCHAR(100)` | NO | — | Striker facing the delivery |
| `non_striker` | `VARCHAR(100)` | NO | — | Non-striker |
| `bowler` | `VARCHAR(100)` | NO | — | Bowler |
| `batter_runs` | `SMALLINT` | NO | `0` | `CHECK (batter_runs BETWEEN 0 AND 6)` |
| `extra_runs` | `SMALLINT` | NO | `0` | `CHECK (extra_runs >= 0)` |
| `extras_type` | `VARCHAR(16)` | NO | `'none'` | `CHECK (extras_type IN ('none','wide','no_ball','bye','leg_bye','penalty'))` |
| `total_runs` | `SMALLINT` | NO | `0` | `CHECK (total_runs = batter_runs + extra_runs)` |
| `is_legal` | `BOOLEAN` | NO | — | `CHECK (is_legal = (extras_type NOT IN ('wide','no_ball')))` |
| `is_wicket` | `BOOLEAN` | NO | `false` | |
| `wicket_type` | `VARCHAR(32)` | YES | `NULL` | `bowled`, `caught`, `lbw`, `run_out`, `stumped`, `hit_wicket` |
| `dismissed_batter` | `VARCHAR(100)` | YES | `NULL` | May equal `non_striker` on run out! |
| `fielder` | `VARCHAR(100)` | YES | `NULL` | Catcher/stumper/run-out thrower |
| `cumulative_runs` | `INT` | NO | — | Innings total *after* this delivery |
| `cumulative_wickets` | `SMALLINT` | NO | — | Innings wickets *after* this delivery |
| `cumulative_legal_balls` | `INT` | NO | — | Innings legal balls *after* this delivery |
| `commentary_text` | `TEXT` | YES | `NULL` | Populated asynchronously (never blocks insert/WS!) |
| `commentary_status` | `VARCHAR(16)` | NO | `'pending'` | `CHECK (commentary_status IN ('pending','ready','fallback','failed'))` |
| `commentary_source` | `VARCHAR(24)` | YES | `NULL` | `CHECK (commentary_source IS NULL OR commentary_source IN ('llm','cached_llm','template_fallback'))` |
| `event_signature` | `VARCHAR(128)` | YES | `NULL` | Deterministic cache key hash of ball event attributes |
| `bowled_at` | `TIMESTAMPTZ` | NO | `now()` | Server UTC commit time |

- **Unique Constraints:**
  - `UNIQUE (match_id, seq)` — core invariant for replay & deduplication!
  - `UNIQUE (innings_id, over_number, delivery_in_over)` — prevents duplicate slot inside an over.
- **Indexes:**
  - `(match_id, seq ASC)` — primary index for `GET /api/matches/:id/balls?since=<seq>` and WS replay! (Covered by unique constraint.)
  - `(innings_id, over_number)` — fast over-run sum for prediction scoring.
  - `(innings_id, batter)` and `(innings_id, bowler)` — fast SQL scorecard & Ask the Match aggregations.
  - `(match_id, cycle_number, innings_number, seq DESC)` — fast latest-state reads.

### 3.5 `innings_summaries` (G2)
- **Purpose:** Persisted 3-highlight grounded recap generated when an innings ends.

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | `PK` |
| `innings_id` | `UUID` | NO | — | `UNIQUE`, `FK -> innings.id ON DELETE CASCADE` |
| `match_id` | `VARCHAR(64)` | NO | — | `FK -> matches.id ON DELETE CASCADE` |
| `highlights` | `JSONB` | NO | — | Array of 3 objects: `[{"text": "...", "evidence_seq": [12, 18]}]` |
| `source` | `VARCHAR(24)` | NO | — | `CHECK (source IN ('llm','template_fallback'))` |
| `model_used` | `VARCHAR(100)` | YES | `NULL` | |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | |

### 3.6 `predictions` *(Implemented — Migration `20261225_0004`)*
- **Purpose:** Fan over-run bucket predictions and deterministic scoring results.
- **Implemented ORM & migration:** `backend/app/predictions/models.py` (`Prediction`), `backend/alembic/versions/20261225_0004_create_predictions_tables.py` (`down_revision = "20261225_0003"`).

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | `PK` (`pk_predictions`) |
| `match_id` | `VARCHAR(64)` | NO | — | `FK -> matches.id ON DELETE CASCADE` (`fk_predictions_match_id_matches`) |
| `cycle_number` | `INT` | NO | — | `ck_predictions_cycle_positive` (`cycle_number >= 1`) |
| `innings_number` | `SMALLINT` | NO | — | `ck_predictions_innings_number_valid` (`IN (1, 2)`) |
| `over_number` | `SMALLINT` | NO | — | `ck_predictions_over_number_positive` (`>= 1`, 1-indexed) |
| `user_id` | `UUID` | NO | — | `FK -> users.id ON DELETE CASCADE` (`fk_predictions_user_id_users`) |
| `bucket` | `VARCHAR(8)` | NO | — | `ck_predictions_bucket_valid` (`IN ('0-5', '6-10', '11+')`) |
| `status` | `VARCHAR(16)` | NO | `'pending'` | `ck_predictions_status_valid` (`IN ('pending', 'scored', 'void')`) |
| `actual_runs` | `INT` | YES | `NULL` | Runs scored in that over across all deliveries incl. extras (no upper cap) |
| `points_awarded` | `SMALLINT` | YES | `NULL` | `IN (0, 3, 10)` when `status = 'scored'` |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | |
| `scored_at` | `TIMESTAMPTZ` | YES | `NULL` | Set when transitioned to `'scored'` or `'void'` |

- **Composite FK:** `fk_predictions_innings_context`: `(match_id, cycle_number, innings_number)` → `innings(match_id, cycle_number, innings_number) ON DELETE CASCADE` (validates against `uq_innings_match_cycle_number`).
- **Unique Constraint:** `uq_predictions_user_over`: `UNIQUE (match_id, cycle_number, innings_number, over_number, user_id)` — **enforces 1 prediction per fan per over under race conditions!**
- **State Consistency CHECK (`ck_predictions_state_consistent`):**
  `(status = 'pending' AND actual_runs IS NULL AND points_awarded IS NULL AND scored_at IS NULL) OR (status = 'scored' AND actual_runs IS NOT NULL AND actual_runs >= 0 AND points_awarded IN (0, 3, 10) AND scored_at IS NOT NULL) OR (status = 'void' AND actual_runs IS NULL AND points_awarded IS NULL AND scored_at IS NOT NULL)`
- **Indexes:**
  - `ix_predictions_settlement_lookup`: `(match_id, status, cycle_number, innings_number, over_number)` — fast batch settlement at over end.
  - `ix_predictions_leaderboard_scored`: `(match_id, user_id, points_awarded)` `WHERE status = 'scored'` — partial index for cumulative leaderboard aggregation.
  - `ix_predictions_user_history`: `(match_id, user_id, created_at DESC)` — fast `/predictions/me` history reads.
  - `ix_predictions_leaderboard_cycle`: `(match_id, cycle_number, user_id)` `WHERE status = 'scored'` — partial index for optional `?cycle=` leaderboard filter.

### 3.6.1 `over_settlements` *(Implemented — Migration `20261225_0004`)*
- **Purpose:** Durable single-row idempotency and audit marker created exactly once per settled over (including overs with `0` fan predictions), enabling multi-worker `INSERT ... ON CONFLICT DO NOTHING RETURNING id` gating so settlements and `prediction_scored` events never double-fire.
- **Implemented ORM & migration:** `backend/app/predictions/models.py` (`OverSettlement`), `backend/alembic/versions/20261225_0004_create_predictions_tables.py`.

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | `PK` (`pk_over_settlements`) |
| `match_id` | `VARCHAR(64)` | NO | — | `FK -> matches.id ON DELETE CASCADE` (`fk_over_settlements_match_id_matches`) |
| `innings_id` | `UUID` | NO | — | `FK -> innings.id ON DELETE CASCADE` (`fk_over_settlements_innings_id_innings`) |
| `cycle_number` | `INT` | NO | — | `ck_over_settlements_cycle_positive` (`>= 1`) |
| `innings_number` | `SMALLINT` | NO | — | `ck_over_settlements_innings_number_valid` (`IN (1, 2)`) |
| `over_number` | `SMALLINT` | NO | — | `ck_over_settlements_over_number_positive` (`>= 1`) |
| `actual_runs` | `INT` | NO | — | `ck_over_settlements_actual_runs_non_negative` (`>= 0`) |
| `winning_bucket` | `VARCHAR(8)` | NO | — | `ck_over_settlements_winning_bucket_valid` (`IN ('0-5', '6-10', '11+')`) |
| `deliveries_count` | `SMALLINT` | NO | — | `ck_over_settlements_deliveries_count_positive` (`>= 1`) |
| `legal_balls` | `SMALLINT` | NO | — | `ck_over_settlements_legal_balls_range` (`BETWEEN 0 AND 6`; `0` allowed for all-out on opening wide!) |
| `settlement_reason` | `VARCHAR(24)` | NO | — | `ck_over_settlements_settlement_reason_valid` (`IN ('over_completed', 'innings_completed')`) |
| `trigger_seq` | `BIGINT` | NO | — | `ck_over_settlements_trigger_seq_positive` (`>= 1`); **intentionally NO FK to `deliveries`** so future delivery retention pruning never breaks or cascades settlements |
| `predictions_scored` | `INT` | NO | `0` | `ck_over_settlements_predictions_scored_non_negative` (`>= 0`) |
| `settled_at` | `TIMESTAMPTZ` | NO | `now()` | |

- **Composite FK:** `fk_over_settlements_innings_context`: `(match_id, cycle_number, innings_number)` → `innings(match_id, cycle_number, innings_number) ON DELETE CASCADE`.
- **Unique Constraints:**
  - `uq_over_settlements_context`: `UNIQUE (match_id, cycle_number, innings_number, over_number)`
  - `uq_over_settlements_innings_over`: `UNIQUE (innings_id, over_number)`
- **Index:** `ix_over_settlements_match_settled`: `(match_id, settled_at DESC)`.

### 3.7 `chat_messages` *(Implemented — Migration `20261226_0005`)*
- **Purpose:** Persisted match-specific fan chat. Rejected/abusive messages (`HTTP 422 CHAT_MODERATION_BLOCKED`) are **never** persisted or broadcast; only anonymized category/provider metadata is logged.

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | `PK (pk_chat_messages)` |
| `match_id` | `VARCHAR(64)` | NO | — | `FK -> matches.id ON DELETE CASCADE` |
| `user_id` | `UUID` | YES | `NULL` | `FK -> users.id ON DELETE SET NULL` (preserves chat thread on account delete) |
| `display_name_snapshot` | `VARCHAR(100)` | NO | — | `ck_chat_messages_display_name_non_empty` (`char_length(btrim(...)) >= 1`); API masks author as `"Deleted Fan"` whenever `user_id IS NULL` |
| `text` | `TEXT` | NO | — | `ck_chat_messages_text_length` (`BETWEEN 1 AND 500`) |
| `moderation_status` | `VARCHAR(24)` | NO | `'rule_passed'` | `ck_chat_messages_moderation_status_valid` (`IN ('approved','rule_passed')`) — `'approved'` = LLM safeguard passed, `'rule_passed'` = deterministic Layer 1 passed |
| `is_visible` | `BOOLEAN` | NO | `true` | Allows admin moderation hide later |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | |

- **Indexes:** `ix_chat_messages_match_created_id` on `(match_id, created_at, id)` (PostgreSQL backward B-tree scan supports `ORDER BY created_at DESC, id DESC` cursor pagination efficiently).

### 3.8 `push_subscriptions` (B2)
- **Purpose:** Standard Web Push (RFC 8030) subscription records for wicket alerts.

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `UUID` | NO | `gen_random_uuid()` | `PK` |
| `user_id` | `UUID` | NO | — | `FK -> users.id ON DELETE CASCADE` (authenticated opt-in prevents spam) |
| `match_id` | `VARCHAR(64)` | YES | `NULL` | `FK -> matches.id ON DELETE CASCADE` (`NULL` = all live matches) |
| `endpoint` | `TEXT` | NO | — | `UNIQUE` browser push relay URL (validate HTTPS & SSRF allowlist!) |
| `p256dh` | `TEXT` | NO | — | Client ECDH public key (base64url) |
| `auth` | `TEXT` | NO | — | Client auth secret (base64url) |
| `user_agent` | `VARCHAR(255)` | YES | `NULL` | Debug/device label only |
| `is_active` | `BOOLEAN` | NO | `true` | Set `false` on HTTP `404`/`410` from push service |
| `failure_count` | `SMALLINT` | NO | `0` | Deactivate after 3 consecutive transient errors |
| `last_success_at` | `TIMESTAMPTZ` | YES | `NULL` | |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | |

- **Indexes:** `(match_id, is_active)` WHERE `is_active = true` — fast wicket fan-out lookup.

### 3.9 `ai_commentary_cache`
- **Purpose:** Content-addressed cache of verified LLM-generated commentary lines keyed by delivery outcome attributes (solves 28,800 balls/day vs free-tier LLM caps).

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `cache_key` | `VARCHAR(128)` | NO | — | `PK` SHA-256 hex of canonical ball facts (outcome, wicket_type, extras_type, runs, over_phase, slot_variant) |
| `commentary_text` | `TEXT` | NO | — | Template-parameterized or literal grounded line (see Doc `07`) |
| `model_used` | `VARCHAR(100)` | NO | — | |
| `hit_count` | `INT` | NO | `0` | Observability |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | |

### 3.10 `ai_usage_logs`
- **Purpose:** Lightweight audit and rate-budget accounting across providers (zero prompt PII logged!).

| Column | Type | Nullable | Default | Constraints / Notes |
|---|---|---|---|---|
| `id` | `BIGSERIAL` | NO | — | `PK` |
| `task_type` | `VARCHAR(24)` | NO | — | `CHECK (task_type IN ('commentary','ask','moderation','summary'))` |
| `provider` | `VARCHAR(40)` | NO | — | `groq`, `gemini`, `cf_ai`, `openrouter`, `template`, `rules` |
| `model` | `VARCHAR(100)` | NO | — | |
| `status` | `VARCHAR(24)` | NO | — | `ok`, `timeout`, `rate_limited`, `error`, `fallback`, `cache_hit`, `blocked` |
| `latency_ms` | `INT` | NO | `0` | |
| `prompt_tokens` | `INT` | YES | `NULL` | |
| `completion_tokens` | `INT` | YES | `NULL` | |
| `created_at` | `TIMESTAMPTZ` | NO | `now()` | |

- **Indexes:** `(provider, model, created_at DESC)` — exact rolling RPM/RPD budget checks inside backend.

---

## 4. Cricket Scoring Derivation Rules & Canonical SQL

### 4.1 Legal Delivery Accounting
- `is_legal = (extras_type NOT IN ('wide', 'no_ball'))`.
- **Byes (`bye`), leg-byes (`leg_bye`), and penalties (`penalty`) ARE legal deliveries** (they increment `legal_balls` and team `total_runs`, never `batter_runs` or bowler's `runs_conceded` — only `batter_runs`, which is `0` for `bye`/`leg_bye`, is charged to the bowler).
- **Wides (`wide`) and no-balls (`no_ball`) are NOT legal deliveries** (do NOT increment `legal_balls`, DO add to team `total_runs`), with distinct bowler and extras accounting matching MCC Law 21 and `backend/app/matches/scoring.py`:
  - **`wide`:** bowler concedes the full wide `extra_runs` (`runs_conceded += extra_runs`); `bowler.wides` and `extras.wides` both sum wide `extra_runs`. Not counted as a ball faced by the batter.
  - **`no_ball`:** bowler concedes **`batter_runs + 1`** (the 1-run no-ball penalty plus runs off the bat); any additional `extra_runs - 1` (byes/leg-byes off the no-ball) stay in team extras only and are **not** charged to the bowler. `extras.no_balls` sums raw `extra_runs` so the reconciliation invariant `SUM(batter_runs) + extras.total == runs` always holds. `bowler.no_balls` counts no-ball deliveries (`+= 1`, not runs). Counted as a ball faced by the batter.
- **Overs display formula** (never use float arithmetic `legal_balls / 6` as `1.6`!):
  - `completed_overs = legal_balls // 6`
  - `balls_in_current_over = legal_balls % 6`
  - `overs_display = f"{completed_overs}.{balls_in_current_over}"` (e.g., `14` legal balls → `"2.2"`)
- **Run rate formula:**
  - `run_rate = round((total_runs * 6.0) / legal_balls, 2)` if `legal_balls > 0` else `0.00`.
- **Required run rate (Innings 2):**
  - `runs_needed = max(0, target_runs - total_runs)`
  - `balls_remaining = (overs_per_innings * 6) - legal_balls`
  - `req_run_rate = round((runs_needed * 6.0) / balls_remaining, 2)` if `balls_remaining > 0` else `None`.
- **Wickets credited to bowler:** exclude `'run_out'`, `'retired_hurt'`, `'obstructing_field'`.

### 4.2 Prediction Bucket & Scoring Function
- `bucket_of(runs)`:
  - `0 <= runs <= 5` → `'0-5'` (index `0`)
  - `6 <= runs <= 10` → `'6-10'` (index `1`)
  - `runs >= 11` → `'11+'` (index `2`)
- `score_prediction(predicted_bucket, actual_runs)`:
  - `diff = abs(INDEX[predicted_bucket] - INDEX[bucket_of(actual_runs)])`
  - `diff == 0` → `10`
  - `diff == 1` → `3`
  - `diff == 2` → `0`

### 4.3 Key Analytical SQL Queries

**Top Scorers (Current Cycle & Innings — powers Ask the Match & Scorecard):**
```sql
SELECT
  batter,
  SUM(batter_runs) AS runs,
  COUNT(*) FILTER (WHERE extras_type <> 'wide') AS balls_faced,
  COUNT(*) FILTER (WHERE batter_runs = 4 AND extras_type IN ('none','no_ball')) AS fours,
  COUNT(*) FILTER (WHERE batter_runs = 6 AND extras_type IN ('none','no_ball')) AS sixes
FROM deliveries
WHERE innings_id = :innings_id
GROUP BY batter
ORDER BY runs DESC, balls_faced ASC, batter ASC
LIMIT 5;
```

**Leaderboard (Deterministic Tie-Breaking):**
```sql
SELECT
  u.id AS user_id,
  u.name,
  COALESCE(SUM(p.points_awarded), 0) AS total_points,
  COUNT(*) FILTER (WHERE p.points_awarded = 10) AS exact_hits,
  COUNT(*) FILTER (WHERE p.points_awarded = 3) AS adjacent_hits,
  COUNT(*) FILTER (WHERE p.status = 'scored') AS predictions_scored,
  MIN(p.scored_at) FILTER (WHERE p.points_awarded = 10) AS earliest_exact_at
FROM predictions p
JOIN users u ON u.id = p.user_id
WHERE p.match_id = :match_id
  AND p.status = 'scored'
GROUP BY u.id, u.name
ORDER BY
  total_points DESC,
  exact_hits DESC,
  adjacent_hits DESC,
  earliest_exact_at ASC NULLS LAST,
  u.id ASC
LIMIT 100;
```

**Missed Balls Replay (`GET /api/matches/:id/balls?since=<seq>`):**
```sql
SELECT *
FROM deliveries
WHERE match_id = :match_id
  AND seq > :since
ORDER BY seq ASC
LIMIT :limit;
```

---

## 5. Transaction Boundaries & Consistency

1. **Insert Delivery + Update Match/Innings + Settle Over Predictions** — executed in **one ACID transaction**:
   - `SELECT * FROM matches WHERE id = :id FOR UPDATE` (serializes all writers for that match)
   - Determine active `innings` (`FOR UPDATE`) and insert/flush delivery (`next_seq = match.current_seq + 1`)
   - `UPDATE innings SET total_runs=..., wickets=..., legal_balls=...`
   - If over completed (6th legal ball) OR innings completed (all out / max overs / target chased):
     - Call `settle_over_in_tx()`: aggregate `SUM(total_runs)`, `COUNT(*)`, `COUNT(*) FILTER (WHERE is_legal)` for `(innings_id, over_number)`, then `INSERT INTO over_settlements (...) VALUES (...) ON CONFLICT (match_id, cycle_number, innings_number, over_number) DO NOTHING RETURNING id`. If already settled (`None`), skip updating predictions and emit zero duplicate events.
     - Single atomic `CASE` `UPDATE predictions SET actual_runs=..., points_awarded=..., status='scored', scored_at=:ts WHERE match_id=:mid AND cycle_number=:c AND innings_number=:inn AND over_number=:over AND status='pending' RETURNING id`, then store `predictions_scored = len(updated_ids)` on `over_settlements`.
   - If innings completed: call `void_future_innings_predictions_in_tx()` to mark unstarted future overs (`over_number > :over AND status = 'pending'`) as `'void'`.
   - `UPDATE matches SET current_seq = :next_seq, last_ball_at = now(), ...` → `COMMIT`.
   - **Only after `COMMIT` succeeds** publish WebSocket events (`cycle_started` → `ball` → `prediction_scored`) and enqueue async AI/Push tasks!
   - On `reset_match_cycle()`, call `void_cycle_predictions_in_tx()` before incrementing `current_cycle` so outgoing pending rows never orphan.
2. **Submit Prediction** — single transaction with deadlock-free lock hierarchy (`matches` → `innings` → `deliveries` / `over_settlements` / `predictions`):
   - `SELECT * FROM matches WHERE id = :mid FOR SHARE` → `SELECT * FROM innings WHERE ... FOR SHARE` (allows parallel fan submissions while strictly blocking against `record_delivery()`'s `FOR UPDATE`).
   - Check `EXISTS (SELECT 1 FROM deliveries WHERE innings_id=:iid AND over_number=:over)` (legal **or** illegal `wide`/`no_ball`) plus defense-in-depth `EXISTS (SELECT 1 FROM over_settlements WHERE innings_id=:iid AND over_number=:over)` → if true, return `409 Conflict` (`PREDICTION_LOCKED`).
   - Attempt `INSERT INTO predictions (...)` → catch `IntegrityError` scoped specifically to SQLSTATE `23505` and return `409 Conflict` (`DUPLICATE_PREDICTION`).

---

## 6. Storage Sizing, Retention & Data Lifecycle

At 1 delivery every 3 seconds = **28,800 deliveries/day**:
- 40 days (22 Dec 2026 → 31 Jan 2027) ≈ **1,152,000 rows**.
- Avg row + indexes ≈ **400–550 bytes** → **~460–630 MB** total!
- On **Oracle Cloud Always Free (200 GB block pool, ≥ 47 GB boot volume)**: 630 MB is < 2% of disk — completely comfortable!
- On **Supabase Free (500 MB cap)**: **would overflow before 31 Jan without pruning!**
- **Proposed Housekeeping Policy (safe for monotonic `seq`):**
  - Keep **last 7 days** (≈ 200,000 deliveries ≈ 90–110 MB) OR last `500` completed demo cycles in `deliveries` if running on tight storage.
  - Never delete deliveries from `current_cycle` or reset `matches.current_seq`.
  - If a reconnecting client sends `since` older than the oldest retained `seq`, return a clean notice/flag `history_truncated: true` + `earliest_available_seq` so clients fast-forward gracefully instead of hanging.
  - Prune `ai_usage_logs` older than 30 days.
  - User account deletion: `chat_messages.user_id` → `NULL` + `display_name_snapshot = 'Deleted Fan'`; `push_subscriptions` → `CASCADE` delete; `predictions` → `CASCADE` delete (or anonymize — default `CASCADE` for GDPR cleanliness).

---

## 7. SQLAlchemy 2.0 & Alembic Strategy

- **ORM Style:** SQLAlchemy 2.0 declarative `Mapped[T]` / `mapped_column()` models with async `AsyncSession` (`asyncpg` driver) and explicit `expire_on_commit=False`.
- **Connection Pool Sizing:** On a 1–2 OCPU / 1–12 GB VM with PostgreSQL default `max_connections = 100`, configure `pool_size=10, max_overflow=10, pool_pre_ping=True, pool_recycle=1800`. Never hold a DB session open while awaiting an LLM HTTP call or WebSocket `receive()`!
- **Alembic Workflow:**
  - Async `env.py` configured from `DATABASE_URL` env var (never hardcoded credentials).
  - Sequential, descriptive, reversible migrations (`0001_initial_schema.py`, etc.).
  - Production startup runs `alembic upgrade head` in a one-shot release/entrypoint step (before Uvicorn starts, so multiple instances never race migrations).
  - Seed script (`scripts/seed_demo.py`) is **idempotent**: creates `demo` match and env-configured admin user only if missing.
