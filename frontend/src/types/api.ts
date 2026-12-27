export interface LivenessResponse {
  status: 'ok'
}

export interface DatabaseCheck {
  status: 'ok' | 'error'
  latency_ms: number | null
  alembic_revision: string | null
  error: string | null
}

export interface ModuleCheck {
  status: 'ok' | 'not_configured' | 'error'
  detail?: string | null
}

export interface ReadinessResponse {
  status: 'ok' | 'degraded'
  service: string
  version: string
  environment: string
  checks: {
    database: DatabaseCheck
    simulator: ModuleCheck
  }
}

export interface ApiErrorEnvelope {
  detail?: string
  error?: {
    code: string
    message: string
    details?: unknown
  }
}

export interface ProbeResult<T> {
  reachable: boolean
  httpStatus: number | null
  roundTripMs: number
  checkedAt: string
  data: T | null
  errorMessage: string | null
}

export type UserRole = 'fan' | 'admin'

export interface UserPublic {
  id: string
  email: string
  name: string
  role: UserRole
  is_active: boolean
  created_at: string
  updated_at: string
}

export interface AuthResponse {
  token: string
  user: UserPublic
}

export interface SignupPayload {
  email: string
  password: string
  name: string
}

export interface LoginPayload {
  email: string
  password: string
}

export interface AdminStatusResponse {
  status: 'ok' | 'degraded'
  user_id: string
  email: string
  role: 'admin'
  environment: string
  database_status: 'ok' | 'error'
  alembic_revision: string | null
  simulator_status: string
  ws_active_connections?: number
}

export interface MatchScoreboardSummary {
  batting_team: string
  bowling_team: string
  runs: number
  wickets: number
  legal_balls: number
  overs: string
  run_rate: number
  target_runs: number | null
  required_run_rate: number | null
}

export interface InningsOverview {
  id: string
  cycle: number
  innings: number
  batting_team: string
  bowling_team: string
  target_runs: number | null
  runs: number
  wickets: number
  legal_balls: number
  overs: string
  run_rate: number
  status: 'live' | 'completed'
  started_at: string
  ended_at: string | null
}

export interface MatchSummary {
  id: string
  title: string
  team_a: string
  team_b: string
  status: 'scheduled' | 'live' | 'innings_break' | 'completed'
  is_demo: boolean
  overs_per_innings: number
  current_cycle: number
  current_innings: number
  current_seq: number
  open_prediction_over: number | null
  scoreboard: MatchScoreboardSummary | null
  last_ball_at: string | null
}

export interface MatchDetail extends MatchSummary {
  innings_list: InningsOverview[]
}

export interface BallScoreSnapshot {
  runs: number
  wickets: number
  legal_balls: number
  overs: string
  run_rate: number
  target_runs?: number | null
  required_run_rate?: number | null
}

export interface BallEvent {
  type?: 'ball'
  id?: string
  match_id: string
  cycle: number
  innings: number
  seq: number
  over: number
  delivery_in_over: number
  legal_ball_number: number | null
  overs_display: string
  batter: string
  non_striker: string
  bowler: string
  batter_runs: number
  extra_runs: number
  extras_type: 'none' | 'wide' | 'no_ball' | 'bye' | 'leg_bye' | 'penalty' | string
  total_runs: number
  is_legal: boolean
  is_wicket: boolean
  wicket_type: string | null
  dismissed_batter: string | null
  fielder: string | null
  score: BallScoreSnapshot
  commentary: string | null
  commentary_status: string
  commentary_source?: string | null
  replayed?: boolean
  bowled_at: string
}

export interface BallsListResponse {
  balls: BallEvent[]
  has_more: boolean
  latest_seq: number
  earliest_available_seq: number | null
  history_truncated: boolean
}

export interface ExtrasBreakdown {
  total: number
  wides: number
  no_balls: number
  byes: number
  leg_byes: number
  penalties: number
}

export interface BatterStats {
  batter: string
  runs: number
  balls_faced: number
  fours: number
  sixes: number
  strike_rate: number
  is_out: boolean
  dismissal_type: string | null
}

export interface BowlerStats {
  bowler: string
  legal_balls: number
  overs: string
  maidens: number
  runs_conceded: number
  wickets: number
  wides: number
  no_balls: number
  economy: number
}

export interface OverSummary {
  over: number
  runs: number
  batter_runs: number
  extra_runs: number
  wickets: number
  legal_balls: number
  deliveries: number
  is_complete: boolean
  is_maiden: boolean
}

export interface FallOfWicket {
  wicket_number: number
  runs: number
  overs: string
  batter: string
  wicket_type: string
  seq: number
}

export interface PartnershipStats {
  wicket_number: number
  batter_1: string
  batter_2: string
  runs: number
  balls: number
  batter_1_runs: number
  batter_2_runs: number
  extras: number
  is_active: boolean
}

