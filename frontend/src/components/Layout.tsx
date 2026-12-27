import { Home, LogIn, LogOut, Radio, UserRound } from 'lucide-react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'

const mobileNavItems = [
  { to: '/', label: 'Match Hub', icon: Home, end: true, id: 'mobile-nav-home' },
  { to: '/matches/demo', label: 'Live Match', icon: Radio, end: false, id: 'mobile-nav-match' },
]

export function Layout() {
  const { user, isAuthenticated, logout } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const isPitchView =
    location.pathname.startsWith('/matches/') &&
    new URLSearchParams(location.search).get('view') === 'pitch'
  const isMatchPage = location.pathname.startsWith('/matches/') && !isPitchView

  const handleLogout = () => {
    logout()
    navigate('/login')
  }

  return (
    <div className="app-shell">
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>

      <header className="top-header">
        <div className="container top-header-inner">
          <NavLink id="brand-home-link" to="/" className="brand-link">
            <span className="brand-mark brand-mark-live" aria-hidden="true">
              <Radio size={17} strokeWidth={2.2} />
            </span>
            <span className="brand-text">
              Krikbuzz <span className="brand-sub">Live</span>
            </span>
          </NavLink>

          <nav className="desktop-nav" aria-label="Primary navigation">
            <NavLink
              id="nav-home"
              to="/"
              end
              className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
            >
              Match Hub
            </NavLink>
            <NavLink
              id="nav-match-centre"
              to="/matches/demo"
              className={() => `nav-link${isMatchPage ? ' active' : ''}`}
            >
              Live Match
            </NavLink>
            <NavLink
              id="nav-pitch-view"
              to="/matches/demo?view=pitch"
              className={() => `nav-link${isPitchView ? ' active' : ''}`}
            >
              Pitch View
            </NavLink>
          </nav>

          <div className="header-actions">
            {isAuthenticated && user ? (
              <div className="header-auth-group">
                <NavLink id="header-profile-link" to="/profile" className="header-user-link">
                  <UserRound size={14} aria-hidden="true" />
                  <span className="header-user-name">{user.name}</span>
                </NavLink>
                <button
                  id="header-logout-btn"
                  type="button"
                  className="header-icon-btn"
                  onClick={handleLogout}
                  aria-label="Sign out"
                  title="Sign out"
                >
                  <LogOut size={15} aria-hidden="true" />
                </button>
              </div>
            ) : (
              <NavLink id="header-login-link" to="/login" className="btn btn-secondary btn-sm">
                <LogIn size={14} aria-hidden="true" />
                <span className="header-login-text">Sign in</span>
              </NavLink>
            )}
          </div>
        </div>
      </header>

      <main id="main-content" className="main-content">
        <Outlet />
      </main>

      <footer className="site-footer">
        <div className="container footer-inner">
          <span>Krikbuzz Live · Real-time Cricket Match Centre (Demo feed is simulated)</span>
          <div className="footer-links">
            <NavLink to="/">Match Hub</NavLink>
            <NavLink to="/matches/demo">Scorecard</NavLink>
            <NavLink to="/matches/demo?view=pitch">Pitch View</NavLink>
            <NavLink to="/system">System</NavLink>
            <NavLink to={isAuthenticated ? '/profile' : '/login'}>
              {isAuthenticated ? 'Profile' : 'Account'}
            </NavLink>
          </div>
        </div>
      </footer>

      <nav className="mobile-nav" aria-label="Mobile navigation">
        <div className="mobile-nav-list">
          {mobileNavItems.map((item) => {
            const Icon = item.icon
            return (
              <NavLink
                key={item.to}
                id={item.id}
                to={item.to}
                end={item.end}
                className={({ isActive }) => `mobile-nav-link${isActive ? ' active' : ''}`}
              >
                <Icon size={18} aria-hidden="true" />
                <span>{item.label}</span>
              </NavLink>
            )
          })}
        </div>
      </nav>
    </div>
  )
}
