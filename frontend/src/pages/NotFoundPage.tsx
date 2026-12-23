import { useEffect } from 'react'
import { Compass } from 'lucide-react'
import { Link } from 'react-router-dom'

export function NotFoundPage() {
  useEffect(() => {
    document.title = 'Page Not Found — Krikbuzz Live'
  }, [])

  return (
    <div className="container section">
      <div className="surface empty-state">
        <span className="empty-icon" aria-hidden="true">
          <Compass size={22} />
        </span>
        <h1 className="empty-title">Page not found</h1>
        <p className="empty-text">
          The route you requested does not exist in this Krikbuzz Live foundation build.
        </p>
        <Link id="not-found-home" to="/" className="btn btn-primary btn-sm">
          Back to Match Centre Home
        </Link>
      </div>
    </div>
  )
}