export interface ScoreboardDetailResponse {
  match_id: string
  cycle: number
  innings: number
  batting_team: string
  bowling_team: string
  status: string
  runs: number
  wickets: number
  legal_balls: number
  overs: string
  run_rate: number
  target_runs: number | null
  required_run_rate: number | null
  extras: ExtrasBreakdown
  batters: BatterStats[]
  bowlers: BowlerStats[]
  overs_summary: OverSummary[]
  fall_of_wickets: FallOfWicket[]
  innings_overview: InningsOverview[]
  partnerships?: PartnershipStats[]
  current_partnership?: PartnershipStats | null
  current_striker?: string | null
  current_non_striker?: string | null
  current_bowler?: string | null
  yet_to_bat?: string[]
}

export type SimulateAction = 'step' | 'start' | 'pause' | 'resume' | 'speed' | 'reset'

export interface SimulateRequestPayload {
  action: SimulateAction
  interval_ms?: number
}

export interface SimulateResponse {
  match_id: string
  action: string
  simulator_enabled: boolean
  simulator_interval_ms: number
  status: string
  cycle: number
  innings: number
  current_seq: number
  ball: BallEvent | null
}

export type PredictionBucket = '0-5' | '6-10' | '11+'

export type PredictionStatus = 'pending' | 'scored' | 'void'

export interface Prediction {
  id: string
  match_id: string
  cycle: number
  innings: number
  over: number
  bucket: PredictionBucket
  status: PredictionStatus
  actual_runs: number | null
  points_awarded: number | null
  created_at: string
  scored_at: string | null
}

export interface PredictionCreatePayload {
  innings: number
  over: number
  bucket: PredictionBucket
  cycle?: number
}

export interface PredictionResponse {
  prediction: Prediction
}

export interface PredictionSummary {
  total_points: number
  exact_hits: number
  adjacent_hits: number
  predictions_scored: number
  predictions_pending: number
  predictions_void: number
}

export interface MyPredictionsResponse {
  match_id: string
  summary: PredictionSummary
  predictions: Prediction[]
}

export interface LeaderboardEntry {
  rank: number
  user_id: string
  name: string
  points: number
  exact_hits: number
  adjacent_hits: number
  predictions_scored: number
}

export interface LeaderboardResponse {
  match_id: string
  scope: 'cumulative' | 'cycle'
  cycle: number | null
  total_ranked: number
  limit: number
  offset: number
  leaderboard: LeaderboardEntry[]
}

export interface PredictionScoredEvent {
  type: 'prediction_scored'
  match_id: string
  cycle: number
  innings: number
  over: number
  actual_runs: number
  winning_bucket: PredictionBucket
  settlement_reason: 'over_completed' | 'innings_completed' | string
  predictions_scored: number
  settled_at_seq: number
  settled_at: string
}

export type ChatModerationStatus = 'approved' | 'rule_passed'

export interface ChatMessage {
  id: string
  match_id: string
  user_id: string | null
  name: string
  text: string
  moderation_status: ChatModerationStatus
  created_at: string
}

export interface ChatMessageCreateResponse {
  message: ChatMessage
}

export interface ChatHistoryResponse {
  messages: ChatMessage[]
  next_cursor: string | null
  has_more: boolean
}

export interface ChatWsEvent {
  type: 'chat'
  match_id: string
  message: ChatMessage
}

export interface CommentaryWsEvent {
  type: 'commentary'
  match_id: string
  cycle: number
  innings: number
  seq: number
  commentary: string
  commentary_status: string
  commentary_source: 'llm' | 'cached_llm' | 'template_fallback' | string
}

export interface InningsSummaryHighlight {
  text: string
  evidence_seq: number[]
}

export interface InningsSummary {
  id: string
  innings_id: string
  match_id: string
  cycle: number
  innings: number
  highlights: InningsSummaryHighlight[]
  source: 'llm' | 'template_fallback'
  model_used: string | null
  created_at?: string
}

export interface InningsSummariesListResponse {
  match_id: string
  cycle: number
  summaries: InningsSummary[]
}

export interface InningsSummaryWsEvent extends InningsSummary {
  type: 'innings_summary'
}

export interface AskQuestionResponse {
  answer: string
  grounded: boolean
  refused: boolean
  source: 'llm' | 'template_fallback' | 'policy_refusal'
  sources: string[]
  intent: string
}

export type WsServerEvent =
  | (BallEvent & { type: 'ball' })
  | PredictionScoredEvent
  | ChatWsEvent
  | CommentaryWsEvent
  | InningsSummaryWsEvent
  | { type: 'replay_complete'; replayed_through_seq: number; history_truncated: boolean }
  | { type: 'cycle_started'; match_id: string; cycle: number; innings: number; seq: number }
  | { type: 'ping'; ts: string }
  | { type: 'pong'; ts: string }
  | { type: 'error'; code: string; message: string }
