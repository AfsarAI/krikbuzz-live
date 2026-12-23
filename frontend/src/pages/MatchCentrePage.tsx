import { useEffect, useRef, useState, type KeyboardEvent } from 'react'
import {
  ClipboardList,
  MessageSquare,
  Radio,
  Sparkles,
  Target,
  Trophy,
} from 'lucide-react'
import { Link, useParams } from 'react-router-dom'

type MatchTabId = 'feed' | 'scorecard' | 'predict' | 'chat' | 'ask' | 'leaderboard'

interface TabDefinition {
  id: MatchTabId
  label: string
  icon: typeof Radio
  endpoint: string
  summary: string
  detail: string
}

const MATCH_TABS: TabDefinition[] = [
  {
    id: 'feed',
    label: 'Ball Feed',
    icon: Radio,
    endpoint: 'GET /api/matches/:id/balls?since=<seq> · WS /ws?matchId=<id>&since=<seq>',
    summary: 'No deliveries recorded yet',
    detail:
      'The ball-by-ball stream will render monotonically sequenced deliveries from PostgreSQL with replay-before-live handoff once the scoring engine and simulator slices are implemented.',
  },
  {
    id: 'scorecard',
    label: 'Scorecard',
    icon: ClipboardList,
    endpoint: 'GET /api/matches/:id/scoreboard',
    summary: 'Scorecard awaits persisted deliveries',
    detail:
      'Batting totals, bowling figures, extras breakdown, and legal-ball over math (X.Y) will be derived strictly from stored delivery rows rather than client-side estimates.',
  },
  {
    id: 'predict',
    label: 'Predict',
    icon: Target,
    endpoint: 'POST /api/matches/:id/predictions',
    summary: 'Over predictions not yet active',
    detail:
      'Authenticated fans will pick run buckets (0-5, 6-10, 11+) prior to ball 1 of an over. Locking and duplicate prevention are enforced inside PostgreSQL transactions.',
  },
  {
    id: 'chat',
    label: 'Chat',
    icon: MessageSquare,
    endpoint: 'POST /api/matches/:id/chat',
    summary: 'Fan chat awaits auth & moderation',
    detail:
      'Approved messages will broadcast over WebSocket with a server-enforced 5 messages / 10 seconds rate limit (HTTP 429) and AI moderation blocking abuse with HTTP 422.',
  },
  {
    id: 'ask',
    label: 'Ask AI',
    icon: Sparkles,
    endpoint: 'POST /api/matches/:id/ask',
    summary: 'Ask the Match awaits stored match facts',
    detail:
      'Questions will pass through scope classification, parameterized SQL aggregation, constrained LLM phrasing, and numeric verification—refusing anything the stored data cannot answer.',
  },
  {
    id: 'leaderboard',
    label: 'Board',
    icon: Trophy,
    endpoint: 'GET /api/matches/:id/leaderboard',
    summary: 'No scored predictions yet',
    detail:
      'Fans earn 10 points for an exact bucket, 3 points for an adjacent bucket, and 0 otherwise. Ties break deterministically by exact hits, adjacent hits, and earliest timestamp.',
  },
]

export function MatchCentrePage() {
  const { id = 'demo' } = useParams<{ id: string }>()
  const [activeTab, setActiveTab] = useState<MatchTabId>('feed')
  const tabRefs = useRef<Partial<Record<MatchTabId, HTMLButtonElement | null>>>({})

  useEffect(() => {
    document.title = `Match ${id} — Krikbuzz Live`
  }, [id])

  const currentTab = MATCH_TABS.find((tab) => tab.id === activeTab) ?? MATCH_TABS[0]
  const TabIcon = currentTab.icon

  const handleKeyDown = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    let nextIndex: number | null = null
    if (event.key === 'ArrowRight') {
      nextIndex = (index + 1) % MATCH_TABS.length
    } else if (event.key === 'ArrowLeft') {
      nextIndex = (index - 1 + MATCH_TABS.length) % MATCH_TABS.length
    } else if (event.key === 'Home') {
      nextIndex = 0
    } else if (event.key === 'End') {
      nextIndex = MATCH_TABS.length - 1
    }

    if (nextIndex !== null) {
      event.preventDefault()
      const target = MATCH_TABS[nextIndex]
      setActiveTab(target.id)
      tabRefs.current[target.id]?.focus()
    }
  }

  return (
    <div className="container">
      <section className="scoreboard-banner" aria-label="Match scoreboard shell">
        <div>
          <p className="match-label">Match ID: {id} · Foundation Shell</p>
          <h1 className="match-teams">IND XI vs AUS XI — Demo Slot</h1>
          <p style={{ marginTop: 8, fontSize: '0.9rem' }}>
            Score values are intentionally blank until the database schema, scoring engine, and
            simulator slices are implemented.
          </p>
        </div>

        <div style={{ textAlign: 'left' }}>
          <span className="badge badge-warn">Awaiting Simulator Slice</span>
          <div className="score-readout" style={{ marginTop: 10 }}>
            <span className="score-big">--/--</span>
            <span className="score-overs">(0.0 ov · CRR --.--)</span>
          </div>
        </div>
      </section>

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
        id={`match-panel-${currentTab.id}`}
        role="tabpanel"
        aria-labelledby={`match-tab-${currentTab.id}`}
        className="tabpanel surface"
      >
        <div className="empty-state">
          <span className="empty-icon" aria-hidden="true">
            <TabIcon size={22} />
          </span>
          <h2 className="empty-title">{currentTab.summary}</h2>
          <p className="empty-text">{currentTab.detail}</p>
          <code
            style={{
              fontSize: '0.78rem',
              color: 'var(--accent-emerald-bright)',
              background: 'var(--bg-canvas)',
              padding: '6px 12px',
              borderRadius: '6px',
              border: '1px solid var(--border-subtle)',
            }}
          >
            {currentTab.endpoint}
          </code>
          <div style={{ marginTop: 8 }}>
            <Link id="match-check-system" to="/system" className="btn btn-secondary btn-sm">
              Check Backend Readiness
            </Link>
          </div>
        </div>
      </section>
    </div>
  )
}
