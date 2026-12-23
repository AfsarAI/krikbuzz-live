import { useEffect } from 'react'
import { ArrowLeft, Layers } from 'lucide-react'
import { Link } from 'react-router-dom'
import { FEATURE_PREVIEWS } from '../data/roadmap'

export type FeaturePreviewKey = keyof typeof FEATURE_PREVIEWS

interface FeaturePreviewPageProps {
  featureKey: FeaturePreviewKey
}

export function FeaturePreviewPage({ featureKey }: FeaturePreviewPageProps) {
  const feature = FEATURE_PREVIEWS[featureKey]

  useEffect(() => {
    document.title = `${feature.title} — Krikbuzz Live`
  }, [feature.title])

  return (
    <div className="container">
      <div className="page-header">
        <div>
          <span className="badge badge-planned" style={{ marginBottom: 10 }}>
            {feature.tier}
          </span>
          <h1 className="page-title">{feature.title}</h1>
          <p className="page-description">{feature.description}</p>
        </div>
        <Link id={`back-home-${feature.id}`} to="/" className="btn btn-secondary btn-sm">
          <ArrowLeft size={14} aria-hidden="true" />
          Overview
        </Link>
      </div>

      <section className="section">
        <div className="surface" style={{ overflow: 'hidden' }}>
          <div className="surface-padded" style={{ borderBottom: '1px solid var(--border-subtle)' }}>
            <h2 className="section-title" style={{ fontSize: '1.1rem' }}>
              Target API Contract
            </h2>
            <p className="section-subtitle">
              Documented from <code className="mono">initial-doc/PROBLEM_STATEMENT.md</code>. Not
              implemented in this foundation milestone.
            </p>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Method</th>
                  <th scope="col">Endpoint</th>
                  <th scope="col">Auth</th>
                  <th scope="col">Expected Status</th>
                  <th scope="col">Notes</th>
                </tr>
              </thead>
              <tbody>
                {feature.contract.map((row) => (
                  <tr key={`${row.method}-${row.path}`}>
                    <td>
                      <span className="method-badge">{row.method}</span>
                    </td>
                    <td className="mono">{row.path}</td>
                    <td>{row.auth}</td>
                    <td className="mono" style={{ fontSize: '0.8rem' }}>
                      {row.expected}
                    </td>
                    <td style={{ color: 'var(--text-secondary)' }}>{row.notes}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <section className="section">
        <div className="surface empty-state">
          <span className="empty-icon" aria-hidden="true">
            <Layers size={20} />
          </span>
          <h2 className="empty-title">Ready for next vertical slice</h2>
          <p className="empty-text">
            No mock interactions or simulated responses are rendered here. Once the backend module
            is wired, this route will connect directly through the shared typed API client.
          </p>
          <Link id={`check-system-${feature.id}`} to="/system" className="btn btn-primary btn-sm">
            Verify Live Backend Connection
          </Link>
        </div>
      </section>
    </div>
  )
}
