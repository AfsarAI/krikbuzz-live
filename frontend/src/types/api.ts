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
  simulator_status: 'not_configured'
}
