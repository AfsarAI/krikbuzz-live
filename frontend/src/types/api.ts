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
