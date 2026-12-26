import { buildApiUrl } from '../config/env'
import type { ApiErrorEnvelope } from '../types/api'

export class ApiError extends Error {
  readonly status: number | null
  readonly code: string
  readonly details: unknown
  readonly retryAfterSeconds: number | null

  constructor(
    message: string,
    options: {
      status: number | null
      code: string
      details?: unknown
      retryAfterSeconds?: number | null
    },
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = options.status
    this.code = options.code
    this.details = options.details ?? null
    this.retryAfterSeconds = options.retryAfterSeconds ?? null
  }
}

export interface RequestOptions extends Omit<RequestInit, 'signal'> {
  timeoutMs?: number
  signal?: AbortSignal
  token?: string | null
}

export async function apiRequest<T>(
  path: string,
  options: RequestOptions = {},
): Promise<{ data: T; status: number; roundTripMs: number }> {
  const { timeoutMs = 8000, signal, token, headers, ...init } = options
  const controller = new AbortController()
  const timer = window.setTimeout(() => controller.abort(), timeoutMs)

  const handleExternalAbort = () => controller.abort()
  signal?.addEventListener('abort', handleExternalAbort, { once: true })

  const mergedHeaders: Record<string, string> = {
    Accept: 'application/json',
    ...(headers as Record<string, string> | undefined),
  }
  if (init.body && !mergedHeaders['Content-Type']) {
    mergedHeaders['Content-Type'] = 'application/json'
  }
  if (token) {
    mergedHeaders.Authorization = `Bearer ${token}`
  }

  const started = performance.now()
  try {
    const response = await fetch(buildApiUrl(path), {
      ...init,
      headers: mergedHeaders,
      signal: controller.signal,
    })

    const roundTripMs = Math.round(performance.now() - started)
    const contentType = response.headers.get('content-type') ?? ''
    const isJson = contentType.includes('application/json')
    const body: unknown = isJson ? await response.json() : null

    if (!response.ok) {
      const envelope = (body ?? {}) as ApiErrorEnvelope
      let message =
        envelope.error?.message ?? envelope.detail ?? `Request failed (${response.status})`
      if (
        envelope.error?.code === 'VALIDATION_ERROR' &&
        Array.isArray(envelope.error.details) &&
        envelope.error.details.length > 0
      ) {
        const first = envelope.error.details[0] as { msg?: string }
        if (typeof first.msg === 'string' && first.msg.trim()) {
          message = first.msg.replace(/^Value error,\s*/i, '')
        }
      }
      const rawRetryAfter = response.headers.get('Retry-After')
      const parsedRetryAfter = rawRetryAfter ? Number.parseInt(rawRetryAfter, 10) : NaN
      throw new ApiError(message, {
        status: response.status,
        code: envelope.error?.code ?? `HTTP_${response.status}`,
        details: envelope.error?.details ?? body,
        retryAfterSeconds: Number.isFinite(parsedRetryAfter) && parsedRetryAfter > 0
          ? parsedRetryAfter
          : null,
      })
    }

    return {
      data: body as T,
      status: response.status,
      roundTripMs,
    }
  } catch (error) {
    if (error instanceof ApiError) {
      throw error
    }
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw new ApiError('Request timed out waiting for the backend API', {
        status: null,
        code: 'TIMEOUT',
      })
    }
    throw new ApiError('Unable to reach the backend API', {
      status: null,
      code: 'NETWORK_ERROR',
    })
  } finally {
    window.clearTimeout(timer)
    signal?.removeEventListener('abort', handleExternalAbort)
  }
}
