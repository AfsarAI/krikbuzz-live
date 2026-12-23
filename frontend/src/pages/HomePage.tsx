import { useEffect } from 'react'
import { ArrowRight, RefreshCw } from 'lucide-react'
import { Link } from 'react-router-dom'
import stadiumHero from '../assets/stadium-hero.jpg'
import { MODULE_ROADMAP } from '../data/roadmap'
import { useBackendHealth } from '../hooks/useBackendHealth'

export function HomePage() {
  const { state, isFetching, liveness, readiness, refreshAll } = useBackendHealth()

  useEffect(() => {
    document.title = 'Krikbuzz Live — Cricket Match Centre'
  }, [])

  const dbCheck = readiness?.data?.checks.database
  const simCheck = readiness?.data?.checks.simulator

  let apiBadgeClass = 'badge badge-planned'
  let apiLabel = 'Checking...'
  if (state === 'ok' || state === 'degraded') {
    apiBadgeClass = 'badge badge-live'
    apiLabel = liveness?.data?.status === 'ok' ? 'ok' : 'reachable'
  } else if (state === 'offline') {
    apiBadgeClass = 'badge badge-error'
    apiLabel = 'unreachable'
  }

  let dbBadgeClass = 'badge badge-planned'
  let dbLabel = 'Checking...'
  if (state === 'offline') {
    dbBadgeClass = 'badge badge-planned'
    dbLabel = 'unknown'
  } else if (dbCheck?.status === 'ok') {
    dbBadgeClass = 'badge badge-live'
    dbLabel =
      dbCheck.latency_ms !== null ? `connected (${dbCheck.latency_ms}ms)` : 'connected'
  } else if (readiness && !readiness.data) {
    dbBadgeClass = 'badge badge-warn'
    dbLabel = 'degraded'
  } else if (dbCheck?.status === 'error') {
    dbBadgeClass = 'badge badge-error'
    dbLabel = 'disconnected'
  }

  return (
    <>
      <section className="hero" aria-labelledby="hero-heading">
        <img
          src={stadiumHero}
          alt="Floodlit night cricket stadium looking down the turf pitch"
          className="hero-bg"
        />
        <div className="hero-scrim" aria-hidden="true" />
        <div className="container hero-content">
          <span className="hero-kicker">India AI Open · Round 2 Foundation</span>
          <h1 id="hero-heading" className="hero-title">
            Every Ball. Every Fan. In Real Time.
          </h1>
          <p className="hero-subtitle">
            Krikbuzz Live is a mobile-first cricket match centre engineered for deterministic
            scoring, gap-free WebSocket replay, fan engagement, and SQL-grounded AI. This shell
            wires the React frontend, FastAPI backend, and PostgreSQL persistence foundation.
          </p>
          <div className="hero-actions">
            <Link id="hero-open-match" to="/matches/demo" className="btn btn-primary">
              Open Match Centre
              <ArrowRight size={16} aria-hidden="true" />
            </Link>
            <Link id="hero-system-health" to="/system" className="btn btn-secondary">
              Inspect System Health
            </Link>
          </div>
        </div>
      </section>

      <section className="connectivity-strip" aria-label="Live backend connectivity summary">
        <div className="container connectivity-grid">
          <div className="metric-item">
            <span className="metric-label">GET /api/health</span>
            <span className="metric-value">
              <span className={apiBadgeClass}>{apiLabel}</span>
            </span>
          </div>

          <div className="metric-item">
            <span className="metric-label">PostgreSQL Ready</span>
            <span className="metric-value">
              <span className={dbBadgeClass}>{dbLabel}</span>
            </span>
          </div>

          <div className="metric-item">
            <span className="metric-label">Alembic Revision</span>
            <span className="metric-value">
              {dbCheck?.alembic_revision ?? '—'}
            </span>
          </div>

          <div className="metric-item">
            <span className="metric-label">Demo Simulator</span>
            <span className="metric-value">
              {simCheck?.status === 'not_configured' ? 'not_configured' : simCheck?.status ?? '—'}
            </span>
          </div>

          <div>
            <button
              id="strip-refresh-health"
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => void refreshAll()}
              disabled={isFetching}
            >
              <RefreshCw size={14} className={isFetching ? 'spin' : undefined} aria-hidden="true" />
              {isFetching ? 'Checking' : 'Refresh'}
            </button>
          </div>
        </div>
      </section>

      <section className="container section" aria-labelledby="roadmap-heading">
        <div className="section-header">
          <div>
            <h2 id="roadmap-heading" className="section-title">
              Application Modules &amp; Honest Status
            </h2>
            <p className="section-subtitle">
              Only verified foundation endpoints are marked Live. Remaining vertical slices are
              intentionally unimplemented until their backend logic is built and tested.
            </p>
          </div>
          <Link id="view-full-diagnostics" to="/system" className="module-link">
            Live diagnostics
            <ArrowRight size={14} aria-hidden="true" />
          </Link>
        </div>

        <div className="module-list">
          {MODULE_ROADMAP.map((item) => (
            <article key={item.id} className="module-row">
              <div>
                <div className="module-row-top">
                  <h3 className="module-name">{item.name}</h3>
                  <span
                    className={item.status === 'live' ? 'badge badge-live' : 'badge badge-planned'}
                  >
                    {item.status === 'live' ? 'Live' : 'Planned'}
                  </span>
                </div>
                <p className="module-desc" style={{ marginTop: 8 }}>
                  {item.description}
                </p>
              </div>
              <div className="module-meta">
                <span>
                  {item.tier} · {item.endpoints}
                </span>
                <Link to={item.route} className="module-link">
                  {item.status === 'live' ? 'View' : 'Spec'}
                  <ArrowRight size={13} aria-hidden="true" />
                </Link>
              </div>
            </article>
          ))}
        </div>
      </section>
    </>
  )
}
