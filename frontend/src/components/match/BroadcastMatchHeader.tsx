import { RefreshCw, Shield, Target, WifiOff } from 'lucide-react'
import type { StreamConnectionState } from '../../hooks/useMatchStream'
import type {
  BallEvent,
  BallScoreSnapshot,
  BatterStats,
  BowlerStats,
  MatchDetail,
  PartnershipStats,
  ScoreboardDetailResponse,
} from '../../types/api'
import { PlayerAvatar } from './PlayerAvatar'
import { TeamIdentity } from './TeamIdentity'

interface BroadcastMatchHeaderProps {
  match: MatchDetail
  scoreboard: ScoreboardDetailResponse | null
  activeScore: (BallScoreSnapshot & { target_runs?: number | null; required_run_rate?: number | null }) | null
  battingTeam: string
  bowlingTeam: string
  latestBall: BallEvent | null
  recentBalls: BallEvent[]
  connectionState: StreamConnectionState
  lastSeenSeq: number
  onReconnect: () => void
  describeDelivery: (ball: BallEvent) => string
  getBallChipLabel: (ball: BallEvent) => string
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

function miniPillClass(ball: BallEvent): string {
  if (ball.is_wicket) return 'mini-pill mini-pill-wicket'
  if (ball.extras_type !== 'none') return 'mini-pill mini-pill-extra'
  if (ball.batter_runs === 6) return 'mini-pill mini-pill-six'
  if (ball.batter_runs === 4) return 'mini-pill mini-pill-four'
  return 'mini-pill'
}

export function BroadcastMatchHeader({
  match,
  scoreboard,
  activeScore,
  battingTeam,
  bowlingTeam,
  latestBall,
  recentBalls,
  connectionState,
  lastSeenSeq,
  onReconnect,
  describeDelivery,
  getBallChipLabel,
}: BroadcastMatchHeaderProps) {
  const badge = connectionBadgeMeta(connectionState)
  const scoreDisplay = activeScore ? `${activeScore.runs}/${activeScore.wickets}` : '0/0'
  const oversDisplay = activeScore ? activeScore.overs : '0.0'
  const runRateDisplay = activeScore ? activeScore.run_rate.toFixed(2) : '0.00'
  const targetRuns = activeScore?.target_runs ?? match.scoreboard?.target_runs ?? null
  const reqRr = activeScore?.required_run_rate ?? match.scoreboard?.required_run_rate ?? null
  const runsScored = activeScore?.runs ?? 0
  const legalBalls = activeScore?.legal_balls ?? 0
  const totalQuotaBalls = match.overs_per_innings * 6
  const ballsRemaining = Math.max(0, totalQuotaBalls - legalBalls)
  const runsNeeded = targetRuns !== null ? Math.max(0, targetRuns - runsScored) : null
  const chasePct =
    targetRuns !== null && targetRuns > 0
      ? Math.min(100, Math.round((runsScored / targetRuns) * 100))
      : 0

  // Determine current scoreboard alignment (avoid showing previous innings' batters during transition)
  const sbMatchesActive =
    scoreboard !== null &&
    scoreboard.cycle === match.current_cycle &&
    scoreboard.innings === match.current_innings

  const batterByName = new Map<string, BatterStats>()
  const bowlerByName = new Map<string, BowlerStats>()
  if (sbMatchesActive && scoreboard) {
    for (const b of scoreboard.batters) batterByName.set(b.batter, b)
    for (const bw of scoreboard.bowlers) bowlerByName.set(bw.bowler, bw)
  }

  // Prefer server-computed crease rotation (accounts for odd runs, catch, over swap); fallback to latestBall
  const activeStrikerName =
    sbMatchesActive && scoreboard?.current_striker !== undefined
      ? scoreboard.current_striker
      : latestBall &&
          latestBall.cycle === match.current_cycle &&
          latestBall.innings === match.current_innings
        ? latestBall.batter
        : null
  const activeNonStrikerName =
    sbMatchesActive && scoreboard?.current_non_striker !== undefined
      ? scoreboard.current_non_striker
      : latestBall &&
          latestBall.cycle === match.current_cycle &&
          latestBall.innings === match.current_innings
        ? latestBall.non_striker
        : null

  const notOutBatters = sbMatchesActive && scoreboard
    ? scoreboard.batters.filter((b) => !b.is_out)
    : []

  type CreaseSlot = { name: string | null; isStriker: boolean; stats: BatterStats | null }
  const creaseSlots: CreaseSlot[] = []
  if (activeStrikerName || activeNonStrikerName) {
    creaseSlots.push({
      name: activeStrikerName,
      isStriker: true,
      stats: activeStrikerName ? (batterByName.get(activeStrikerName) ?? null) : null,
    })
    creaseSlots.push({
      name: activeNonStrikerName,
      isStriker: false,
      stats: activeNonStrikerName ? (batterByName.get(activeNonStrikerName) ?? null) : null,
    })
  } else {
    notOutBatters.slice(0, 2).forEach((b, idx) => {
      creaseSlots.push({ name: b.batter, isStriker: idx === 0, stats: b })
    })
  }

  const currentPartnership: PartnershipStats | null =
    sbMatchesActive ? (scoreboard?.current_partnership ?? null) : null
  const yetToBat = sbMatchesActive ? (scoreboard?.yet_to_bat ?? []) : []

  // Current bowler: authoritative latest ball matches active innings
  const activeBowlerName =
    latestBall &&
    latestBall.cycle === match.current_cycle &&
    latestBall.innings === match.current_innings
      ? latestBall.bowler
      : sbMatchesActive
        ? (scoreboard?.current_bowler ?? null)
        : null
  const activeBowlerStats = activeBowlerName ? (bowlerByName.get(activeBowlerName) ?? null) : null
  const otherBowlers = sbMatchesActive && scoreboard
    ? scoreboard.bowlers.filter((bw) => bw.bowler !== activeBowlerName).slice(-3).reverse()
    : []

  // Over ribbon
  const currentOverNum = latestBall?.over ?? 1
  const overComplete = legalBalls > 0 && legalBalls % 6 === 0
  const thisOverBalls = latestBall
    ? recentBalls
        .filter(
          (b) =>
            b.cycle === latestBall.cycle &&
            b.innings === latestBall.innings &&
            b.over === currentOverNum,
        )
        .slice()
        .reverse()
    : []
  const lastTenBalls = recentBalls.slice(0, 12).slice().reverse()
  const thisOverRuns = thisOverBalls.reduce((sum, b) => sum + b.total_runs, 0)

  const firstInningsOverview = match.innings_list.find((inn) => inn.innings === 1) ?? null

  return (
    <section className="broadcast-hero broadcast-hero-wide" aria-label="Live match scoreboard">
      {/* Top Broadcast Meta Bar */}
      <div className="broadcast-meta-bar">
        <div className="broadcast-meta-row">
          <span id="ws-status-badge" className={badge.className} role="status" aria-live="polite">
            {connectionState === 'offline' && <WifiOff size={12} aria-hidden="true" />}
            {badge.label}
          </span>
          {match.is_demo && (
            <span className="demo-chip" title="Simulated looping demo match — not a real live cricket broadcast">
              Simulated Demo
            </span>
          )}
          <span className="mono broadcast-meta-text">
            {match.overs_per_innings}-over format · Cycle {match.current_cycle} · Inn {match.current_innings} ·{' '}
            <span style={{ textTransform: 'capitalize' }}>{match.status.replace('_', ' ')}</span>
          </span>
        </div>

        <div className="broadcast-meta-actions">
          {(connectionState === 'error' ||
            connectionState === 'offline' ||
            connectionState === 'reconnecting') && (
            <button type="button" className="btn btn-secondary btn-sm" onClick={onReconnect}>
              <RefreshCw size={13} aria-hidden="true" />
              Reconnect
            </button>
          )}
          <span className="mono broadcast-seq-pill">
            SEQ <strong id="match-current-seq">{Math.max(match.current_seq, lastSeenSeq)}</strong>
          </span>
        </div>
      </div>

      {/* 3-Zone Wide Broadcast Split Grid */}
      <div className="broadcast-split-grid">
        {/* LEFT: Batting Team */}
        <div className="broadcast-side-card broadcast-side-batting" aria-label="Batting team panel">
          <div className="side-card-head">
            <TeamIdentity
              teamName={battingTeam}
              roleLabel="Batting"
              size="md"
              isDemo={match.is_demo}
            />
            {currentPartnership && (
              <span className="partnership-pill mono" title="Current unbroken stand">
                P&apos;ship <strong>{currentPartnership.runs}</strong> ({currentPartnership.balls}b)
              </span>
            )}
          </div>

          {creaseSlots.length === 0 ? (
            <p className="side-empty-note">Waiting for opening pair…</p>
          ) : (
            <div className="crease-pair-list">
              {creaseSlots.map((slot, idx) =>
                slot.name ? (
                  <div
                    key={slot.name}
                    className={`crease-batter-card${slot.isStriker ? ' is-striker' : ''}`}
                  >
                    <PlayerAvatar
                      name={slot.name}
                      teamName={battingTeam}
                      role="batter"
                      size="md"
                      isActive
                      isStriker={slot.isStriker}
                    />
                    <div className="crease-batter-main">
                      <div className="crease-batter-name-row">
                        <span className="crease-batter-name">
                          {slot.name}
                          {slot.isStriker && <span className="strike-star" title="On strike">*</span>}
                        </span>
                        <span className="crease-role-tag">
                          {slot.isStriker ? 'Striker' : 'Non-striker'}
                        </span>
                      </div>
                      <div className="crease-batter-stats mono">
                        <span className="crease-primary-stat">
                          <strong>{slot.stats?.runs ?? 0}</strong> ({slot.stats?.balls_faced ?? 0})
                        </span>
                        <span>4s: {slot.stats?.fours ?? 0}</span>
                        <span>6s: {slot.stats?.sixes ?? 0}</span>
                        <span>SR: {(slot.stats?.strike_rate ?? 0).toFixed(1)}</span>
                      </div>
                    </div>
                  </div>
                ) : (
                  <div key={`pending-${idx}`} className="crease-batter-card crease-batter-pending">
                    <span className="crease-pending-badge" aria-hidden="true">?</span>
                    <div className="crease-batter-main">
                      <span className="crease-batter-name muted">New batter incoming</span>
                      <span className="side-empty-note" style={{ margin: 0 }}>
                        Awaiting next delivery
                      </span>
                    </div>
                  </div>
                ),
              )}
            </div>
          )}

          {yetToBat.length > 0 && (
            <div className="yet-to-bat-row">
              <span className="over-ribbon-label">Next</span>
              <span className="yet-to-bat-list">
                {yetToBat.slice(0, 4).join(' · ')}
                {yetToBat.length > 4 ? ` +${yetToBat.length - 4}` : ''}
              </span>
            </div>
          )}
        </div>

        {/* CENTRE: Scoreboard Hero */}
        <div className="broadcast-center-hero">
          <h1 className="broadcast-title">{match.title}</h1>
          <div className="broadcast-score-main">
            <span id="scoreboard-runs-wickets" className="broadcast-score-digits">
              {scoreDisplay}
            </span>
            <span id="scoreboard-overs-crr" className="broadcast-score-overs">
              {oversDisplay} ov
            </span>
          </div>

          <div className="center-kpi-row">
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
              <span className="kpi-label">Balls Left</span>
              <span className="kpi-value">{ballsRemaining}</span>
            </div>
          </div>

          {match.current_innings === 2 && firstInningsOverview && (
            <p className="first-inn-caption mono">
              1st Inn: {firstInningsOverview.batting_team}{' '}
              <strong>
                {firstInningsOverview.runs}/{firstInningsOverview.wickets}
              </strong>{' '}
              ({firstInningsOverview.overs} ov)
            </p>
          )}

          {targetRuns !== null && runsNeeded !== null && (
            <div className="chase-bar-wrap" aria-label="Chase progress">
              <div className="chase-bar-label">
                <span>
                  <Target size={12} aria-hidden="true" style={{ verticalAlign: -1, marginRight: 5 }} />
                  {runsNeeded === 0
                    ? `${battingTeam} reached the target`
                    : `${battingTeam} need ${runsNeeded} run${runsNeeded === 1 ? '' : 's'} off ${ballsRemaining} ball${ballsRemaining === 1 ? '' : 's'}`}
                </span>
                <span className="mono">{chasePct}%</span>
              </div>
              <div className="chase-bar-track">
                <div className="chase-bar-fill" style={{ width: `${chasePct}%` }} />
              </div>
            </div>
          )}
        </div>

        {/* RIGHT: Bowling Team */}
        <div className="broadcast-side-card broadcast-side-bowling" aria-label="Bowling team panel">
          <div className="side-card-head">
            <TeamIdentity
              teamName={bowlingTeam}
              roleLabel="Bowling"
              size="md"
              isDemo={match.is_demo}
            />
            {scoreboard && sbMatchesActive && (
              <span className="extras-chip mono" title="Innings extras conceded">
                <Shield size={11} aria-hidden="true" />
                Ext <strong>{scoreboard.extras.total}</strong>
              </span>
            )}
          </div>

          {!activeBowlerName ? (
            <p className="side-empty-note">Waiting for opening bowler…</p>
          ) : (
            <div className="bowler-spotlight-card">
              <PlayerAvatar
                name={activeBowlerName}
                teamName={bowlingTeam}
                role="bowler"
                size="lg"
                isActive
              />
              <div className="bowler-spotlight-main">
                <div className="crease-batter-name-row">
                  <span className="crease-batter-name">{activeBowlerName}</span>
                  <span className="bowler-role-tag">
                    {overComplete ? 'Last Over' : 'Current Bowler'}
                  </span>
                </div>
                <div className="bowler-figures-grid mono">
                  <div>
                    <span>O</span>
                    <strong>{activeBowlerStats?.overs ?? '0.0'}</strong>
                  </div>
                  <div>
                    <span>M</span>
                    <strong>{activeBowlerStats?.maidens ?? 0}</strong>
                  </div>
                  <div>
                    <span>R</span>
                    <strong>{activeBowlerStats?.runs_conceded ?? 0}</strong>
                  </div>
                  <div>
                    <span>W</span>
                    <strong className="wicket-accent">{activeBowlerStats?.wickets ?? 0}</strong>
                  </div>
                  <div>
                    <span>Econ</span>
                    <strong>{(activeBowlerStats?.economy ?? 0).toFixed(2)}</strong>
                  </div>
                </div>
                {activeBowlerStats && (activeBowlerStats.wides > 0 || activeBowlerStats.no_balls > 0) && (
                  <span className="bowler-extras-meta mono">
                    WD: {activeBowlerStats.wides} · NB: {activeBowlerStats.no_balls}
                  </span>
                )}
              </div>
            </div>
          )}

          {otherBowlers.length > 0 && (
            <div className="other-bowlers-strip" aria-label="Other bowlers">
              {otherBowlers.map((bw) => (
                <div key={bw.bowler} className="other-bowler-chip">
                  <span className="other-bowler-name">{bw.bowler}</span>
                  <span className="mono other-bowler-fig">
                    {bw.wickets}/{bw.runs_conceded} ({bw.overs})
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Full-width Over & Recent Ball Ribbon */}
      <div className="over-ribbon">
        <div className="over-ribbon-group">
          <span className="over-ribbon-label">
            Over {currentOverNum}{' '}
            {thisOverBalls.length > 0 && (
              <span className="mono" style={{ color: 'var(--text-secondary)', marginLeft: 4 }}>
                ({thisOverRuns}r)
              </span>
            )}
          </span>
          {thisOverBalls.map((b) => (
            <span key={b.seq} className={miniPillClass(b)} title={describeDelivery(b)}>
              {getBallChipLabel(b)}
            </span>
          ))}
          {Array.from({
            length: Math.max(0, 6 - thisOverBalls.filter((b) => b.is_legal).length),
          }).map((_, i) => (
            <span key={`empty-${i}`} className="mini-pill mini-pill-empty" aria-hidden="true">
              ·
            </span>
          ))}
        </div>

        {lastTenBalls.length > 0 && (
          <div className="over-ribbon-group">
            <span className="over-ribbon-label">Recent</span>
            {lastTenBalls.map((b) => (
              <span key={`r-${b.seq}`} className={miniPillClass(b)} title={describeDelivery(b)}>
                {getBallChipLabel(b)}
              </span>
            ))}
          </div>
        )}
      </div>
    </section>
  )
}
