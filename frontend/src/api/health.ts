import { buildApiUrl } from '../config/env'
import type { LivenessResponse, ProbeResult, ReadinessResponse } from '../types/api'
import { apiRequest } from './client'

export async function fetchLiveness(signal?: AbortSignal): Promise<ProbeResult<LivenessResponse>> {
  const checkedAt = new Date().toISOString()
  try {
    const result = await apiRequest<LivenessResponse>('/api/health', {
      signal,
      timeoutMs: 4000,
    })
    return {
      reachable: true,
      httpStatus: result.status,
      roundTripMs: result.roundTripMs,
      checkedAt,
      data: result.data,
      errorMessage: null,
    }
  } catch (error) {
    return {
      reachable: false,
      httpStatus: null,
      roundTripMs: 0,
      checkedAt,
      data: null,
      errorMessage: error instanceof Error ? error.message : 'Unable to reach /api/health',
    }
  }
}

/**
 * Queries `/api/health/ready` while preserving structured JSON on HTTP 503
 * so the UI distinguishes an unreachable API from a live API with a down database.
 */
export async function fetchReadiness(
  signal?: AbortSignal,
): Promise<ProbeResult<ReadinessResponse>> {
  const checkedAt = new Date().toISOString()
  const controller = new AbortController()
  const timer = window.setTimeout(() => controller.abort(), 6000)
  const handleExternalAbort = () => controller.abort()
  signal?.addEventListener('abort', handleExternalAbort, { once: true })

  const started = performance.now()
  try {
    const response = await fetch(buildApiUrl('/api/health/ready'), {
      headers: { Accept: 'application/json' },
      signal: controller.signal,
    })
    const roundTripMs = Math.round(performance.now() - started)
    const contentType = response.headers.get('content-type') ?? ''
    const payload = contentType.includes('application/json')
      ? ((await response.json()) as ReadinessResponse)
      : null

    if (response.ok || (response.status === 503 && payload?.checks?.database)) {
      return {
        reachable: true,
        httpStatus: response.status,
        roundTripMs,
        checkedAt,
        data: payload,
        errorMessage:
          response.status === 503
            ? (payload?.checks.database.error ?? 'Database readiness check returned 503')
            : null,
      }
    }

    return {
      reachable: true,
      httpStatus: response.status,
      roundTripMs,
      checkedAt,
      data: null,
      errorMessage: `Unexpected status ${response.status} from /api/health/ready`,
    }
  } catch (error) {
    const roundTripMs = Math.round(performance.now() - started)
    const message =
      error instanceof DOMException && error.name === 'AbortError'
        ? 'Timed out waiting for /api/health/ready'
        : 'Unable to reach backend readiness endpoint'
    return {
      reachable: false,
      httpStatus: null,
      roundTripMs,
      checkedAt,
      data: null,
      errorMessage: message,
    }
  } finally {
    window.clearTimeout(timer)
    signal?.removeEventListener('abort', handleExternalAbort)
  }
}
