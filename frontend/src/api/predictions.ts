import type {
  LeaderboardResponse,
  MyPredictionsResponse,
  PredictionCreatePayload,
  PredictionResponse,
  PredictionStatus,
} from '../types/api'
import { apiRequest } from './client'

export interface FetchMyPredictionsOptions {
  cycle?: number
  innings?: number
  status?: PredictionStatus
  limit?: number
  signal?: AbortSignal
}

export interface FetchLeaderboardOptions {
  cycle?: number
  limit?: number
  offset?: number
  signal?: AbortSignal
}

export async function submitPrediction(
  matchId: string,
  token: string,
  payload: PredictionCreatePayload,
): Promise<PredictionResponse> {
  const res = await apiRequest<PredictionResponse>(
    `/api/matches/${encodeURIComponent(matchId)}/predictions`,
    {
      method: 'POST',
      token,
      body: JSON.stringify(payload),
    },
  )
  return res.data
}

export async function fetchMyPredictions(
  matchId: string,
  token: string,
  options: FetchMyPredictionsOptions = {},
): Promise<MyPredictionsResponse> {
  const query = new URLSearchParams()
  if (options.cycle !== undefined) query.set('cycle', String(options.cycle))
  if (options.innings !== undefined) query.set('innings', String(options.innings))
  if (options.status !== undefined) query.set('status', options.status)
  if (options.limit !== undefined) query.set('limit', String(options.limit))
  const suffix = query.toString() ? `?${query.toString()}` : ''
  const res = await apiRequest<MyPredictionsResponse>(
    `/api/matches/${encodeURIComponent(matchId)}/predictions/me${suffix}`,
    {
      token,
      signal: options.signal,
    },
  )
  return res.data
}

export async function fetchLeaderboard(
  matchId: string,
  options: FetchLeaderboardOptions = {},
): Promise<LeaderboardResponse> {
  const query = new URLSearchParams()
  if (options.cycle !== undefined) query.set('cycle', String(options.cycle))
  if (options.limit !== undefined) query.set('limit', String(options.limit))
  if (options.offset !== undefined) query.set('offset', String(options.offset))
  const suffix = query.toString() ? `?${query.toString()}` : ''
  const res = await apiRequest<LeaderboardResponse>(
    `/api/matches/${encodeURIComponent(matchId)}/leaderboard${suffix}`,
    { signal: options.signal },
  )
  return res.data
}
