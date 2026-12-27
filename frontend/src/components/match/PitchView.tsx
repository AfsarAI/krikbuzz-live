import { useMemo, useState } from 'react'
import { Info } from 'lucide-react'
import type { BallEvent } from '../../types/api'
import { PlayerAvatar } from './PlayerAvatar'

interface PitchViewProps {
  balls: BallEvent[]
  battingTeam: string
  bowlingTeam: string
  describeDelivery: (ball: BallEvent) => string
}

interface ProjectedBall {
  ball: BallEvent
  endX: number
  endY: number
  color: string
  strokeWidth: number
  radius: number
  label: string
  isBoundary: boolean
}

const CX = 240
const CY = 240
const BOUNDARY_R = 208
const INNER_R = 94
// Striker crease near lower end of the vertical clay pitch
const ORIGIN_X = CX
const ORIGIN_Y = CY + 36

function hashAngle(seed: number): number {
  // Deterministic pseudo-random angle from delivery seq so rays never jump on re-render
  const x = Math.sin(seed * 12.9898 + 78.233) * 43758.5453
  return (x - Math.floor(x)) * Math.PI * 2
}

function projectDelivery(ball: BallEvent): ProjectedBall {
  const angle = hashAngle(ball.seq * 31 + ball.over * 7 + ball.delivery_in_over * 13)
  let dist: number
  let color: string
  let strokeWidth: number
  let radius: number
  let label: string
  let isBoundary = false

  if (ball.is_wicket) {
    dist = 24 + ((ball.seq * 17) % 116)
    color = '#ef4444'
    strokeWidth = 2.8
    radius = 6.5
    label = 'W'
  } else if (ball.extras_type === 'wide' || ball.extras_type === 'no_ball') {
    dist = 46 + ((ball.seq * 11) % 36)
    color = '#f59e0b'
    strokeWidth = 2.0
    radius = 4.8
    label = ball.extras_type === 'wide' ? 'WD' : 'NB'
  } else if (ball.extras_type === 'bye' || ball.extras_type === 'leg_bye') {
    dist = 54 + ((ball.seq * 13) % 42)
    color = '#f59e0b'
    strokeWidth = 1.9
    radius = 4.5
    label = ball.extras_type === 'bye' ? `${ball.extra_runs}B` : `${ball.extra_runs}LB`
  } else if (ball.batter_runs === 6) {
    dist = BOUNDARY_R + 4
    color = '#38bdf8'
    strokeWidth = 2.8
    radius = 6
    label = '6'
    isBoundary = true
  } else if (ball.batter_runs === 4) {
    dist = BOUNDARY_R - 4
    color = '#eab308'
    strokeWidth = 2.5
    radius = 5.4
    label = '4'
    isBoundary = true
  } else if (ball.batter_runs === 3) {
    dist = 160 + ((ball.seq * 9) % 24)
    color = '#4ade80'
    strokeWidth = 2.2
    radius = 4.2
    label = '3'
  } else if (ball.batter_runs === 2) {
    dist = 122 + ((ball.seq * 7) % 34)
    color = '#86efac'
    strokeWidth = 1.9
    radius = 4
    label = '2'
  } else if (ball.batter_runs === 1) {
    dist = 72 + ((ball.seq * 13) % 46)
    color = '#d1fae5'
    strokeWidth = 1.7
    radius = 3.6
    label = '1'
  } else {
    dist = 30 + ((ball.seq * 5) % 28)
    color = 'rgba(226, 238, 230, 0.44)'
    strokeWidth = 1.3
    radius = 2.9
    label = '•'
  }

  // Clamp coordinates softly inside the SVG canvas
  const rawX = ORIGIN_X + Math.cos(angle) * dist
  const rawY = ORIGIN_Y + Math.sin(angle) * dist
  const dx = rawX - CX
  const dy = rawY - CY
  const fromCenter = Math.hypot(dx, dy)
  const maxR = ball.batter_runs === 6 ? BOUNDARY_R + 2 : BOUNDARY_R - 8
  const scale = fromCenter > maxR ? maxR / fromCenter : 1

  return {
    ball,
    endX: CX + dx * scale,
    endY: CY + dy * scale,
    color,
    strokeWidth,
    radius,
    label,
    isBoundary,
  }
}

