import { useMemo, useState } from 'react'
import { Info } from 'lucide-react'
import type { BallEvent } from '../../types/api'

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

const CX = 220
const CY = 220
const BOUNDARY_R = 192
const INNER_R = 86
// Striker crease near lower end of the vertical clay pitch
const ORIGIN_X = CX
const ORIGIN_Y = CY + 34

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
    dist = 22 + ((ball.seq * 17) % 108)
    color = '#ef4444'
    strokeWidth = 2.6
    radius = 6
    label = 'W'
  } else if (ball.extras_type === 'wide' || ball.extras_type === 'no_ball') {
    dist = 42 + ((ball.seq * 11) % 34)
    color = '#f59e0b'
    strokeWidth = 1.8
    radius = 4.5
    label = ball.extras_type === 'wide' ? 'WD' : 'NB'
  } else if (ball.batter_runs === 6) {
    dist = BOUNDARY_R + 4
    color = '#38bdf8'
    strokeWidth = 2.6
    radius = 5.5
    label = '6'
    isBoundary = true
  } else if (ball.batter_runs === 4) {
    dist = BOUNDARY_R - 4
    color = '#eab308'
    strokeWidth = 2.3
    radius = 5
    label = '4'
    isBoundary = true
  } else if (ball.batter_runs === 3) {
    dist = 148 + ((ball.seq * 9) % 24)
    color = '#4ade80'
    strokeWidth = 2.0
    radius = 4
    label = '3'
  } else if (ball.batter_runs === 2) {
    dist = 112 + ((ball.seq * 7) % 32)
    color = '#86efac'
    strokeWidth = 1.8
    radius = 3.8
    label = '2'
  } else if (ball.batter_runs === 1) {
    dist = 66 + ((ball.seq * 13) % 44)
    color = '#d1fae5'
    strokeWidth = 1.6
    radius = 3.5
    label = '1'
  } else {
    dist = 28 + ((ball.seq * 5) % 26)
    color = 'rgba(226, 238, 230, 0.42)'
    strokeWidth = 1.2
    radius = 2.8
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
  const [showFilter, setShowFilter] = useState<'all' | 'boundaries' | 'wickets'>('all')

  // Focus on the current/latest 36 deliveries so the field stays sharp and legible
  const recentBalls = useMemo(() => balls.slice(0, 36), [balls])

  const projected = useMemo(() => {
    const filtered = recentBalls.filter((b) => {
      if (showFilter === 'boundaries') return b.batter_runs === 4 || b.batter_runs === 6
      if (showFilter === 'wickets') return b.is_wicket
      return true
    })
    // Render older balls first so the latest ball sits crisply on top
    return filtered.slice().reverse().map(projectDelivery)
  }, [recentBalls, showFilter])

  const latestBall = recentBalls[0] ?? null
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
    <div className="pitch-layout">
      <div className="pitch-canvas-card">
        <div className="pitch-header">
          <div>
            <h2 className="pitch-title">Pitch &amp; Shot View</h2>
            <p className="pitch-subtitle">
              {battingTeam} batting vs {bowlingTeam} · last {recentBalls.length} balls
            </p>
          </div>
          <div className="filter-row" role="group" aria-label="Filter pitch markers">
            {(
              [
                { id: 'all', label: 'All' },
                { id: 'boundaries', label: '4s / 6s' },
                { id: 'wickets', label: 'Wickets' },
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

        <div className="pitch-svg-wrap">
          <svg
            viewBox="0 0 440 440"
            className="pitch-svg"
            role="img"
            aria-label={`Interactive cricket ground showing ${projected.length} recent deliveries`}
          >
            <defs>
              <clipPath id="ground-clip">
                <circle cx={CX} cy={CY} r={BOUNDARY_R} />
              </clipPath>
              <radialGradient id="stadium-vig" cx="50%" cy="50%" r="55%">
                <stop offset="65%" stopColor="rgba(0,0,0,0)" />
                <stop offset="100%" stopColor="rgba(4,16,10,0.42)" />
              </radialGradient>
            </defs>

            {/* Outer turf surround */}
            <circle cx={CX} cy={CY} r={212} fill="#123121" />

            {/* Mowed grass alternating stripes clipped to boundary */}
            <g clipPath="url(#ground-clip)">
              {Array.from({ length: 12 }).map((_, i) => (
                <rect
                  key={i}
                  x={CX - BOUNDARY_R + i * 32}
                  y={CY - BOUNDARY_R}
                  width={32}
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
              strokeWidth="2.5"
            />

            {/* 30-yard fielding restriction circle */}
            <circle
              cx={CX}
              cy={CY}
              r={INNER_R}
              fill="none"
              stroke="rgba(243,247,244,0.42)"
              strokeWidth="1.4"
              strokeDasharray="6 6"
            />

            {/* Authentic 22-yard clay pitch */}
            <rect
              x={CX - 13}
              y={CY - 46}
              width={26}
              height={92}
              rx={3}
              fill="var(--cricket-pitch-clay)"
              stroke="var(--cricket-pitch-edge)"
              strokeWidth="1"
            />
            {/* Crease markings */}
            <line x1={CX - 20} y1={CY - 34} x2={CX + 20} y2={CY - 34} stroke="#f3f7f4" strokeWidth="1.2" />
            <line x1={CX - 20} y1={CY + 34} x2={CX + 20} y2={CY + 34} stroke="#f3f7f4" strokeWidth="1.2" />
            {/* Stumps */}
            <circle cx={CX - 4} cy={CY - 41} r={1.6} fill="#3f2d14" />
            <circle cx={CX} cy={CY - 41} r={1.6} fill="#3f2d14" />
            <circle cx={CX + 4} cy={CY - 41} r={1.6} fill="#3f2d14" />
            <circle cx={CX - 4} cy={CY + 41} r={1.6} fill="#3f2d14" />
            <circle cx={CX} cy={CY + 41} r={1.6} fill="#3f2d14" />
            <circle cx={CX + 4} cy={CY + 41} r={1.6} fill="#3f2d14" />

            {/* Delivery / shot rays */}
            {projected.map((p) => {
              const isSelected = activeBall?.seq === p.ball.seq
              const opacity = isSelected ? 1 : p.isBoundary || p.ball.is_wicket ? 0.72 : 0.36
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
                    strokeWidth={isSelected ? 3.2 : p.strokeWidth}
                    strokeLinecap="round"
                    opacity={opacity}
                  />
                  <circle
                    cx={p.endX}
                    cy={p.endY}
                    r={isSelected ? p.radius + 2.5 : p.radius}
                    fill={p.color}
                    stroke={isSelected ? '#ffffff' : 'rgba(7,20,14,0.85)'}
                    strokeWidth={isSelected ? 2 : 1.2}
                    opacity={isSelected ? 1 : 0.9}
                  />
                </g>
              )
            })}

            {/* Striker dot */}
            <circle cx={ORIGIN_X} cy={ORIGIN_Y} r={4.5} fill="#0b1f15" stroke="#ffffff" strokeWidth="1.8" />
          </svg>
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
            <div className="pitch-spotlight-body">
              <div className="pitch-spotlight-meta">
                <span className="mono">{activeBall.overs_display} ov</span>
                <span>
                  {activeBall.bowler} to {activeBall.batter}
                </span>
                <span className="mono">
                  {activeBall.score.runs}/{activeBall.score.wickets}
                </span>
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
          tracking coordinates in the scoring API).
        </p>
      </div>

      {/* Integrated Commentary Rail beside Pitch */}
      <aside className="pitch-commentary-rail" aria-label="Live commentary alongside pitch">
        <div className="pitch-comm-header">
          <h3>Live Commentary</h3>
          <span className="mono muted">{recentBalls.length} balls</span>
        </div>
        {recentBalls.length === 0 ? (
          <p className="muted" style={{ padding: '16px 0' }}>
            Waiting for live deliveries from the simulator…
          </p>
        ) : (
          <ul className="pitch-comm-list">
            {recentBalls.slice(0, 18).map((ball) => {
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
        )}
      </aside>
    </div>
  )
}
