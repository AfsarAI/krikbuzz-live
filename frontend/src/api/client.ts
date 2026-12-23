import { buildApiUrl } from '../config/env'
import type { ApiErrorEnvelope } from '../types/api'

export class ApiError extends Error {
  readonly status: number | null
  readonly code: string
  readonly details: unknown

  constructor(
    message: string,
    options: { status: number | null; code: string; details?: unknown },
  ) {
    super(message)
    this.name = 'ApiError'
    this.status = options.status
    this.code = options.code
    this.details = options.details ?? null
  }
}

export interface RequestOptions extends Omit<RequestInit, 'signal'> {
  timeoutMs?: number
  signal?: AbortSignal
}

export async function apiRequest<T>(
  path: string,
  options: RequestOptions = {},
): Promise<{ data: T; status: number; roundTripMs: number }> {
  const { timeoutMs = 6000, signal, headers, ...init } = options
  const controller = new AbortController()
  const timer = window.setTimeout(() => controller.abort(), timeoutMs)

  const handleExternalAbort = () => controller.abort()
  signal?.addEventListener('abort', handleExternalAbort, { once: true })

  const started = performance.now()
  try {
    const response = await fetch(buildApiUrl(path), {
      ...init,
      headers: {
        Accept: 'application/json',
        ...headers,
      },
      signal: controller.signal,
    })

    const roundTripMs = Math.round(performance.now() - started)
    const contentType = response.headers.get('content-type') ?? ''
    const isJson = contentType.includes('application/json')
    const body: unknown = isJson ? await response.json() : null

    if (!response.ok) {
      const envelope = (body ?? {}) as ApiErrorEnvelope
      throw new ApiError(
        envelope.error?.message ?? envelope.detail ?? `Request failed (${response.status})`,
        {
          status: response.status,
          code: envelope.error?.code ?? `HTTP_${response.status}`,
          details: envelope.error?.details ?? body,
        },
      )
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