export function PitchView({ balls, battingTeam, bowlingTeam, describeDelivery }: PitchViewProps) {
  const [selectedSeq, setSelectedSeq] = useState<number | null>(null)
  const [showFilter, setShowFilter] = useState<'all' | 'boundaries' | 'wickets' | 'extras'>('all')

  // Focus on the current/latest 36 deliveries so the field stays sharp and legible
  const recentBalls = useMemo(() => balls.slice(0, 36), [balls])

  const filteredBalls = useMemo(
    () =>
      recentBalls.filter((b) => {
        if (showFilter === 'boundaries') return b.batter_runs === 4 || b.batter_runs === 6
        if (showFilter === 'wickets') return b.is_wicket
        if (showFilter === 'extras') return b.extras_type !== 'none'
        return true
      }),
    [recentBalls, showFilter],
  )

  const projected = useMemo(() => {
    // Render older balls first so the latest ball sits crisply on top
    return filteredBalls.slice().reverse().map(projectDelivery)
  }, [filteredBalls])

  const counts = useMemo(
    () => ({
      all: recentBalls.length,
      boundaries: recentBalls.filter((b) => b.batter_runs === 4 || b.batter_runs === 6).length,
      wickets: recentBalls.filter((b) => b.is_wicket).length,
      extras: recentBalls.filter((b) => b.extras_type !== 'none').length,
    }),
    [recentBalls],
  )

  const groupedOvers = useMemo(() => {
    const groups: Array<{
      key: string
      over: number
      cycle: number
      innings: number
      runs: number
      wickets: number
      balls: BallEvent[]
    }> = []
    const byKey = new Map<string, (typeof groups)[number]>()
    for (const ball of filteredBalls) {
      const key = `${ball.cycle}-${ball.innings}-${ball.over}`
      let group = byKey.get(key)
      if (!group) {
        group = {
          key,
          over: ball.over,
          cycle: ball.cycle,
          innings: ball.innings,
          runs: 0,
          wickets: 0,
          balls: [],
        }
        byKey.set(key, group)
        groups.push(group)
      }
      group.runs += ball.total_runs
      if (ball.is_wicket) group.wickets += 1
      group.balls.push(ball)
    }
    return groups
  }, [filteredBalls])

  const latestBall = filteredBalls[0] ?? recentBalls[0] ?? null
  const activeBall = useMemo(() => {
    if (selectedSeq !== null) {
      const found = recentBalls.find((b) => b.seq === selectedSeq)
      if (found) return found
    }
    return latestBall
  }, [latestBall, recentBalls, selectedSeq])

  const activeProjected = useMemo(
    () => (activeBall ? projectDelivery(activeBall) : null),
    [activeBall],
  )

  return (
    <div className="pitch-layout pitch-layout-wide">
      <div className="pitch-canvas-card">
        <div className="pitch-header">
          <div>
            <h2 className="pitch-title">Pitch &amp; Shot View</h2>
            <p className="pitch-subtitle">
              {battingTeam} batting vs {bowlingTeam} · latest {recentBalls.length} deliveries
            </p>
          </div>
          <div className="filter-row" role="group" aria-label="Filter pitch markers" style={{ marginBottom: 0 }}>
            {(
              [
                { id: 'all', label: `All (${counts.all})` },
                { id: 'boundaries', label: `4s/6s (${counts.boundaries})` },
                { id: 'wickets', label: `W (${counts.wickets})` },
                { id: 'extras', label: `Ext (${counts.extras})` },
              ] as const
            ).map((opt) => (
              <button
                key={opt.id}
                type="button"
                className={`filter-pill${showFilter === opt.id ? ' active' : ''}`}
                onClick={() => setShowFilter(opt.id)}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        <div className="pitch-svg-stage">
          <div className="pitch-svg-wrap">
            <svg
              viewBox="0 0 480 480"
              className="pitch-svg"
              role="img"
              aria-label={`Interactive cricket ground showing ${projected.length} recent deliveries (illustrative deterministic positions)`}
            >
              <defs>
                <clipPath id="ground-clip">
                  <circle cx={CX} cy={CY} r={BOUNDARY_R} />
                </clipPath>
                <radialGradient id="stadium-vig" cx="50%" cy="50%" r="55%">
                  <stop offset="65%" stopColor="rgba(0,0,0,0)" />
                  <stop offset="100%" stopColor="rgba(4,16,10,0.48)" />
                </radialGradient>
                <filter id="marker-glow" x="-40%" y="-40%" width="180%" height="180%">
                  <feGaussianBlur stdDeviation="2.5" result="blur" />
                  <feMerge>
                    <feMergeNode in="blur" />
                    <feMergeNode in="SourceGraphic" />
                  </feMerge>
                </filter>
              </defs>

              {/* Outer turf surround */}
              <circle cx={CX} cy={CY} r={230} fill="#102b1d" stroke="rgba(154,198,173,0.18)" strokeWidth="1" />

              {/* Mowed grass alternating stripes clipped to boundary */}
              <g clipPath="url(#ground-clip)">
                {Array.from({ length: 14 }).map((_, i) => (
                  <rect
                    key={i}
                    x={CX - BOUNDARY_R + i * 30}
                    y={CY - BOUNDARY_R}
                    width={30}
                    height={BOUNDARY_R * 2}
                    fill={i % 2 === 0 ? 'var(--cricket-turf-light)' : 'var(--cricket-turf-dark)'}
                  />
                ))}
                <circle cx={CX} cy={CY} r={BOUNDARY_R} fill="url(#stadium-vig)" />
              </g>

              {/* Boundary rope */}
              <circle
                cx={CX}
                cy={CY}
                r={BOUNDARY_R}
                fill="none"
                stroke="rgba(243,247,244,0.88)"
                strokeWidth="2.8"
              />

              {/* 30-yard fielding restriction circle */}
              <circle
                cx={CX}
                cy={CY}
                r={INNER_R}
                fill="none"
                stroke="rgba(243,247,244,0.44)"
                strokeWidth="1.5"
                strokeDasharray="6 6"
              />

              {/* Authentic 22-yard clay pitch */}
              <rect
                x={CX - 14}
                y={CY - 50}
                width={28}
                height={100}
                rx={3}
                fill="var(--cricket-pitch-clay)"
                stroke="var(--cricket-pitch-edge)"
                strokeWidth="1"
              />
              {/* Crease markings */}
              <line x1={CX - 22} y1={CY - 36} x2={CX + 22} y2={CY - 36} stroke="#f3f7f4" strokeWidth="1.3" />
              <line x1={CX - 22} y1={CY + 36} x2={CX + 22} y2={CY + 36} stroke="#f3f7f4" strokeWidth="1.3" />
              {/* Stumps */}
              <circle cx={CX - 4.5} cy={CY - 44} r={1.7} fill="#3f2d14" />
              <circle cx={CX} cy={CY - 44} r={1.7} fill="#3f2d14" />
              <circle cx={CX + 4.5} cy={CY - 44} r={1.7} fill="#3f2d14" />
              <circle cx={CX - 4.5} cy={CY + 44} r={1.7} fill="#3f2d14" />
              <circle cx={CX} cy={CY + 44} r={1.7} fill="#3f2d14" />
              <circle cx={CX + 4.5} cy={CY + 44} r={1.7} fill="#3f2d14" />

              {/* Delivery / shot rays */}
              {projected.map((p) => {
                const isSelected = activeBall?.seq === p.ball.seq
                const opacity = isSelected ? 1 : p.isBoundary || p.ball.is_wicket ? 0.78 : 0.42
                return (
                  <g
                    key={p.ball.seq}
                    className="pitch-ray-group"
                    role="button"
                    tabIndex={0}
                    aria-label={`${p.ball.overs_display} ${p.ball.bowler} to ${p.ball.batter}: ${p.label}`}
                    onClick={() => setSelectedSeq(p.ball.seq)}
                    onMouseEnter={() => setSelectedSeq(p.ball.seq)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault()
                        setSelectedSeq(p.ball.seq)
                      }
                    }}
                  >
                    <line
                      x1={ORIGIN_X}
                      y1={ORIGIN_Y}
                      x2={p.endX}
                      y2={p.endY}
                      stroke={isSelected ? '#ffffff' : p.color}
                      strokeWidth={isSelected ? 3.4 : p.strokeWidth}
                      strokeLinecap="round"
                      opacity={opacity}
                    />
                    {isSelected && (
                      <circle
                        cx={p.endX}
                        cy={p.endY}
                        r={p.radius + 7}
                        fill="none"
                        stroke={p.color}
                        strokeWidth={1.8}
                        opacity={0.75}
                      />
                    )}
                    <circle
                      cx={p.endX}
                      cy={p.endY}
                      r={isSelected ? p.radius + 2.5 : p.radius}
                      fill={p.color}
                      stroke={isSelected ? '#ffffff' : 'rgba(7,20,14,0.85)'}
                      strokeWidth={isSelected ? 2 : 1.2}
                      opacity={isSelected ? 1 : 0.94}
                      filter={isSelected || p.ball.is_wicket ? 'url(#marker-glow)' : undefined}
                    />
                  </g>
                )
              })}

              {/* Striker dot */}
              <circle cx={ORIGIN_X} cy={ORIGIN_Y} r={5} fill="#0b1f15" stroke="#ffffff" strokeWidth="2" />
            </svg>
          </div>
        </div>

        {/* Active delivery spotlight bar */}
        {activeBall && activeProjected && (
          <div className="pitch-spotlight">
            <span
              className="pitch-spotlight-dot"
              style={{ background: activeProjected.color }}
              aria-hidden="true"
            >
              {activeProjected.label}
            </span>
            <div className="pitch-spotlight-matchup-avatars">
              <PlayerAvatar name={activeBall.bowler} teamName={bowlingTeam} role="bowler" size="sm" />
              <PlayerAvatar name={activeBall.batter} teamName={battingTeam} role="batter" size="sm" isStriker />
            </div>
            <div className="pitch-spotlight-body">
              <div className="pitch-spotlight-meta">
                <span className="mono">{activeBall.overs_display} ov</span>
                <span>
                  {activeBall.bowler} to {activeBall.batter}
                </span>
                <span className="mono">
                  {activeBall.score.runs}/{activeBall.score.wickets}
                </span>
                {activeBall.commentary_source && (
                  <span
                    className={`ball-commentary-tag${
                      activeBall.commentary_source === 'llm' ||
                      activeBall.commentary_source === 'cached_llm'
                        ? ' ball-commentary-ai'
                        : ''
                    }`}
                  >
                    {activeBall.commentary_source === 'llm'
                      ? 'AI'
                      : activeBall.commentary_source === 'cached_llm'
                        ? 'Cached AI'
                        : 'Template'}
                  </span>
                )}
              </div>
              <p className="pitch-spotlight-text">
                {activeBall.commentary ?? describeDelivery(activeBall)}
              </p>
            </div>
          </div>
        )}

        <div className="pitch-legend">
          <span>
            <i style={{ background: 'rgba(226,238,230,0.6)' }} /> Dot
          </span>
          <span>
            <i style={{ background: '#d1fae5' }} /> 1–3
          </span>
          <span>
            <i style={{ background: '#eab308' }} /> Four
          </span>
          <span>
            <i style={{ background: '#38bdf8' }} /> Six
          </span>
          <span>
            <i style={{ background: '#ef4444' }} /> Wicket
          </span>
          <span>
            <i style={{ background: '#f59e0b' }} /> Extra
          </span>
        </div>

        <p className="pitch-honesty-note">
          <Info size={13} aria-hidden="true" />
          Illustrative geometry derived deterministically from live delivery outcomes (no Hawk-Eye
          shot-angle or pitch-map coordinates are supplied by the scoring API).
        </p>
      </div>

      {/* Integrated Over-Grouped Commentary Rail beside Pitch */}
      <aside className="pitch-commentary-rail" aria-label="Live commentary alongside pitch">
        <div className="pitch-comm-header">
          <div>
            <h3>Live Commentary</h3>
            <span className="pitch-subtitle" style={{ display: 'block' }}>
              Click any delivery to highlight on field
            </span>
          </div>
          <span className="mono muted" style={{ fontSize: 12 }}>
            {filteredBalls.length} shown
          </span>
        </div>
        {groupedOvers.length === 0 ? (
          <p className="muted" style={{ padding: '24px 0', textAlign: 'center' }}>
            {recentBalls.length === 0
              ? 'Waiting for live deliveries from the simulator…'
              : 'No deliveries match the active filter.'}
          </p>
        ) : (
          <div className="pitch-comm-groups">
            {groupedOvers.map((group) => (
              <div key={group.key} className="comm-over-group">
                <div className="comm-over-group-header">
                  <span className="mono">
                    <strong>Over {group.over}</strong> · Inn {group.innings}
                  </span>
                  <span className="mono muted">
                    {group.runs} run{group.runs === 1 ? '' : 's'}
                    {group.wickets > 0 ? ` · ${group.wickets}W` : ''}
                  </span>
                </div>
                <ul className="pitch-comm-list">
                  {group.balls.map((ball) => {
                    const p = projectDelivery(ball)
                    const selected = activeBall?.seq === ball.seq
                    return (
                      <li key={ball.seq}>
                        <button
                          type="button"
                          className={`pitch-comm-item${selected ? ' selected' : ''}`}
                          onClick={() => setSelectedSeq(ball.seq)}
                        >
                          <span
                            className="pitch-comm-badge"
                            style={{
                              background:
                                ball.batter_runs === 4
                                  ? 'var(--cricket-four)'
                                  : ball.batter_runs === 6
                                    ? 'var(--cricket-six)'
                                    : ball.is_wicket
                                      ? 'var(--cricket-wicket)'
                                      : ball.extras_type !== 'none'
                                        ? 'var(--cricket-extra)'
                                        : 'rgba(154,198,173,0.18)',
                              color:
                                ball.batter_runs === 4 ||
                                ball.batter_runs === 6 ||
                                ball.is_wicket ||
                                ball.extras_type !== 'none'
                                  ? '#06140d'
                                  : 'var(--text-primary)',
                            }}
                          >
                            {p.label}
                          </span>
                          <div className="pitch-comm-body">
                            <div className="pitch-comm-meta">
                              <span className="mono">{ball.overs_display}</span>
                              <span>
                                {ball.bowler} → {ball.batter}
                              </span>
                            </div>
                            <p>{ball.commentary ?? describeDelivery(ball)}</p>
                          </div>
                        </button>
                      </li>
                    )
                  })}
                </ul>
              </div>
            ))}
          </div>
        )}
      </aside>
    </div>
  )
}
