import type { ChatHistoryResponse, ChatMessageCreateResponse } from '../types/api'
import { apiRequest } from './client'

export async function fetchChatMessages(
  matchId: string,
  options: { before?: string | null; limit?: number; signal?: AbortSignal } = {},
): Promise<ChatHistoryResponse> {
  const query = new URLSearchParams()
  if (options.before) query.set('before', options.before)
  if (options.limit !== undefined) query.set('limit', String(options.limit))
  const suffix = query.toString() ? `?${query.toString()}` : ''
  const res = await apiRequest<ChatHistoryResponse>(
    `/api/matches/${encodeURIComponent(matchId)}/chat${suffix}`,
    { signal: options.signal },
  )
  return res.data
}

export async function postChatMessage(
  matchId: string,
  token: string,
  text: string,
): Promise<ChatMessageCreateResponse> {
  const res = await apiRequest<ChatMessageCreateResponse>(
    `/api/matches/${encodeURIComponent(matchId)}/chat`,
    {
      method: 'POST',
      token,
      body: JSON.stringify({ text }),
    },
  )
  return res.data
}
