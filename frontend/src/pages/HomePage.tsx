import { useEffect, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ArrowRight, CalendarClock, Compass, Radio, RefreshCw, Trophy } from 'lucide-react'
import { Link } from 'react-router-dom'
import { fetchMatches } from '../api/matches'
import stadiumHero from '../assets/stadium-hero.jpg'
import { TeamIdentity } from '../components/match/TeamIdentity'
import { MODULE_ROADMAP } from '../data/roadmap'
import { useBackendHealth } from '../hooks/useBackendHealth'
import type { MatchSummary } from '../types/api'

type HubFilter = 'all' | 'live' | 'upcoming' | 'completed'

function statusMeta(match: MatchSummary): { label: string; className: string } {
  switch (match.status) {
    case 'live':
      return { label: 'Live', className: 'badge badge-live' }
    case 'innings_break':
      return { label: 'Innings Break', className: 'badge badge-warn' }
    case 'scheduled':
      return { label: 'Upcoming', className: 'badge badge-planned' }
    case 'completed':
      return { label: 'Completed', className: 'badge badge-planned' }
  }
}

function formatLastUpdated(iso: string | null): string {
  if (!iso) return 'No deliveries yet'
  const dt = new Date(iso)
  if (Number.isNaN(dt.getTime())) return ''
  return `Last ball ${dt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })}`
}

function MatchCard({ match }: { match: MatchSummary }) {
  const sb = match.scoreboard
  const meta = statusMeta(match)
  const battingName = sb?.batting_team ?? match.team_a
  const bowlingName = sb?.bowling_team ?? match.team_b
  const scoreStr = sb ? `${sb.runs}/${sb.wickets}` : undefined
  const oversStr = sb ? sb.overs : undefined
  const isChasing = sb?.target_runs !== null && sb?.target_runs !== undefined
  const runsNeeded = isChasing && sb ? Math.max(0, (sb.target_runs ?? 0) - sb.runs) : null

  return (
    <article className="hub-match-card">
      <div className="hub-match-top">
        <div className="hub-match-badges">
          <span className={meta.className}>{meta.label}</span>
          {match.is_demo && <span className="demo-chip">Simulated Demo</span>}
        </div>
        <span className="mono hub-match-format">
          {match.overs_per_innings}-over · Cycle {match.current_cycle}
        </span>
      </div>

      <h3 className="hub-match-title">{match.title}</h3>

      <div className="hub-teams-stack">
        <TeamIdentity
          teamName={battingName}
          roleLabel={match.status === 'live' ? 'Batting' : undefined}
          score={scoreStr}
          overs={oversStr}
          size="md"
          isDemo={match.is_demo}
        />
        <div className="hub-vs-divider" aria-hidden="true">
          <span>vs</span>
        </div>
        <TeamIdentity
          teamName={bowlingName}
          roleLabel={match.status === 'live' ? 'Bowling' : undefined}
          size="md"
          isDemo={match.is_demo}
        />
      </div>

      <div className="hub-match-status-bar mono">
        {match.status === 'completed' ? (
          <span>Final score recorded · Seq {match.current_seq}</span>
        ) : match.status === 'scheduled' ? (
          <span>Scheduled match · awaiting opening ball</span>
        ) : isChasing && runsNeeded !== null ? (
          <span>
            Need <strong>{runsNeeded}</strong> · Target {sb?.target_runs} · CRR{' '}
            {sb?.run_rate.toFixed(2)}
            {sb?.required_run_rate !== null && sb?.required_run_rate !== undefined
              ? ` · RRR ${sb.required_run_rate.toFixed(2)}`
              : ''}
          </span>
        ) : sb ? (
          <span>
            CRR {sb.run_rate.toFixed(2)} · Inn {match.current_innings} · Seq {match.current_seq}
          </span>
        ) : (
          <span>Match initialized</span>
        )}
      </div>

      <div className="hub-match-footer">
        <span className="hub-match-updated mono">{formatLastUpdated(match.last_ball_at)}</span>
        <div className="hub-match-actions">
          <Link to={`/matches/${encodeURIComponent(match.id)}?view=pitch`} className="btn btn-secondary btn-sm">
            <Compass size={14} aria-hidden="true" />
            Pitch View
          </Link>
          <Link to={`/matches/${encodeURIComponent(match.id)}`} className="btn btn-primary btn-sm">
            Open Centre
            <ArrowRight size={14} aria-hidden="true" />
          </Link>
        </div>
      </div>
    </article>
  )
}

