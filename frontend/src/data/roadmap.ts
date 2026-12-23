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
    status: 'planned',
    description:
      'Argon2id password hashing, pinned HS256 JWT bearer tokens, public signup hardcoded to fan role, and server-side admin verification.',
    endpoints: 'POST /api/auth/signup · /login · GET /me',
    route: '/auth',
  },
  {
    id: 'live-feed',
    name: 'Deterministic Scoring & Demo Simulator',
    tier: 'M2 · 12 pts',
    status: 'planned',
    description:
      'Monotonic per-match sequence counter under PostgreSQL row locks, legal-ball over math (X.Y), running score snapshots, and looping demo T10 simulator.',
    endpoints: 'GET /api/matches · /:id/balls · POST /simulate',
    route: '/matches/demo',
  },
  {
    id: 'realtime',
    name: 'WebSocket Hub & Gap-Free Replay',
    tier: 'M3 · 20 pts',
    status: 'planned',
    description:
      'Native raw JSON WebSockets using BUFFERING -> DRAINING -> LIVE handoff so reconnecting clients receive every missed delivery in order.',
    endpoints: 'WS /ws?matchId=<id>&since=<seq>',
    route: '/matches/demo',
  },
  {
    id: 'predictions',
    name: 'Over-Run Predictions & Leaderboard',
    tier: 'M4 · 15 pts',
    status: 'planned',
    description:
      'Race-safe unique predictions (0-5, 6-10, 11+) locked before ball 1 of an over, settled atomically (10 / 3 / 0 pts), with deterministic SQL ranking.',
    endpoints: 'POST /:id/predictions · GET /:id/leaderboard',
    route: '/predictions',
  },
  {
    id: 'chat',
    name: 'Realtime Fan Chat & Moderation',
    tier: 'M5 · 10 pts',
    status: 'planned',
    description:
      'Match-scoped chat enforcing a 5 messages / 10s sliding window (HTTP 429) and two-layer moderation rejecting abuse with HTTP 422 before broadcast.',
    endpoints: 'POST /api/matches/:id/chat',
    route: '/chat',
  },
  {
    id: 'ai',
    name: 'Grounded AI Commentary & Ask the Match',
    tier: 'M6 · 18 pts',
    status: 'planned',
    description:
      'Non-blocking async commentary queue with provider fallbacks and caching, plus 4-stage SQL-grounded Q&A that refuses unsupported queries.',
    endpoints: 'POST /api/matches/:id/ask',
    route: '/ask',
  },
  {
    id: 'admin',
    name: 'Admin Simulator Console',
    tier: 'M1 / M2 Ops',
    status: 'planned',
    description:
      'Server-guarded admin controls to step, pause, resume, adjust cadence, or roll over match cycles with live operational telemetry.',
    endpoints: 'POST /api/matches/:id/simulate (admin only)',
    route: '/admin',
  },
]

export const FEATURE_PREVIEWS = {
  predictions: {
    id: 'predictions',
    title: 'Over-Run Predictions',
    tier: 'M4 · Planned Next Slice',
    description:
      'Before each over begins, authenticated fans predict total runs scored in that over (0-5, 6-10, or 11+). Predictions lock when the first delivery—legal or illegal—is persisted.',
    contract: [
      {
        method: 'POST' as const,
        path: '/api/matches/:id/predictions',
        auth: 'Bearer (fan / admin)',
        expected: '201 Created · 409 locked/duplicate · 422 invalid bucket',
        status: 'planned' as const,
        notes: 'Body: { innings, over, bucket } where bucket is "0-5", "6-10", or "11+".',
      },
      {
        method: 'GET' as const,
        path: '/api/matches/:id/predictions/me',
        auth: 'Bearer (fan / admin)',
        expected: '200 OK',
        status: 'planned' as const,
        notes: 'Additive extension for viewing personal pending and settled predictions.',
      },
    ],
  },
  leaderboard: {
    id: 'leaderboard',
    title: 'Live Fan Leaderboard',
    tier: 'M4 · Planned Next Slice',
    description:
      'Rankings are computed deterministically from persisted scored predictions: 10 points exact bucket, 3 points adjacent bucket, 0 otherwise.',
    contract: [
      {
        method: 'GET' as const,
        path: '/api/matches/:id/leaderboard',
        auth: 'Public',
        expected: '200 OK',
        status: 'planned' as const,
        notes: 'Tie-break order: total points, exact hits, adjacent hits, earliest exact timestamp.',
      },
    ],
  },
  chat: {
    id: 'chat',
    title: 'Moderated Fan Chat',
    tier: 'M5 · Planned Next Slice',
    description:
      'Real-time match chat enforcing server-side rate limiting and two-layer moderation before any message is stored or broadcast.',
    contract: [
      {
        method: 'POST' as const,
        path: '/api/matches/:id/chat',
        auth: 'Bearer (fan / admin)',
        expected: '201 Created · 422 moderation block · 429 rate limit',
        status: 'planned' as const,
        notes: 'Limit: 5 messages per 10 seconds sliding window. Body: { text }.',
      },
      {
        method: 'WS' as const,
        path: '/ws?matchId=<id>&since=<seq>',
        auth: 'Public read',
        expected: '101 Switching Protocols',
        status: 'planned' as const,
        notes: 'Broadcasts approved messages only with event type "chat".',
      },
    ],
  },
  ask: {
    id: 'ask',
    title: 'Ask the Match (SQL-Grounded AI)',
    tier: 'M6(b) · Planned Next Slice',
    description:
      'Every answer retrieves verified aggregates from PostgreSQL first, constrains LLM phrasing to those facts, verifies numeric tokens, and explicitly refuses unsupported questions.',
    contract: [
      {
        method: 'POST' as const,
        path: '/api/matches/:id/ask',
        auth: 'Public / Bearer (rate-limited)',
        expected: '200 OK { answer, ... }',
        status: 'planned' as const,
        notes: 'Body: { question }. Never fabricates numbers or queries external trivia.',
      },
    ],
  },
  auth: {
    id: 'auth',
    title: 'Fan & Admin Authentication',
    tier: 'M1 · Planned Next Slice',
    description:
      'Account signup and login using Argon2id password hashing and signed HS256 JWT bearer tokens. Roles are strictly enforced on the server.',
    contract: [
      {
        method: 'POST' as const,
        path: '/api/auth/signup',
        auth: 'Public',
        expected: '201 Created { token, user } · 409 duplicate email',
        status: 'planned' as const,
        notes: 'Body: { email, password, name }. Always assigns role="fan".',
      },
      {
        method: 'POST' as const,
        path: '/api/auth/login',
        auth: 'Public',
        expected: '200 OK { token, user } · 401 invalid credentials',
        status: 'planned' as const,
        notes: 'Body: { email, password }. Constant-time dummy verify mitigates user enumeration.',
      },
    ],
  },
  admin: {
    id: 'admin',
    title: 'Admin Simulator Console',
    tier: 'M1 / M2 · Planned Next Slice',
    description:
      'Privileged control surface for the always-live demo match simulator. Hiding UI controls is never security—the backend enforces require_admin with a fresh database role lookup.',
    contract: [
      {
        method: 'POST' as const,
        path: '/api/matches/:id/simulate',
        auth: 'Bearer (admin only)',
        expected: '200 OK · 401 unauthenticated · 403 fan forbidden',
        status: 'planned' as const,
        notes: 'Supports step, start, pause, set_interval, and cycle rollover actions.',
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
