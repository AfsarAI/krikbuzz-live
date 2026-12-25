import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  AlertTriangle,
  CheckCircle2,
  Lock,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  StepForward,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { fetchAdminStatus } from '../api/auth'
import { ApiError } from '../api/client'
import { simulateMatchAction } from '../api/matches'
import { useAuth } from '../context/AuthContext'
import type { SimulateAction } from '../types/api'

export function AdminPage() {
  const { token, user, isAuthenticated, isLoading: authLoading } = useAuth()
  const [simFeedback, setSimFeedback] = useState<string | null>(null)
  const [simError, setSimError] = useState<string | null>(null)
  const [simBusy, setSimBusy] = useState<boolean>(false)
  const [speedMs, setSpeedMs] = useState<number>(3000)

  useEffect(() => {
    document.title = 'Admin Access Check — Krikbuzz Live'
  }, [])

  const adminQuery = useQuery({
    queryKey: ['admin', 'status', token],
    queryFn: ({ signal }) => fetchAdminStatus(token!, signal),
    enabled: !authLoading && Boolean(token),
    retry: false,
    staleTime: 0,
  })

  const statusData = adminQuery.data ?? null
  const queryError = adminQuery.error
  const httpStatus = queryError instanceof ApiError ? queryError.status : statusData ? 200 : null
  const errorMessage = queryError instanceof Error ? queryError.message : null

  const triggerSim = async (action: SimulateAction, interval_ms?: number) => {
    if (!token) return
    const previousSpeedMs = speedMs
    if (action === 'speed' && interval_ms !== undefined) {
      setSpeedMs(interval_ms)
    }
    setSimBusy(true)
    setSimError(null)
    setSimFeedback(null)
    try {
      const res = await simulateMatchAction('demo', token, {
        action,
        ...(interval_ms !== undefined ? { interval_ms } : {}),
      })
      setSimFeedback(
        `Action "${res.action}" succeeded · cycle=${res.cycle} inn=${res.innings} seq=${res.current_seq} · enabled=${String(res.simulator_enabled)} · ${res.simulator_interval_ms}ms`,
      )
      setSpeedMs(res.simulator_interval_ms)
      void adminQuery.refetch()
    } catch (err) {
      if (action === 'speed') {
        setSpeedMs(previousSpeedMs)
      }
      setSimError(err instanceof Error ? err.message : 'Simulator request failed.')
    } finally {
      setSimBusy(false)
    }
  }

  return (
    <div className="container">
      <div className="page-header">
        <div>
          <span className="badge badge-live" style={{ marginBottom: 10 }}>
            Server-Enforced RBAC
          </span>
          <h1 className="page-title">Admin Simulator Console</h1>
          <p className="page-description">
            Calls <code className="mono">GET /api/admin/status</code> and{' '}
            <code className="mono">POST /api/matches/demo/simulate</code> using your Bearer JWT.
            The server performs a fresh PostgreSQL role lookup—unauthenticated callers receive{' '}
            <code className="mono">401</code> and <code className="mono">fan</code> accounts receive{' '}
            <code className="mono">403</code>.
          </p>
        </div>

        {token && (
          <button
            id="admin-recheck-btn"
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => void adminQuery.refetch()}
            disabled={adminQuery.isFetching}
          >
            <RefreshCw
              size={14}
              className={adminQuery.isFetching ? 'spin' : undefined}
              aria-hidden="true"
            />
            {adminQuery.isFetching ? 'Verifying…' : 'Verify Access'}
          </button>
        )}
      </div>

      <section className="section">
        {!authLoading && !isAuthenticated && (
          <div className="surface empty-state">
            <span className="empty-icon" aria-hidden="true">
              <Lock size={22} />
            </span>
            <h2 className="empty-title">Authentication required (HTTP 401)</h2>
            <p className="empty-text">
              Sign in with an administrator account provisioned via{' '}
              <code className="mono">scripts/bootstrap_admin.py</code> to inspect this console.
            </p>
            <Link id="admin-signin-link" to="/login?next=/admin" className="btn btn-primary btn-sm">
              Sign in
            </Link>
          </div>
        )}

        {isAuthenticated && httpStatus === 403 && (
          <div id="admin-forbidden-alert" className="alert alert-error" role="alert">
            <ShieldAlert size={18} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
            <div>
              <strong>Access denied by server (HTTP 403 Forbidden).</strong>{' '}
              {(errorMessage ?? 'Administrator privileges are required').replace(/\.?$/, '.')}{' '}
              Your current account ({user?.email}) holds role{' '}
              <code className="mono">{user?.role}</code>.
            </div>
          </div>
        )}

        {isAuthenticated && errorMessage && httpStatus !== 403 && (
          <div className="alert alert-warn" role="alert">
            <AlertTriangle size={18} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
            <span>
              {httpStatus ? `HTTP ${httpStatus}: ` : ''}
              {errorMessage}
            </span>
          </div>
        )}

        {statusData && (
          <>
            <div className="alert alert-ok" role="status" style={{ marginBottom: 20 }}>
              <CheckCircle2 size={18} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
              <div>
                <strong>Administrator access verified (HTTP 200).</strong> Simulator actions hit{' '}
                <code className="mono">POST /api/matches/demo/simulate</code> behind{' '}
                <code className="mono">require_admin</code>.
              </div>
            </div>

            <div className="surface surface-padded" style={{ marginBottom: 20 }}>
              <h2 className="section-title" style={{ fontSize: '1.1rem', marginBottom: 14 }}>
                Demo Simulator Controls
              </h2>
              {simFeedback && (
                <div className="alert alert-ok" role="status" style={{ marginBottom: 14 }}>
                  <span className="mono" style={{ fontSize: '0.82rem' }}>
                    {simFeedback}
                  </span>
                </div>
              )}
              {simError && (
                <div className="alert alert-error" role="alert" style={{ marginBottom: 14 }}>
                  <span>{simError}</span>
                </div>
              )}
              <div className="sim-controls-row">
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  disabled={simBusy}
                  onClick={() => void triggerSim('step')}
                >
                  <StepForward size={14} aria-hidden="true" />
                  Step 1 Ball
                </button>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={simBusy}
                  onClick={() => void triggerSim('start')}
                >
                  <Play size={14} aria-hidden="true" />
                  Start / Resume
                </button>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={simBusy}
                  onClick={() => void triggerSim('pause')}
                >
                  <Pause size={14} aria-hidden="true" />
                  Pause
                </button>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={simBusy}
                  onClick={() => void triggerSim('reset')}
                >
                  <RotateCcw size={14} aria-hidden="true" />
                  Reset Cycle
                </button>
                <label className="sim-speed-group">
                  <span className="form-hint">Speed</span>
                  <select
                    className="form-input"
                    style={{ minHeight: 34, width: 'auto', padding: '0 8px' }}
                    value={speedMs}
                    disabled={simBusy}
                    onChange={(e) => {
                      const next = Number(e.target.value)
                      void triggerSim('speed', next)
                    }}
                  >
                    <option value={1000}>1.0s / ball</option>
                    <option value={2000}>2.0s / ball</option>
                    <option value={3000}>3.0s / ball</option>
                    <option value={5000}>5.0s / ball</option>
                  </select>
                </label>
              </div>
            </div>

            <div className="surface surface-padded">
              <h2 className="section-title" style={{ fontSize: '1.1rem', marginBottom: 14 }}>
                Server Snapshot
              </h2>
              <dl className="kv-list">
                <dt>Status</dt>
                <dd>{statusData.status}</dd>
                <dt>Admin Email</dt>
                <dd>{statusData.email}</dd>
                <dt>User ID</dt>
                <dd>{statusData.user_id}</dd>
                <dt>Verified Role</dt>
                <dd>{statusData.role}</dd>
                <dt>Environment</dt>
                <dd>{statusData.environment}</dd>
                <dt>Database</dt>
                <dd>{statusData.database_status}</dd>
                <dt>Alembic Revision</dt>
                <dd>{statusData.alembic_revision ?? 'none'}</dd>
                <dt>Simulator</dt>
                <dd>{statusData.simulator_status}</dd>
                <dt>Active WS Clients</dt>
                <dd>{statusData.ws_active_connections ?? 0}</dd>
              </dl>
            </div>
          </>
        )}
      </section>
    </div>
  )
}
