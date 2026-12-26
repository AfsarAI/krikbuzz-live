export interface ModuleRoadmapItem {
  id: string
  name: string
  tier: string
  status: 'live' | 'planned'
  description: string
  endpoints: string
  route: string
}

export interface ApiContractRow {
  method: 'GET' | 'POST' | 'WS'
  path: string
  auth: string
  expected: string
  status: 'live' | 'planned'
  notes: string
}

export const MODULE_ROADMAP: ModuleRoadmapItem[] = [
  {
    id: 'foundation',
    name: 'Core API & PostgreSQL Foundation',
    tier: 'Foundation',
    status: 'live',
    description:
      'FastAPI app factory, Pydantic config, structured JSON logs, async SQLAlchemy 2.0 pool, Alembic baseline migration, and real readiness probing.',
    endpoints: 'GET /api/health · GET /api/health/ready',
    route: '/system',
  },
  {
    id: 'auth',
    name: 'Authentication & Role Enforcement',
    tier: 'M1 · 10 pts',
    status: 'live',
    description:
      'PostgreSQL users table (normalized email + CHECK constraints), Argon2id password hashing, pinned HS256 JWT bearer tokens, public signup hardcoded to fan role, rate limiting, and server-side RBAC.',
    endpoints: 'POST /api/auth/signup · /login · GET /me',
    route: '/login',
  },
  {
    id: 'live-feed',
    name: 'Deterministic Scoring Engine & Demo Simulator',
    tier: 'M2 / M3 · 12 pts',
    status: 'live',
    description:
      'PostgreSQL matches/innings/deliveries schema, pure legal-ball scoring engine, idempotent demo seeding, advisory-locked simulator loop, and admin POST /simulate controls.',
    endpoints: 'GET /api/matches · /:id/balls · /:id/scoreboard · POST /simulate',
    route: '/matches/demo',
  },
  {
    id: 'realtime',
    name: 'WebSocket Hub & Gap-Free Replay',
    tier: 'M3 · 20 pts',
    status: 'live',
    description:
      'Native raw JSON WebSockets using BUFFERING -> DRAINING -> LIVE handoff, bounded per-client queues, slow-client eviction (4008), heartbeats, and live Match Centre UI.',
    endpoints: 'WS /ws?matchId=<id>&since=<seq>',
    route: '/matches/demo',
  },
  {
    id: 'predictions',
    name: 'Over-Run Predictions & Leaderboard',
    tier: 'M4 · 15 pts',
    status: 'live',
    description:
      'Race-safe unique predictions (0-5, 6-10, 11+) locked before ball 1 (incl. wide/no-ball) via FOR SHARE locks, settled atomically with over_settlements (10 / 3 / 0 pts), with deterministic SQL ranking and live prediction_scored invalidation.',
    endpoints: 'POST /:id/predictions · GET /:id/predictions/me · GET /:id/leaderboard',
    route: '/matches/demo',
  },
  {
    id: 'chat',
    name: 'Realtime Fan Chat & Moderation',
    tier: 'M5 · 10 pts',
    status: 'live',
    description:
      'Match-scoped chat enforcing a 5 messages / 10s sliding window (HTTP 429 + Retry-After) and two-layer moderation rejecting abuse with HTTP 422 before persistence or broadcast.',
    endpoints: 'POST /api/matches/:id/chat · GET /api/matches/:id/chat',
    route: '/matches/demo',
  },
  {
    id: 'ai',
    name: 'Grounded AI Commentary & Ask the Match',
    tier: 'M6 · 18 pts',
    status: 'live',
    description:
      'Non-blocking async commentary queue with provider fallbacks and caching, 4-stage SQL-grounded Ask the Match Q&A with numeric verification, and G2 3-highlight innings summaries.',
    endpoints: 'POST /api/matches/:id/ask · GET /api/matches/:id/summaries',
    route: '/matches/demo',
  },
  {
    id: 'admin',
    name: 'Admin RBAC Gate & Simulator Console',
    tier: 'M1 / M3 Live',
    status: 'live',
    description:
      'GET /api/admin/status verifies fresh DB admin role server-side (401/403/200). Admin simulator controls (POST /api/matches/:id/simulate: step, start, pause, interval, reset_cycle) are live.',
    endpoints: 'GET /api/admin/status · POST /api/matches/:id/simulate',
    route: '/admin',
  },
]

