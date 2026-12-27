import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  ClipboardList,
  Compass,
  MessageSquare,
  Radio,
  RefreshCw,
  Sparkles,
  Target,
  Trophy,
  WifiOff,
} from 'lucide-react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { fetchMatchSummaries } from '../api/ai'
import { ApiError } from '../api/client'
import { fetchMatchDetail, fetchMatchScoreboard } from '../api/matches'
import { AskPanel } from '../components/match/AskPanel'
import { ChatPanel } from '../components/match/ChatPanel'
import { LeaderboardPanel } from '../components/match/LeaderboardPanel'
import { PitchView } from '../components/match/PitchView'
import { PredictionsPanel } from '../components/match/PredictionsPanel'
import { useAuth } from '../context/AuthContext'
import { useMatchStream, type StreamConnectionState } from '../hooks/useMatchStream'
import type { BallEvent, InningsSummary } from '../types/api'

type MatchTabId = 'feed' | 'scorecard' | 'predict' | 'chat' | 'ask' | 'leaderboard'
type BallFilterId = 'all' | 'boundaries' | 'wickets' | 'extras'

const MATCH_TABS: Array<{ id: MatchTabId; label: string; icon: typeof Radio }> = [
  { id: 'feed', label: 'Ball Feed', icon: Radio },
  { id: 'scorecard', label: 'Scorecard', icon: ClipboardList },
  { id: 'predict', label: 'Predict', icon: Target },
  { id: 'chat', label: 'Chat', icon: MessageSquare },
  { id: 'ask', label: 'Ask AI', icon: Sparkles },
  { id: 'leaderboard', label: 'Board', icon: Trophy },
]

const MATCH_TAB_IDS = new Set<MatchTabId>(MATCH_TABS.map((t) => t.id))

function parseTabParam(raw: string | null): MatchTabId {
  if (raw && MATCH_TAB_IDS.has(raw as MatchTabId)) {
    return raw as MatchTabId
  }
  return 'feed'
}

function connectionBadgeMeta(state: StreamConnectionState): {
  label: string
  className: string
} {
  switch (state) {
    case 'live':
      return { label: 'Live WS', className: 'badge badge-live' }
    case 'replaying':
      return { label: 'Replaying…', className: 'badge badge-warn' }
    case 'reconnecting':
    case 'connecting':
      return { label: 'Connecting…', className: 'badge badge-warn' }
    case 'offline':
      return { label: 'Offline', className: 'badge badge-error' }
    case 'error':
      return { label: 'Disconnected', className: 'badge badge-error' }
  }
}

function getBallChip(ball: BallEvent): { label: string; className: string } {
  if (ball.is_wicket) return { label: 'W', className: 'ball-chip ball-chip-wicket' }
  if (ball.extras_type === 'wide') {
    return {
      label: ball.extra_runs > 1 ? `${ball.extra_runs}WD` : 'WD',
      className: 'ball-chip ball-chip-extra',
    }
  }
  if (ball.extras_type === 'no_ball') {
    return {
      label: ball.batter_runs > 0 ? `${ball.batter_runs}+NB` : 'NB',
      className: 'ball-chip ball-chip-extra',
    }
  }
  if (ball.extras_type === 'bye') {
    return { label: `${ball.extra_runs}B`, className: 'ball-chip ball-chip-extra' }
  }
  if (ball.extras_type === 'leg_bye') {
    return { label: `${ball.extra_runs}LB`, className: 'ball-chip ball-chip-extra' }
  }
  if (ball.batter_runs === 6) return { label: '6', className: 'ball-chip ball-chip-six' }
  if (ball.batter_runs === 4) return { label: '4', className: 'ball-chip ball-chip-four' }
  if (ball.total_runs === 0) return { label: '•', className: 'ball-chip ball-chip-dot' }
  return { label: String(ball.total_runs), className: 'ball-chip ball-chip-run' }
}

