import type {
  BallsListResponse,
  MatchDetail,
  MatchSummary,
  ScoreboardDetailResponse,
  SimulateRequestPayload,
  SimulateResponse,
} from '../types/api'
import { apiRequest } from './client'

export async function fetchMatches(signal?: AbortSignal): Promise<MatchSummary[]> {
  const res = await apiRequest<{ matches: MatchSummary[] }>('/api/matches', { signal })
  return res.data.matches
}

export async function fetchMatchDetail(matchId: string, signal?: AbortSignal): Promise<MatchDetail> {
  const res = await apiRequest<MatchDetail>(`/api/matches/${encodeURIComponent(matchId)}`, {
    signal,
  })
  return res.data
}

export async function fetchMatchBalls(
  matchId: string,
  since = 0,
  limit = 200,
  signal?: AbortSignal,
): Promise<BallsListResponse> {
  const query = new URLSearchParams({ since: String(since), limit: String(limit) })
  const res = await apiRequest<BallsListResponse>(
    `/api/matches/${encodeURIComponent(matchId)}/balls?${query.toString()}`,
    { signal },
  )
  return res.data
}

export async function fetchMatchScoreboard(
  matchId: string,
  options: { cycle?: number; innings?: number; signal?: AbortSignal } = {},
): Promise<ScoreboardDetailResponse> {
  const query = new URLSearchParams()
  if (options.cycle !== undefined) query.set('cycle', String(options.cycle))
  if (options.innings !== undefined) query.set('innings', String(options.innings))
  const suffix = query.toString() ? `?${query.toString()}` : ''
  const res = await apiRequest<ScoreboardDetailResponse>(
    `/api/matches/${encodeURIComponent(matchId)}/scoreboard${suffix}`,
    { signal: options.signal },
  )
  return res.data
}

export async function simulateMatchAction(
  matchId: string,
  token: string,
  payload: SimulateRequestPayload,
): Promise<SimulateResponse> {
  const res = await apiRequest<SimulateResponse>(
    `/api/matches/${encodeURIComponent(matchId)}/simulate`,
    {
      method: 'POST',
      token,
      body: JSON.stringify(payload),
    },
  )
  return res.data
}
