import { useEffect } from 'react'
import { AlertTriangle, CheckCircle2, ExternalLink, RefreshCw, XCircle } from 'lucide-react'
import { backendDocsUrl, backendOpenApiUrl, backendRedocUrl, env } from '../config/env'
import { useBackendHealth } from '../hooks/useBackendHealth'

function formatTimestamp(iso: string | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleTimeString()
}

export function SystemStatusPage() {
  const { state, isFetching, liveness, readiness, refreshAll } = useBackendHealth()

  useEffect(() => {
    document.title = 'System Health — Krikbuzz Live'
  }, [])

  const db = readiness?.data?.checks.database
  const sim = readiness?.data?.checks.simulator

  return (
    <div className="container">
      <div className="page-header">
        <div>
          <h1 className="page-title">System Health &amp; Connectivity</h1>
          <p className="page-description">
            Live diagnostics querying the FastAPI liveness endpoint and PostgreSQL-backed readiness
            probe directly from the browser. Polls every 15 seconds while this tab is active.
          </p>
        </div>

        <button
          id="system-refresh-btn"
          type="button"
          className="btn btn-primary"
          onClick={() => void refreshAll()}
          disabled={isFetching}
        >
          <RefreshCw size={15} className={isFetching ? 'spin' : undefined} aria-hidden="true" />
          {isFetching ? 'Checking...' : 'Check Now'}
        </button>
      </div>

      <section className="section" aria-live="polite">
        {state === 'ok' && (
          <div className="alert alert-ok" role="status">
            <CheckCircle2 size={18} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
            <div>
              <strong>Foundation healthy.</strong> Backend API responded with exact{' '}
              <code className="mono">{'{"status":"ok"}'}</code> and PostgreSQL readiness check
              passed.
            </div>
          </div>
        )}

        {state === 'degraded' && (
          <div className="alert alert-warn" role="alert">
            <AlertTriangle size={18} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
            <div>
              <strong>API reachable, database readiness degraded.</strong>{' '}
              {readiness?.errorMessage ??
                'Verify PostgreSQL is running (make db-up) and DATABASE_URL is configured correctly.'}
            </div>
          </div>
        )}

        {state === 'offline' && (
          <div className="alert alert-error" role="alert">
            <XCircle size={18} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
            <div>
              <strong>Backend API unreachable.</strong>{' '}
              {(liveness?.errorMessage ?? 'Unable to connect').replace(/\.?$/, '.')} Start the
              backend with <code className="mono">make api-up</code> or{' '}
              <code className="mono">make backend-dev</code> and confirm{' '}
              <code className="mono">CORS_ORIGINS</code> allows this origin.
            </div>
          </div>
        )}
      </section>

      <section className="section diagnostics-grid" aria-label="Backend probe details">
        <article className="surface surface-padded">
          <div className="section-header" style={{ marginBottom: 14 }}>
            <h2 className="section-title" style={{ fontSize: '1.1rem' }}>
              GET /api/health
            </h2>
            <span
              className={
                liveness?.reachable && liveness.data?.status === 'ok'
                  ? 'badge badge-live'
                  : 'badge badge-error'
              }
            >
              {liveness?.httpStatus ? `HTTP ${liveness.httpStatus}` : 'No Response'}
            </span>
          </div>
          <dl className="kv-list">
            <dt>Contract</dt>
            <dd>{'{"status":"ok"}'}</dd>
            <dt>Client RTT</dt>
            <dd>{liveness?.reachable ? `${liveness.roundTripMs} ms` : '—'}</dd>
            <dt>Last Checked</dt>
            <dd>{formatTimestamp(liveness?.checkedAt)}</dd>
          </dl>
          <pre className="code-block">
            {liveness?.data
              ? JSON.stringify(liveness.data, null, 2)
              : liveness?.errorMessage ?? 'Waiting for response...'}
          </pre>
        </article>

        <article className="surface surface-padded">
          <div className="section-header" style={{ marginBottom: 14 }}>
            <h2 className="section-title" style={{ fontSize: '1.1rem' }}>
              GET /api/health/ready
            </h2>
            <span
              className={
                readiness?.httpStatus === 200
                  ? 'badge badge-live'
                  : readiness?.httpStatus === 503
                    ? 'badge badge-warn'
                    : 'badge badge-error'
              }
            >
              {readiness?.httpStatus ? `HTTP ${readiness.httpStatus}` : 'No Response'}
            </span>
          </div>
          <dl className="kv-list">
            <dt>Database</dt>
            <dd>
              {db?.status ?? '—'}
              {db?.latency_ms !== null && db?.latency_ms !== undefined
                ? ` (${db.latency_ms} ms)`
                : ''}
            </dd>
            <dt>Alembic Revision</dt>
            <dd>{db?.alembic_revision ?? 'none'}</dd>
            <dt>Service / Version</dt>
            <dd>
              {readiness?.data
                ? `${readiness.data.service} v${readiness.data.version}`
                : '—'}
            </dd>
            <dt>Environment</dt>
            <dd>{readiness?.data?.environment ?? '—'}</dd>
            <dt>Simulator</dt>
            <dd>{sim?.status ?? '—'}</dd>
            <dt>Last Checked</dt>
            <dd>{formatTimestamp(readiness?.checkedAt)}</dd>
          </dl>
          <pre className="code-block">
            {readiness?.data
              ? JSON.stringify(readiness.data, null, 2)
              : readiness?.errorMessage ?? 'Waiting for response...'}
          </pre>
        </article>
      </section>

      <section className="section">
        <div className="surface surface-padded">
          <div className="section-header" style={{ marginBottom: 14 }}>
            <div>
              <h2 className="section-title" style={{ fontSize: '1.1rem' }}>
                Frontend Connection Configuration
              </h2>
              <p className="section-subtitle">
                Resolved from Vite build-time environment variables.
              </p>
            </div>
            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
              <a
                id="link-swagger-docs"
                href={backendDocsUrl}
                target="_blank"
                rel="noreferrer"
                className="btn btn-secondary btn-sm"
              >
                Swagger UI
                <ExternalLink size={13} aria-hidden="true" />
              </a>
              <a
                id="link-redoc"
                href={backendRedocUrl}
                target="_blank"
                rel="noreferrer"
                className="btn btn-secondary btn-sm"
              >
                ReDoc
                <ExternalLink size={13} aria-hidden="true" />
              </a>
              <a
                id="link-openapi-json"
                href={backendOpenApiUrl}
                target="_blank"
                rel="noreferrer"
                className="btn btn-secondary btn-sm"
              >
                OpenAPI JSON
                <ExternalLink size={13} aria-hidden="true" />
              </a>
            </div>
          </div>

          <dl className="kv-list">
            <dt>VITE_API_BASE_URL</dt>
            <dd>{env.apiBaseUrl || '(empty — using Vite dev proxy / same-origin)'}</dd>
            <dt>VITE_WS_BASE_URL</dt>
            <dd>{env.wsBaseUrl || '(not configured yet)'}</dd>
            <dt>Transport Mode</dt>
            <dd>{env.usesProxy ? 'Same-origin / proxy' : 'Direct cross-origin'}</dd>
            <dt>Vite Mode</dt>
            <dd>{env.mode}</dd>
          </dl>
        </div>
      </section>
    </div>
  )
}