function describeDelivery(ball: BallEvent): string {
  if (ball.is_wicket) {
    const typeLabel = (ball.wicket_type ?? 'out').replace('_', ' ')
    const fielderSuffix = ball.fielder ? ` (b. ${ball.bowler}, ${ball.fielder})` : ''
    return `WICKET — ${ball.dismissed_batter ?? ball.batter} ${typeLabel}${fielderSuffix}`
  }
  if (ball.extras_type === 'wide') {
    return `Wide ball (+${ball.extra_runs} extra${ball.extra_runs > 1 ? 's' : ''})`
  }
  if (ball.extras_type === 'no_ball') {
    return ball.batter_runs > 0
      ? `No-ball + ${ball.batter_runs} run${ball.batter_runs > 1 ? 's' : ''} off the bat`
      : `No-ball (+${ball.extra_runs} extra${ball.extra_runs > 1 ? 's' : ''})`
  }
  if (ball.extras_type === 'bye') {
    return `${ball.extra_runs} bye${ball.extra_runs > 1 ? 's' : ''}`
  }
  if (ball.extras_type === 'leg_bye') {
    return `${ball.extra_runs} leg-bye${ball.extra_runs > 1 ? 's' : ''}`
  }
  if (ball.extras_type === 'penalty') {
    return `Penalty (+${ball.extra_runs} runs)`
  }
  if (ball.batter_runs === 6) return 'SIX! Over the boundary rope.'
  if (ball.batter_runs === 4) return 'FOUR! Driven to the fence.'
  if (ball.batter_runs === 0) return 'Dot ball.'
  return `${ball.batter_runs} run${ball.batter_runs > 1 ? 's' : ''}.`
}

