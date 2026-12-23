import { useEffect } from 'react'
import { LogOut, RefreshCw, ShieldCheck, UserRound } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'

function formatDate(iso: string): string {
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString()
}

export function ProfilePage() {
  const { user, isLoading, sessionError, logout, refreshUser } = useAuth()
  const navigate = useNavigate()

  useEffect(() => {
    document.title = 'Profile — Krikbuzz Live'
  }, [])

  const handleLogout = () => {
    logout()
    navigate('/login', { replace: true })
  }

  if (!user) return null

  return (
    <div className="container">
      <div className="page-header">
        <div>
          <span
            className={user.role === 'admin' ? 'badge badge-live' : 'badge badge-planned'}
            style={{ marginBottom: 10 }}
          >
            <ShieldCheck size={13} aria-hidden="true" />
            Role: {user.role}
          </span>
          <h1 className="page-title">{user.name}</h1>
          <p className="page-description">{user.email}</p>
        </div>

        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <button
            id="profile-refresh-btn"
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => void refreshUser()}
            disabled={isLoading}
          >
            <RefreshCw size={14} className={isLoading ? 'spin' : undefined} aria-hidden="true" />
            Refresh session
          </button>
          <button
            id="profile-logout-btn"
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={handleLogout}
          >
            <LogOut size={14} aria-hidden="true" />
            Sign out
          </button>
        </div>
      </div>

      {sessionError && (
        <div className="section">
          <div className="alert alert-warn" role="alert">
            <span>{sessionError}</span>
          </div>
        </div>
      )}

      <section className="section diagnostics-grid">
        <article className="surface surface-padded">
          <div className="section-header" style={{ marginBottom: 14 }}>
            <h2 className="section-title" style={{ fontSize: '1.1rem' }}>
              Account Details
            </h2>
            <UserRound size={18} style={{ color: 'var(--text-muted)' }} aria-hidden="true" />
          </div>
          <dl className="kv-list">
            <dt>User ID</dt>
            <dd>{user.id}</dd>
            <dt>Email</dt>
            <dd>{user.email}</dd>
            <dt>Display Name</dt>
            <dd>{user.name}</dd>
            <dt>Server Role</dt>
            <dd>{user.role}</dd>
            <dt>Active</dt>
            <dd>{user.is_active ? 'true' : 'false'}</dd>
            <dt>Created</dt>
            <dd>{formatDate(user.created_at)}</dd>
            <dt>Updated</dt>
            <dd>{formatDate(user.updated_at)}</dd>
          </dl>
        </article>

        <article className="surface surface-padded">
          <h2 className="section-title" style={{ fontSize: '1.1rem', marginBottom: 10 }}>
            Session &amp; RBAC Security
          </h2>
          <p className="module-desc" style={{ marginBottom: 16 }}>
            Your Bearer JWT is stored in <code className="mono">localStorage</code> for cross-origin
            API compatibility and revalidated against <code className="mono">GET /api/auth/me</code>{' '}
            on reload. Password hashes are never returned by the API.
          </p>
          <p className="module-desc" style={{ marginBottom: 20 }}>
            Navigation visibility is only a UX convenience—privileged endpoints enforce{' '}
            <code className="mono">require_admin</code> against PostgreSQL on every request.
          </p>
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
            <Link id="profile-check-admin" to="/admin" className="btn btn-secondary btn-sm">
              Test /admin RBAC Gate
            </Link>
            <Link id="profile-match-centre" to="/matches/demo" className="btn btn-primary btn-sm">
              Open Match Centre
            </Link>
          </div>
        </article>
      </section>
    </div>
  )
}