export function HomePage() {
  const [hubFilter, setHubFilter] = useState<HubFilter>('all')
  const { state, isFetching, liveness, readiness, refreshAll } = useBackendHealth()

  const matchesQuery = useQuery({
    queryKey: ['matches'],
    queryFn: ({ signal }) => fetchMatches(signal),
    refetchInterval: 10000,
    retry: 1,
  })

  useEffect(() => {
    document.title = 'Krikbuzz Live — Match Hub & Live Cricket Centre'
  }, [])

  const matches = useMemo(() => matchesQuery.data ?? [], [matchesQuery.data])
  const liveMatches = useMemo(
    () => matches.filter((m) => m.status === 'live' || m.status === 'innings_break'),
    [matches],
  )
  const upcomingMatches = useMemo(
    () => matches.filter((m) => m.status === 'scheduled'),
    [matches],
  )
  const completedMatches = useMemo(
    () => matches.filter((m) => m.status === 'completed'),
    [matches],
  )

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
      <section className="hero hero-hub" aria-labelledby="hero-heading">
        <img
          src={stadiumHero}
          alt="Floodlit night cricket stadium looking down the turf pitch"
          className="hero-bg"
        />
        <div className="hero-scrim" aria-hidden="true" />
        <div className="container hero-hub-inner">
          <div className="hero-content">
            <span className="hero-kicker">India AI Open · Round 2 · Real-Time Match Centre</span>
            <h1 id="hero-heading" className="hero-title">
              Every Ball. Every Fan. In Real Time.
            </h1>
            <p className="hero-subtitle">
              Deterministic cricket scoring, gap-free WebSocket replay, over predictions, moderated
              fan chat, SQL-grounded AI commentary, and interactive Pitch View — backed by FastAPI
              and PostgreSQL.
            </p>
            <div className="hero-actions">
              <Link id="hero-open-match" to="/matches/demo" className="btn btn-primary">
                <Radio size={15} aria-hidden="true" />
                Open Live Demo Match
                <ArrowRight size={16} aria-hidden="true" />
              </Link>
              <Link id="hero-pitch-view" to="/matches/demo?view=pitch" className="btn btn-secondary">
                <Compass size={15} aria-hidden="true" />
                Explore Pitch View
              </Link>
              <Link id="hero-system-health" to="/system" className="btn btn-secondary">
                System Health
              </Link>
            </div>
          </div>

          {liveMatches[0] && (
            <div className="hero-spotlight-card" aria-label="Featured live match snapshot">
              <div className="hub-match-top">
                <span className="badge badge-live">Live Now</span>
                {liveMatches[0].is_demo && <span className="demo-chip">Simulated Demo</span>}
              </div>
              <p className="hero-spotlight-title">{liveMatches[0].title}</p>
              {liveMatches[0].scoreboard && (
                <div className="hero-spotlight-score mono">
                  <strong>
                    {liveMatches[0].scoreboard.runs}/{liveMatches[0].scoreboard.wickets}
                  </strong>
                  <span>{liveMatches[0].scoreboard.overs} ov</span>
                </div>
              )}
              <Link
                to={`/matches/${encodeURIComponent(liveMatches[0].id)}`}
                className="module-link"
              >
                Enter Broadcast Centre
                <ArrowRight size={13} aria-hidden="true" />
              </Link>
            </div>
          )}
        </div>
      </section>

      {/* Match Hub Section */}
      <section className="container section" aria-labelledby="match-hub-heading">
        <div className="section-header">
          <div>
            <h2 id="match-hub-heading" className="section-title">
              Match Hub
            </h2>
            <p className="section-subtitle">
              Real matches stored in PostgreSQL, grouped honestly by lifecycle state. Simulated demo
              feeds are explicitly labelled.
            </p>
          </div>
          <div className="hub-filter-bar" role="group" aria-label="Filter matches by status">
            {(
              [
                { id: 'all', label: `All (${matches.length})` },
                { id: 'live', label: `Live (${liveMatches.length})` },
                { id: 'upcoming', label: `Upcoming (${upcomingMatches.length})` },
                { id: 'completed', label: `Recent Results (${completedMatches.length})` },
              ] as const
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                className={`filter-pill${hubFilter === opt.id ? ' active' : ''}`}
                onClick={() => setHubFilter(opt.id)}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        {matchesQuery.isLoading && (
          <div className="surface empty-state" role="status">
            <RefreshCw size={20} className="spin" aria-hidden="true" />
            <p className="empty-text">Loading matches from PostgreSQL…</p>
          </div>
        )}

        {matchesQuery.isError && (
          <div className="alert alert-error" role="alert">
            <span>Unable to load match hub from backend API.</span>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => void matchesQuery.refetch()}
            >
              Retry
            </button>
          </div>
        )}

        {!matchesQuery.isLoading && !matchesQuery.isError && (
          <div className="hub-sections-stack">
            {(hubFilter === 'all' || hubFilter === 'live') && (
              <div className="hub-section">
                <h3 className="hub-section-heading">
                  <Radio size={15} aria-hidden="true" className="hub-icon-live" />
                  Live Matches
                  <span className="mono hub-count-pill">{liveMatches.length}</span>
                </h3>
                {liveMatches.length === 0 ? (
                  <div className="surface hub-empty-inline">
                    No live matches are currently in progress in PostgreSQL.
                  </div>
                ) : (
                  <div className="hub-cards-grid">
                    {liveMatches.map((m) => (
                      <MatchCard key={m.id} match={m} />
                    ))}
                  </div>
                )}
              </div>
            )}

            {(hubFilter === 'all' || hubFilter === 'upcoming') && (
              <div className="hub-section">
                <h3 className="hub-section-heading">
                  <CalendarClock size={15} aria-hidden="true" />
                  Upcoming Matches
                  <span className="mono hub-count-pill">{upcomingMatches.length}</span>
                </h3>
                {upcomingMatches.length === 0 ? (
                  <div className="surface hub-empty-inline">
                    No upcoming fixtures are scheduled in PostgreSQL right now. This hub does not
                    display fabricated schedules — add scheduled matches to the backend database to
                    list them here.
                  </div>
                ) : (
                  <div className="hub-cards-grid">
                    {upcomingMatches.map((m) => (
                      <MatchCard key={m.id} match={m} />
                    ))}
                  </div>
                )}
              </div>
            )}

            {(hubFilter === 'all' || hubFilter === 'completed') && (
              <div className="hub-section">
                <h3 className="hub-section-heading">
                  <Trophy size={15} aria-hidden="true" />
                  Recent Results
                  <span className="mono hub-count-pill">{completedMatches.length}</span>
                </h3>
                {completedMatches.length === 0 ? (
                  <div className="surface hub-empty-inline">
                    No completed match records exist yet. The canonical looping{' '}
                    <code>demo</code> match stays live continuously and rolls across cycles.
                  </div>
                ) : (
                  <div className="hub-cards-grid">
                    {completedMatches.map((m) => (
                      <MatchCard key={m.id} match={m} />
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </section>

      <section className="connectivity-strip" aria-label="Live backend connectivity summary" style={{ marginTop: 40, borderTop: '1px solid var(--border-subtle)' }}>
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
            <span className="metric-value">{dbCheck?.alembic_revision ?? '—'}</span>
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
              Platform Capabilities (M1–M7 &amp; G2)
            </h2>
            <p className="section-subtitle">
              All core contract modules are implemented and running on the live backend. Click any
              module to inspect its live view or API diagnostics.
            </p>
          </div>
          <Link id="view-full-diagnostics" to="/system" className="module-link">
            Live diagnostics
            <ArrowRight size={14} aria-hidden="true" />
          </Link>
        </div>

        <div className="module-list module-list-wide">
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
                  {item.status === 'live' ? 'Open' : 'Spec'}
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