export function MatchCentrePage() {
  const { id = 'demo' } = useParams<{ id: string }>()
  const [searchParams, setSearchParams] = useSearchParams()
  const { isAuthenticated } = useAuth()
  const queryClient = useQueryClient()
  const activeTab = parseTabParam(searchParams.get('tab'))
  const viewMode: 'scorecard' | 'pitch' =
    searchParams.get('view') === 'pitch' ? 'pitch' : 'scorecard'
  const setActiveTab = (tab: MatchTabId) => {
    const next = new URLSearchParams(searchParams)
    next.delete('view')
    if (tab === 'feed') {
      next.delete('tab')
    } else {
      next.set('tab', tab)
    }
    setSearchParams(next, { replace: true })
  }
  const setViewMode = (mode: 'scorecard' | 'pitch') => {
    const next = new URLSearchParams(searchParams)
    if (mode === 'pitch') {
      next.set('view', 'pitch')
    } else {
      next.delete('view')
    }
    setSearchParams(next, { replace: true })
  }
  const [ballFilter, setBallFilter] = useState<BallFilterId>('all')
  const [selectedInnings, setSelectedInnings] = useState<{
    matchId: string
    innings: number
  } | null>(null)
  const tabRefs = useRef<Partial<Record<MatchTabId, HTMLButtonElement | null>>>({})

  useEffect(() => {
    document.title = `Match ${id} — Krikbuzz Live`
  }, [id])

  const matchQuery = useQuery({
    queryKey: ['match', id],
    queryFn: ({ signal }) => fetchMatchDetail(id, signal),
    retry: 1,
    refetchOnWindowFocus: true,
  })

  const matchExists = matchQuery.isSuccess
  const stream = useMatchStream(id, matchExists)

  const prevConnectionStateRef = useRef<StreamConnectionState>(stream.connectionState)
  const prevVersionsRef = useRef({
    matchId: id,
    predictionVersion: 0,
    cycleVersion: 0,
    syncVersion: 0,
  })

  // Refresh authoritative REST detail + scoreboard once live (avoid invalidating per replayed ball).
  useEffect(() => {
    const prevState = prevConnectionStateRef.current
    prevConnectionStateRef.current = stream.connectionState

    if (!matchExists || stream.connectionState !== 'live') return
    if (
      stream.lastSeenSeq === 0 &&
      stream.cycleVersion === 0 &&
      stream.predictionVersion === 0
    ) {
      return
    }

    const invalidate = () => {
      void queryClient.invalidateQueries({ queryKey: ['match', id] })
      void queryClient.invalidateQueries({ queryKey: ['scoreboard', id] })
    }

    if (prevState !== 'live') {
      invalidate()
      return
    }

    const timer = window.setTimeout(invalidate, 300)
    return () => window.clearTimeout(timer)
  }, [
    id,
    matchExists,
    queryClient,
    stream.connectionState,
    stream.cycleVersion,
    stream.lastSeenSeq,
    stream.predictionVersion,
  ])

  // Invalidate leaderboard & personal predictions on settlements, cycle rollovers, and reconnects (not per ball).
  useEffect(() => {
    if (prevVersionsRef.current.matchId !== id) {
      prevVersionsRef.current = {
        matchId: id,
        predictionVersion: 0,
        cycleVersion: 0,
        syncVersion: 0,
      }
    }
    if (!matchExists || stream.connectionState !== 'live') return

    const prev = prevVersionsRef.current
    const predChanged = stream.predictionVersion > prev.predictionVersion
    const cycleChanged = stream.cycleVersion > prev.cycleVersion
    const reconnected = stream.syncVersion > prev.syncVersion && stream.syncVersion > 1

    prevVersionsRef.current = {
      matchId: id,
      predictionVersion: stream.predictionVersion,
      cycleVersion: stream.cycleVersion,
      syncVersion: stream.syncVersion,
    }

    if (!predChanged && !cycleChanged && !reconnected) return

    void queryClient.invalidateQueries({ queryKey: ['leaderboard', id] })
    void queryClient.invalidateQueries({ queryKey: ['summaries', id] })
    if (isAuthenticated) {
      void queryClient.invalidateQueries({ queryKey: ['predictions', 'me', id] })
    }
  }, [
    id,
    isAuthenticated,
    matchExists,
    queryClient,
    stream.connectionState,
    stream.cycleVersion,
    stream.predictionVersion,
    stream.syncVersion,
  ])

  const match = matchQuery.data ?? null
  const activeInningsTab =
    selectedInnings?.matchId === id ? selectedInnings.innings : match?.current_innings
  const scoreboardQuery = useQuery({
    queryKey: ['scoreboard', id, match?.current_cycle, activeInningsTab],
    queryFn: ({ signal }) =>
      fetchMatchScoreboard(id, {
        cycle: match?.current_cycle,
        innings: activeInningsTab,
        signal,
      }),
    enabled: Boolean(match),
    retry: 1,
  })

  const summariesQuery = useQuery({
    queryKey: ['summaries', id, match?.current_cycle],
    queryFn: ({ signal }) =>
      fetchMatchSummaries(id, { cycle: match?.current_cycle, signal }),
    enabled: Boolean(match),
    retry: 1,
  })

  const mergedSummaries = useMemo<InningsSummary[]>(() => {
    const byInningsId = new Map<string, InningsSummary>()
    for (const s of summariesQuery.data?.summaries ?? []) {
      byInningsId.set(s.innings_id, s)
    }
    for (const s of stream.inningsSummaries) {
      if (match && s.cycle === match.current_cycle) {
        byInningsId.set(s.innings_id, s)
      }
    }
    return Array.from(byInningsId.values()).sort(
      (a, b) => a.cycle - b.cycle || a.innings - b.innings,
    )
  }, [match, stream.inningsSummaries, summariesQuery.data?.summaries])

  const latestBall = stream.balls[0] ?? null
  const activeScore =
    match !== null &&
    latestBall !== null &&
    latestBall.cycle === match.current_cycle &&
    latestBall.innings === match.current_innings
      ? latestBall.score
      : (match?.scoreboard ?? null)
  const battingTeam = match?.scoreboard?.batting_team ?? match?.team_a ?? '—'
  const bowlingTeam = match?.scoreboard?.bowling_team ?? match?.team_b ?? '—'

  const filteredBalls = useMemo(() => {
    if (ballFilter === 'boundaries') {
      return stream.balls.filter((b) => b.batter_runs === 4 || b.batter_runs === 6)
    }
    if (ballFilter === 'wickets') {
      return stream.balls.filter((b) => b.is_wicket)
    }
    if (ballFilter === 'extras') {
      return stream.balls.filter((b) => b.extras_type !== 'none')
    }
    return stream.balls
  }, [ballFilter, stream.balls])

  const handleKeyDown = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    let nextIndex: number | null = null
    if (event.key === 'ArrowRight') nextIndex = (index + 1) % MATCH_TABS.length
    else if (event.key === 'ArrowLeft') nextIndex = (index - 1 + MATCH_TABS.length) % MATCH_TABS.length
    else if (event.key === 'Home') nextIndex = 0
    else if (event.key === 'End') nextIndex = MATCH_TABS.length - 1

    if (nextIndex !== null) {
      event.preventDefault()
      const target = MATCH_TABS[nextIndex]
      setActiveTab(target.id)
      tabRefs.current[target.id]?.focus()
    }
  }

  if (matchQuery.isLoading) {
    return (
      <div className="container section">
        <div className="surface empty-state" role="status" aria-live="polite">
          <span className="empty-icon" aria-hidden="true">
            <RefreshCw size={20} className="spin" />
          </span>
          <h1 className="empty-title">Loading match {id}…</h1>
          <p className="empty-text">Fetching authoritative scoreboard from PostgreSQL.</p>
        </div>
      </div>
    )
  }

  if (matchQuery.isError) {
    const is404 = matchQuery.error instanceof ApiError && matchQuery.error.status === 404
    return (
      <div className="container section">
        <div className="surface empty-state" role="alert">
          <span className="empty-icon" aria-hidden="true">
            <AlertTriangle size={22} />
          </span>
          <h1 className="empty-title">
            {is404 ? `Match "${id}" not found` : 'Unable to load match data'}
          </h1>
          <p className="empty-text">
            {is404
              ? id === 'demo'
                ? 'No match with this ID exists in PostgreSQL yet. Run make seed-demo to initialize the canonical demo match.'
                : 'No match with this ID exists in PostgreSQL.'
              : matchQuery.error instanceof Error
                ? matchQuery.error.message
                : 'Backend API is unreachable.'}
          </p>
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', justifyContent: 'center' }}>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => void matchQuery.refetch()}
            >
              Retry
            </button>
            <Link to="/system" className="btn btn-secondary btn-sm">
              Check Backend Readiness
            </Link>
          </div>
        </div>
      </div>
    )
  }

  if (!match) return null

  const badge = connectionBadgeMeta(stream.connectionState)
  const scoreDisplay = activeScore ? `${activeScore.runs}/${activeScore.wickets}` : '0/0'
  const oversDisplay = activeScore ? activeScore.overs : '0.0'
  const runRateDisplay = activeScore ? activeScore.run_rate.toFixed(2) : '0.00'
  const targetRuns = activeScore?.target_runs ?? match.scoreboard?.target_runs ?? null
  const reqRr = activeScore?.required_run_rate ?? match.scoreboard?.required_run_rate ?? null
  const runsScored = activeScore?.runs ?? 0
  const runsNeeded = targetRuns !== null ? Math.max(0, targetRuns - runsScored) : null
  const chasePct =
    targetRuns !== null && targetRuns > 0 ? Math.min(100, Math.round((runsScored / targetRuns) * 100)) : 0
  const scoreboard = scoreboardQuery.data ?? null

  // Compute current over balls (up to 6 legal + extras) and last 10 balls
  const currentOverNum = latestBall?.over ?? 1
  const thisOverBalls = latestBall
    ? stream.balls
        .filter((b) => b.cycle === latestBall.cycle && b.innings === latestBall.innings && b.over === currentOverNum)
        .slice()
        .reverse()
    : []
  const lastTenBalls = stream.balls.slice(0, 10).slice().reverse()

  const miniPillClass = (ball: BallEvent): string => {
    if (ball.is_wicket) return 'mini-pill mini-pill-wicket'
    if (ball.extras_type !== 'none') return 'mini-pill mini-pill-extra'
    if (ball.batter_runs === 6) return 'mini-pill mini-pill-six'
    if (ball.batter_runs === 4) return 'mini-pill mini-pill-four'
    return 'mini-pill'
  }

  return (
    <div className="container">
      <section className="broadcast-hero" aria-label="Live match scoreboard">
        <div className="broadcast-hero-top">
          <div>
            <div className="broadcast-meta-row">
              <span id="ws-status-badge" className={badge.className} role="status" aria-live="polite">
                {stream.connectionState === 'offline' && <WifiOff size={12} aria-hidden="true" />}
                {badge.label}
              </span>
              {match.is_demo && <span className="demo-chip">Simulated Demo</span>}
              <span className="mono muted" style={{ fontSize: 12 }}>
                Cycle {match.current_cycle} · Inn {match.current_innings} ·{' '}
                <span style={{ textTransform: 'capitalize' }}>{match.status.replace('_', ' ')}</span>
              </span>
              {(stream.connectionState === 'error' ||
                stream.connectionState === 'offline' ||
                stream.connectionState === 'reconnecting') && (
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={stream.reconnectNow}
                >
                  <RefreshCw size={13} aria-hidden="true" />
                  Reconnect
                </button>
              )}
            </div>
            <h1 className="broadcast-title">{match.title}</h1>
            <p style={{ marginTop: 6, fontSize: '0.92rem', color: 'var(--text-secondary)' }}>
              <strong>{battingTeam}</strong> batting vs {bowlingTeam} · {match.overs_per_innings}-over format
            </p>
          </div>

          <div className="broadcast-score-panel">
            <div className="broadcast-score-main">
              <span id="scoreboard-runs-wickets" className="broadcast-score-digits">
                {scoreDisplay}
              </span>
              <span id="scoreboard-overs-crr" className="broadcast-score-overs">
                {oversDisplay} ov
              </span>
            </div>
          </div>
        </div>

        <div className="broadcast-kpis">
          <div className="kpi-group">
            <div className="kpi-item">
              <span className="kpi-label">CRR</span>
              <span className="kpi-value">{runRateDisplay}</span>
            </div>
            {targetRuns !== null && (
              <div className="kpi-item">
                <span className="kpi-label">Target</span>
                <span className="kpi-value">{targetRuns}</span>
              </div>
            )}
            {reqRr !== null && (
              <div className="kpi-item">
                <span className="kpi-label">RRR</span>
                <span className="kpi-value">{reqRr.toFixed(2)}</span>
              </div>
            )}
            <div className="kpi-item">
              <span className="kpi-label">Seq</span>
              <span className="kpi-value" id="match-current-seq">
                {Math.max(match.current_seq, stream.lastSeenSeq)}
              </span>
            </div>
          </div>
        </div>

        {targetRuns !== null && runsNeeded !== null && (
          <div className="chase-bar-wrap" aria-label="Chase progress">
            <div className="chase-bar-label">
              <span>
                {runsNeeded === 0
                  ? `${battingTeam} reached the target`
                  : `${battingTeam} need ${runsNeeded} run${runsNeeded === 1 ? '' : 's'} to win`}
              </span>
              <span className="mono">{chasePct}%</span>
            </div>
            <div className="chase-bar-track">
              <div className="chase-bar-fill" style={{ width: `${chasePct}%` }} />
            </div>
          </div>
        )}

        <div className="over-ribbon">
          <div className="over-ribbon-group">
            <span className="over-ribbon-label">Over {currentOverNum}</span>
            {thisOverBalls.map((b) => {
              const chip = getBallChip(b)
              return (
                <span key={b.seq} className={miniPillClass(b)} title={describeDelivery(b)}>
                  {chip.label}
                </span>
              )
            })}
            {Array.from({ length: Math.max(0, 6 - thisOverBalls.filter((b) => b.is_legal).length) }).map(
              (_, i) => (
                <span key={`empty-${i}`} className="mini-pill mini-pill-empty" aria-hidden="true">
                  ·
                </span>
              ),
            )}
          </div>
          {lastTenBalls.length > 0 && (
            <div className="over-ribbon-group">
              <span className="over-ribbon-label">Recent</span>
              {lastTenBalls.map((b) => {
                const chip = getBallChip(b)
                return (
                  <span key={`r-${b.seq}`} className={miniPillClass(b)} title={describeDelivery(b)}>
                    {chip.label}
                  </span>
                )
              })}
            </div>
          )}
        </div>
      </section>

      {stream.streamError && stream.connectionState !== 'live' && (
        <div className="alert alert-warn" role="alert" style={{ marginTop: 14 }}>
          <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
          <span>{stream.streamError}</span>
        </div>
      )}

      {stream.historyTruncated && (
        <div className="alert alert-warn" role="status" style={{ marginTop: 14 }}>
          <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
          <span>Older deliveries were pruned; showing the latest retained replay window.</span>
        </div>
      )}

      <div className="view-switch-bar">
        <div className="view-switch" role="group" aria-label="Match view mode">
          <button
            id="view-switch-scorecard"
            type="button"
            className={`view-switch-btn${viewMode === 'scorecard' ? ' active' : ''}`}
            aria-pressed={viewMode === 'scorecard'}
            onClick={() => setViewMode('scorecard')}
          >
            <ClipboardList size={15} aria-hidden="true" />
            Scorecard
          </button>
          <button
            id="view-switch-pitch"
            type="button"
            className={`view-switch-btn${viewMode === 'pitch' ? ' active' : ''}`}
            aria-pressed={viewMode === 'pitch'}
            onClick={() => setViewMode('pitch')}
          >
            <Compass size={15} aria-hidden="true" />
            Pitch View
          </button>
        </div>
      </div>

      {viewMode === 'pitch' ? (
        <PitchView
          balls={stream.balls}
          battingTeam={battingTeam}
          bowlingTeam={bowlingTeam}
          describeDelivery={describeDelivery}
        />
      ) : (
        <>
          <div className="tablist" role="tablist" aria-label="Match centre panels">
            {MATCH_TABS.map((tab, index) => {
              const Icon = tab.icon
              const selected = tab.id === activeTab
              return (
                <button
                  key={tab.id}
                  ref={(node) => {
                    tabRefs.current[tab.id] = node
                  }}
                  id={`match-tab-${tab.id}`}
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  aria-controls={`match-panel-${tab.id}`}
                  tabIndex={selected ? 0 : -1}
                  className="tab-btn"
                  onClick={() => setActiveTab(tab.id)}
                  onKeyDown={(event) => handleKeyDown(event, index)}
                >
                  <Icon size={15} aria-hidden="true" />
                  {tab.label}
                </button>
              )
            })}
          </div>

          <section
            id={`match-panel-${activeTab}`}
            role="tabpanel"
            aria-labelledby={`match-tab-${activeTab}`}
            className="tabpanel surface"
          >
        {activeTab === 'feed' && (
          <div className="feed-panel">
            <div className="filter-row" role="group" aria-label="Filter deliveries">
              {(
                [
                  { id: 'all', label: `All (${stream.balls.length})` },
                  { id: 'boundaries', label: '4s / 6s' },
                  { id: 'wickets', label: 'Wickets' },
                  { id: 'extras', label: 'Extras' },
                ] as const
              ).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  className={`filter-pill${ballFilter === opt.id ? ' active' : ''}`}
                  onClick={() => setBallFilter(opt.id)}
                >
                  {opt.label}
                </button>
              ))}
            </div>

            {filteredBalls.length === 0 ? (
              <div className="empty-state">
                <span className="empty-icon" aria-hidden="true">
                  <Radio size={20} />
                </span>
                <h2 className="empty-title">
                  {stream.balls.length === 0
                    ? 'Waiting for deliveries…'
                    : 'No deliveries match this filter'}
                </h2>
                <p className="empty-text">
                  {stream.balls.length === 0
                    ? 'Once the simulator bowls a ball, it will appear here in real time with monotonic sequence tracking.'
                    : 'Switch back to All deliveries to inspect the full feed.'}
                </p>
              </div>
            ) : (
              <ul className="ball-feed-list" aria-label="Ball-by-ball deliveries">
                {filteredBalls.map((ball) => {
                  const chip = getBallChip(ball)
                  return (
                    <li key={`${ball.match_id}-${ball.seq}`} className="ball-row">
                      <span className={chip.className}>{chip.label}</span>
                      <div className="ball-row-body">
                        <div className="ball-row-meta">
                          <span className="mono ball-over-label">
                            {ball.overs_display} ov · seq {ball.seq}
                          </span>
                          <span className="ball-matchup">
                            {ball.bowler} to {ball.batter}
                          </span>
                          {ball.commentary && ball.commentary_source && (
                            <span
                              className={`ball-commentary-tag${
                                ball.commentary_source === 'llm' ||
                                ball.commentary_source === 'cached_llm'
                                  ? ' ball-commentary-ai'
                                  : ''
                              }`}
                              title={
                                ball.commentary_source === 'llm'
                                  ? 'Generated by grounded AI'
                                  : ball.commentary_source === 'cached_llm'
                                    ? 'Verified cached AI commentary'
                                    : 'Deterministic grounded template fallback'
                              }
                            >
                              {ball.commentary_source === 'llm'
                                ? 'AI'
                                : ball.commentary_source === 'cached_llm'
                                  ? 'Cached AI'
                                  : 'Template'}
                            </span>
                          )}
                          {ball.replayed && <span className="ball-replayed-tag">replayed</span>}
                        </div>
                        <p className="ball-row-text">
                          {ball.commentary ?? describeDelivery(ball)}
                        </p>
                        <p className="ball-row-sub">
                          Score: <strong>{ball.score.runs}/{ball.score.wickets}</strong> (
                          {ball.score.overs}) · Cycle {ball.cycle} Inn {ball.innings}
                        </p>
                      </div>
                    </li>
                  )
                })}
              </ul>
            )}

            {mergedSummaries.length > 0 && (
              <div style={{ marginTop: 18 }}>
                {mergedSummaries.map((sum) => (
                  <div key={sum.innings_id} className="summary-card">
                    <div className="summary-card-header">
                      <span className="summary-card-title">
                        <Sparkles size={14} aria-hidden="true" />
                        Innings {sum.innings} Summary · Cycle {sum.cycle}
                      </span>
                      <span className="ball-commentary-tag">
                        {sum.source === 'llm' ? 'AI Verified' : 'Template'}
                      </span>
                    </div>
                    <ul className="summary-list">
                      {sum.highlights.map((h, idx) => (
                        <li key={idx}>
                          {h.text}
                          {h.evidence_seq.length > 0 && (
                            <span className="mono summary-evidence">
                              [seq {h.evidence_seq.join(', ')}]
                            </span>
                          )}
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {activeTab === 'scorecard' && (
          <div className="scorecard-panel">
            {scoreboardQuery.isLoading && (
              <p className="empty-text" style={{ padding: 24 }}>
                Loading authoritative scorecard…
              </p>
            )}
            {scoreboardQuery.isError && (
              <div className="alert alert-error" role="alert">
                Unable to load scorecard from backend.
              </div>
            )}
            {scoreboard && (
              <>
                {scoreboard.innings_overview.length > 1 && (
                  <div className="filter-row" style={{ marginBottom: 16 }}>
                    {scoreboard.innings_overview.map((inn) => {
                      const active = inn.innings === scoreboard.innings
                      return (
                        <button
                          key={inn.id}
                          type="button"
                          className={`filter-pill${active ? ' active' : ''}`}
                          onClick={() => setSelectedInnings({ matchId: id, innings: inn.innings })}
                        >
                          Inn {inn.innings}: {inn.batting_team} {inn.runs}/{inn.wickets} ({inn.overs})
                        </button>
                      )
                    })}
                  </div>
                )}

                {(() => {
                  const activeSummary = mergedSummaries.find(
                    (s) => s.cycle === scoreboard.cycle && s.innings === scoreboard.innings,
                  )
                  if (!activeSummary || scoreboard.status !== 'completed') return null
                  return (
                    <div className="summary-card">
                      <div className="summary-card-header">
                        <span className="summary-card-title">
                          <Sparkles size={14} aria-hidden="true" />
                          Innings {activeSummary.innings} Highlights (G2)
                        </span>
                        <span className="ball-commentary-tag">
                          {activeSummary.source === 'llm' ? 'AI Verified' : 'Template'}
                        </span>
                      </div>
                      <ul className="summary-list">
                        {activeSummary.highlights.map((h, idx) => (
                          <li key={idx}>
                            {h.text}
                            {h.evidence_seq.length > 0 && (
                              <span className="mono summary-evidence">
                                [seq {h.evidence_seq.join(', ')}]
                              </span>
                            )}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )
                })()}

                <div className="scorecard-section">
                  <h2 className="scorecard-heading">
                    {scoreboard.batting_team} — {scoreboard.runs}/{scoreboard.wickets} (
                    {scoreboard.overs} ov, CRR {scoreboard.run_rate.toFixed(2)})
                  </h2>
                  <p className="form-hint">
                    Extras: {scoreboard.extras.total} (wd {scoreboard.extras.wides}, nb{' '}
                    {scoreboard.extras.no_balls}, b {scoreboard.extras.byes}, lb{' '}
                    {scoreboard.extras.leg_byes}, pen {scoreboard.extras.penalties})
                  </p>
                </div>

                <div className="table-scroll">
                  <table className="stats-table">
                    <thead>
                      <tr>
                        <th>Batter</th>
                        <th>R</th>
                        <th>B</th>
                        <th>4s</th>
                        <th>6s</th>
                        <th>SR</th>
                      </tr>
                    </thead>
                    <tbody>
                      {scoreboard.batters.length === 0 ? (
                        <tr>
                          <td colSpan={6} className="table-empty">
                            No batting entries yet.
                          </td>
                        </tr>
                      ) : (
                        scoreboard.batters.map((b) => (
                          <tr key={b.batter}>
                            <td>
                              <strong>{b.batter}</strong>
                              <span className="table-sub">
                                {b.is_out
                                  ? (b.dismissal_type ?? 'out').replace('_', ' ')
                                  : 'not out'}
                              </span>
                            </td>
                            <td className="mono">{b.runs}</td>
                            <td className="mono">{b.balls_faced}</td>
                            <td className="mono">{b.fours}</td>
                            <td className="mono">{b.sixes}</td>
                            <td className="mono">{b.strike_rate.toFixed(1)}</td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>

                <div className="table-scroll" style={{ marginTop: 20 }}>
                  <table className="stats-table">
                    <thead>
                      <tr>
                        <th>Bowler</th>
                        <th>O</th>
                        <th>M</th>
                        <th>R</th>
                        <th>W</th>
                        <th>Econ</th>
                      </tr>
                    </thead>
                    <tbody>
                      {scoreboard.bowlers.length === 0 ? (
                        <tr>
                          <td colSpan={6} className="table-empty">
                            No bowling figures yet.
                          </td>
                        </tr>
                      ) : (
                        scoreboard.bowlers.map((bw) => (
                          <tr key={bw.bowler}>
                            <td>
                              <strong>{bw.bowler}</strong>
                            </td>
                            <td className="mono">{bw.overs}</td>
                            <td className="mono">{bw.maidens}</td>
                            <td className="mono">{bw.runs_conceded}</td>
                            <td className="mono">{bw.wickets}</td>
                            <td className="mono">{bw.economy.toFixed(2)}</td>
                          </tr>
                        ))
                      )}
                    </tbody>
                  </table>
                </div>

                {scoreboard.overs_summary.length > 0 && (
                  <div style={{ marginTop: 20 }}>
                    <h3 className="scorecard-subheading">Over-by-Over Runs</h3>
                    <div className="overs-strip">
                      {scoreboard.overs_summary.map((ov) => (
                        <div key={ov.over} className="over-card">
                          <span className="over-card-num">Ov {ov.over}</span>
                          <span className="over-card-runs">{ov.runs}</span>
                          <span className="over-card-meta">
                            {ov.wickets}W · {ov.legal_balls}/6
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {scoreboard.fall_of_wickets.length > 0 && (
                  <div style={{ marginTop: 18 }}>
                    <h3 className="scorecard-subheading">Fall of Wickets</h3>
                    <p className="form-hint">
                      {scoreboard.fall_of_wickets
                        .map(
                          (f) => `${f.wicket_number}-${f.runs} (${f.batter}, ${f.overs} ov)`,
                        )
                        .join(' · ')}
                    </p>
                  </div>
                )}
              </>
            )}
          </div>
        )}

        {activeTab === 'predict' && (
          <PredictionsPanel
            match={match}
            connectionState={stream.connectionState}
            lastPredictionScored={stream.lastPredictionScored}
          />
        )}

        {activeTab === 'leaderboard' && (
          <LeaderboardPanel match={match} connectionState={stream.connectionState} />
        )}

        {activeTab === 'chat' && (
          <ChatPanel
            match={match}
            connectionState={stream.connectionState}
            liveMessages={stream.chatMessages}
            syncVersion={stream.syncVersion}
          />
        )}

        {activeTab === 'ask' && <AskPanel match={match} />}
          </section>
        </>
      )}
    </div>
  )
}