export const FEATURE_PREVIEWS = {
  predictions: {
    id: 'predictions',
    title: 'Over-Run Predictions',
    tier: 'M4 · Merged on main (490ee9c)',
    description:
      'Before each over begins, authenticated fans predict total runs scored in that over (0-5, 6-10, or 11+). Predictions lock when the first delivery—legal or illegal—is persisted, and settle atomically when the over completes.',
    contract: [
      {
        method: 'POST' as const,
        path: '/api/matches/:id/predictions',
        auth: 'Bearer (fan / admin)',
        expected: '201 Created · 409 locked/duplicate/cycle · 422 invalid · 429 rate limit',
        status: 'live' as const,
        notes:
          'Body: { innings, over, bucket, cycle? } (20/60s per user_id). API allows any unstarted future over in the current live innings; UI offers open_prediction_over.',
      },
      {
        method: 'GET' as const,
        path: '/api/matches/:id/predictions/me',
        auth: 'Bearer (fan / admin)',
        expected: '200 OK',
        status: 'live' as const,
        notes: 'Additive extension returning personal summary plus pending, scored, and void predictions.',
      },
    ],
  },
  leaderboard: {
    id: 'leaderboard',
    title: 'Live Fan Leaderboard',
    tier: 'M4 · Merged on main (490ee9c)',
    description:
      'Rankings are computed deterministically from persisted scored predictions: 10 points exact bucket, 3 points adjacent bucket, 0 otherwise. Zero PII is exposed publicly.',
    contract: [
      {
        method: 'GET' as const,
        path: '/api/matches/:id/leaderboard',
        auth: 'Public',
        expected: '200 OK',
        status: 'live' as const,
        notes:
          'Optional ?cycle=&limit<=100&offset<=1000. Tie-break: points, exact hits, adjacent hits, earliest exact timestamp, user_id.',
      },
    ],
  },
  chat: {
    id: 'chat',
    title: 'Moderated Fan Chat',
    tier: 'M5 · Merged on main (6d9836d)',
    description:
      'Real-time match chat enforcing server-side rate limiting and two-layer moderation before any message is stored or broadcast.',
    contract: [
      {
        method: 'POST' as const,
        path: '/api/matches/:id/chat',
        auth: 'Bearer (fan / admin)',
        expected: '201 Created · 422 moderation block · 429 rate limit',
        status: 'live' as const,
        notes: 'Limit: 5 messages per 10 seconds sliding window. Body: { text }.',
      },
      {
        method: 'GET' as const,
        path: '/api/matches/:id/chat',
        auth: 'Public read',
        expected: '200 OK',
        status: 'live' as const,
        notes: 'Cursor-paginated visible message history (?before=&limit<=100).',
      },
      {
        method: 'WS' as const,
        path: '/ws?matchId=<id>&since=<seq>',
        auth: 'Public read',
        expected: '101 Switching Protocols',
        status: 'live' as const,
        notes: 'Broadcasts approved messages only with event type "chat".',
      },
    ],
  },
  ask: {
    id: 'ask',
    title: 'Ask the Match (SQL-Grounded AI)',
    tier: 'M6 · Live Locally (feat/ai-commentary-ask-match)',
    description:
      'Every answer retrieves verified aggregates from PostgreSQL first, constrains LLM phrasing to those facts, verifies numeric tokens, and explicitly refuses unsupported questions.',
    contract: [
      {
        method: 'POST' as const,
        path: '/api/matches/:id/ask',
        auth: 'Public / Bearer (rate-limited)',
        expected: '200 OK { answer, grounded, refused, source, sources, intent }',
        status: 'live' as const,
        notes: 'Body: { question }. Never fabricates numbers or queries external trivia.',
      },
      {
        method: 'GET' as const,
        path: '/api/matches/:id/summaries',
        auth: 'Public read',
        expected: '200 OK { summaries }',
        status: 'live' as const,
        notes: 'G2 idempotent 3-highlight grounded recaps for completed innings.',
      },
    ],
  },
} satisfies Record<
  string,
  {
    id: string
    title: string
    tier: string
    description: string
    contract: ApiContractRow[]
  }
>
