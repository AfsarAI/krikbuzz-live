import {
  Activity,
  Home,
  LogIn,
  LogOut,
  MessageSquare,
  Radio,
  Sparkles,
  Target,
  Trophy,
  UserRound,
} from 'lucide-react'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { backendDocsUrl } from '../config/env'
import { useAuth } from '../context/AuthContext'
import { StatusPill } from './StatusPill'

const desktopNavItems = [
  { to: '/matches/demo', label: 'Match Centre', id: 'nav-match-centre' },
  { to: '/matches/demo?tab=predict', label: 'Predictions', id: 'nav-predictions' },
  { to: '/matches/demo?tab=leaderboard', label: 'Leaderboard', id: 'nav-leaderboard' },
  { to: '/matches/demo?tab=chat', label: 'Chat', id: 'nav-chat' },
  { to: '/matches/demo?tab=ask', label: 'Ask AI', id: 'nav-ask' },
  { to: '/system', label: 'System', id: 'nav-system' },
]

const mobileNavItems = [
  { to: '/', label: 'Home', icon: Home, end: true, id: 'mobile-nav-home' },
  { to: '/matches/demo', label: 'Match', icon: Radio, end: false, id: 'mobile-nav-match' },
  {
    to: '/matches/demo?tab=predict',
    label: 'Predict',
    icon: Target,
    end: false,
    id: 'mobile-nav-predict',
  },
  {
    to: '/matches/demo?tab=chat',
    label: 'Chat',
    icon: MessageSquare,
    end: false,
    id: 'mobile-nav-chat',
  },
  { to: '/system', label: 'System', icon: Activity, end: false, id: 'mobile-nav-system' },
]

export function Layout() {
  const { user, isAuthenticated, logout } = useAuth()
  const navigate = useNavigate()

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
            <span className="brand-mark" aria-hidden="true">
              <Radio size={17} strokeWidth={2.2} />
            </span>
            <span className="brand-text">
              Krikbuzz <span className="brand-sub">Live</span>
            </span>
          </NavLink>

          <nav className="desktop-nav" aria-label="Primary navigation">
            {desktopNavItems.map((item) => (
              <NavLink
                key={item.to}
                id={item.id}
                to={item.to}
                className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
              >
                {item.label}
              </NavLink>
            ))}
            {user?.role === 'admin' && (
              <NavLink
                id="nav-admin"
                to="/admin"
                className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
              >
                Admin
              </NavLink>
            )}
          </nav>

          <div className="header-actions">
            <StatusPill />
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
          <span>Krikbuzz Live · India AI Open Round 2</span>
          <div className="footer-links">
            <NavLink to="/matches/demo?tab=ask">
              <Sparkles
                size={13}
                style={{ verticalAlign: '-2px', marginRight: 4 }}
                aria-hidden="true"
              />
              Ask AI
            </NavLink>
            <NavLink to="/matches/demo?tab=leaderboard">
              <Trophy
                size={13}
                style={{ verticalAlign: '-2px', marginRight: 4 }}
                aria-hidden="true"
              />
              Leaderboard
            </NavLink>
            <a href={backendDocsUrl} target="_blank" rel="noreferrer">
              OpenAPI Docs
            </a>
            <NavLink to={isAuthenticated ? '/profile' : '/login'}>
              {isAuthenticated ? 'Profile' : 'Account'}
            </NavLink>
            <NavLink to="/admin">Admin Check</NavLink>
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
