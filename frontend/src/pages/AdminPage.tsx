import { useEffect } from 'react'
import { useQuery } from '@tanstack/react-query'
import { AlertTriangle, CheckCircle2, Lock, RefreshCw, ShieldAlert } from 'lucide-react'
import { Link } from 'react-router-dom'
import { fetchAdminStatus } from '../api/auth'
import { ApiError } from '../api/client'
import { useAuth } from '../context/AuthContext'

export function AdminPage() {
  const { token, user, isAuthenticated, isLoading: authLoading } = useAuth()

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
  const errorMessage =
    queryError instanceof Error ? queryError.message : null

  return (
    <div className="container">
      <div className="page-header">
        <div>
          <span className="badge badge-planned" style={{ marginBottom: 10 }}>
            Server-Enforced RBAC
          </span>
          <h1 className="page-title">Admin Status Console</h1>
          <p className="page-description">
            Calls <code className="mono">GET /api/admin/status</code> using your Bearer JWT. The
            server performs a fresh PostgreSQL role lookup—unauthenticated callers receive{' '}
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
                <strong>Administrator access verified (HTTP 200).</strong> Simulator controls will
                mount under this same <code className="mono">require_admin</code> guard in the next
                vertical slice.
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
              </dl>
            </div>
          </>
        )}
      </section>
    </div>
  )
}
