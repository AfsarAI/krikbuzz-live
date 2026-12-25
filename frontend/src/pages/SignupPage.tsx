import { useEffect, useState, type FormEvent } from 'react'
import { AlertCircle, Eye, EyeOff, UserPlus } from 'lucide-react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { sanitizeNextPath } from '../lib/navigation'

export function SignupPage() {
  const { signup, isAuthenticated, isLoading: authLoading } = useAuth()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const nextPath = sanitizeNextPath(searchParams.get('next'))

  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    document.title = 'Create Account — Krikbuzz Live'
  }, [])

  useEffect(() => {
    if (!authLoading && isAuthenticated) {
      navigate(nextPath, { replace: true })
    }
  }, [authLoading, isAuthenticated, navigate, nextPath])

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError(null)

    const trimmedName = name.trim()
    const trimmedEmail = email.trim()

    if (!trimmedName) {
      setError('Please enter your display name.')
      return
    }
    if (!trimmedEmail || !trimmedEmail.includes('@')) {
      setError('Please enter a valid email address.')
      return
    }
    if (password.length < 8 || !password.trim()) {
      setError('Password must be at least 8 characters and not blank.')
      return
    }
    if (password.trim().toLowerCase() === trimmedEmail.toLowerCase()) {
      setError('Password must not match your email address.')
      return
    }

    setSubmitting(true)
    try {
      await signup({ name: trimmedName, email: trimmedEmail, password })
      navigate(nextPath, { replace: true })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to create your account right now.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="container auth-page">
      <div className="surface auth-card">
        <div className="auth-card-header">
          <span className="hero-kicker" style={{ marginBottom: 8 }}>
            Fan Registration
          </span>
          <h1 className="page-title" style={{ fontSize: '1.75rem' }}>
            Create account
          </h1>
          <p className="page-description" style={{ marginTop: 6 }}>
            Public signups always receive the <code className="mono">fan</code> role. Roles are
            enforced strictly on the server.
          </p>
        </div>

        {error && (
          <div id="signup-error-alert" className="alert alert-error" role="alert">
            <AlertCircle size={17} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
            <span>{error}</span>
          </div>
        )}

        <form className="auth-form" onSubmit={(e) => void handleSubmit(e)} noValidate>
          <div className="form-field">
            <label htmlFor="signup-name" className="form-label">
              Display name
            </label>
            <input
              id="signup-name"
              name="name"
              type="text"
              autoComplete="name"
              required
              maxLength={100}
              className="form-input"
              placeholder="Cricket Fan"
              value={name}
              onChange={(e) => setName(e.target.value)}
              disabled={submitting}
            />
          </div>

          <div className="form-field">
            <label htmlFor="signup-email" className="form-label">
              Email address
            </label>
            <input
              id="signup-email"
              name="email"
              type="email"
              autoComplete="email"
              required
              className="form-input"
              placeholder="fan@example.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              disabled={submitting}
            />
          </div>

          <div className="form-field">
            <label htmlFor="signup-password" className="form-label">
              Password
            </label>
            <div className="password-input-wrap">
              <input
                id="signup-password"
                name="password"
                type={showPassword ? 'text' : 'password'}
                autoComplete="new-password"
                required
                minLength={8}
                maxLength={128}
                className="form-input"
                placeholder="At least 8 characters"
                aria-describedby="signup-password-hint"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                disabled={submitting}
              />
              <button
                id="signup-toggle-password"
                type="button"
                className="password-toggle-btn"
                onClick={() => setShowPassword((prev) => !prev)}
                aria-label={showPassword ? 'Hide password' : 'Show password'}
              >
                {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
            </div>
            <span id="signup-password-hint" className="form-hint">
              8–128 characters. Must not match your email address.
            </span>
          </div>

          <button
            id="signup-submit-btn"
            type="submit"
            className="btn btn-primary"
            style={{ width: '100%' }}
            disabled={submitting}
          >
            <UserPlus size={16} aria-hidden="true" />
            {submitting ? 'Creating account…' : 'Create fan account'}
          </button>
        </form>

        <p className="auth-switch">
          Already have an account?{' '}
          <Link
            id="signup-to-login"
            to={nextPath !== '/profile' ? `/login?next=${encodeURIComponent(nextPath)}` : '/login'}
            className="auth-switch-link"
          >
            Sign in
          </Link>
        </p>
      </div>
    </div>
  )
}
