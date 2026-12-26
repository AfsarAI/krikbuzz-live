import type { AskQuestionResponse, InningsSummariesListResponse } from '../types/api'
import { apiRequest } from './client'

export async function askMatchQuestion(
  matchId: string,
  question: string,
  options: { token?: string | null; signal?: AbortSignal } = {},
): Promise<AskQuestionResponse> {
  const res = await apiRequest<AskQuestionResponse>(
    `/api/matches/${encodeURIComponent(matchId)}/ask`,
    {
      method: 'POST',
      body: JSON.stringify({ question }),
      token: options.token ?? undefined,
      signal: options.signal,
    },
  )
  return res.data
}

export async function fetchMatchSummaries(
  matchId: string,
  options: { cycle?: number; signal?: AbortSignal } = {},
): Promise<InningsSummariesListResponse> {
  const params = new URLSearchParams()
  if (options.cycle !== undefined) {
    params.set('cycle', String(options.cycle))
  }
  const qs = params.toString()
  const path = `/api/matches/${encodeURIComponent(matchId)}/summaries${qs ? `?${qs}` : ''}`
  const res = await apiRequest<InningsSummariesListResponse>(path, { signal: options.signal })
  return res.data
}
