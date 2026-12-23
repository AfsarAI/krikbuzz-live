import { Link } from 'react-router-dom'
import { useBackendHealth } from '../hooks/useBackendHealth'

export function StatusPill() {
  const { state, readiness } = useBackendHealth()

  let className = 'status-pill status-pill-loading'
  let label = 'Checking API'
  let shortLabel = 'API'

  if (state === 'ok') {
    className = 'status-pill status-pill-ok'
    const ms = readiness?.roundTripMs
    label = ms !== undefined ? `API · DB OK (${ms}ms)` : 'API · DB OK'
    shortLabel = 'OK'
  } else if (state === 'degraded') {
    className = 'status-pill status-pill-degraded'
    label = 'API Up · DB Issue'
    shortLabel = 'DB'
  } else if (state === 'offline') {
    className = 'status-pill status-pill-error'
    label = 'API Unreachable'
    shortLabel = 'OFF'
  }

  return (
    <Link
      id="header-health-pill"
      to="/system"
      className={className}
      aria-label={`Backend status: ${label}. View system diagnostics.`}
      aria-live="polite"
    >
      <span className="status-dot" aria-hidden="true" />
      <span className="status-pill-text-desktop">{label}</span>
      <span className="status-pill-text-mobile" aria-hidden="true">
        {shortLabel}
      </span>
    </Link>
  )
}
