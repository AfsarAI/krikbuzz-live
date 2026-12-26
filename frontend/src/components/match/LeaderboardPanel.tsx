import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { AlertTriangle, ChevronLeft, ChevronRight, RefreshCw, Trophy, WifiOff } from 'lucide-react'
import { fetchLeaderboard, fetchMyPredictions } from '../../api/predictions'
import { useAuth } from '../../context/AuthContext'
import type { StreamConnectionState } from '../../hooks/useMatchStream'
import type { MatchDetail } from '../../types/api'

export interface LeaderboardPanelProps {
  match: MatchDetail
  connectionState: StreamConnectionState
}

type LeaderboardScope = 'all' | 'cycle'

const PAGE_SIZE = 25
const MAX_OFFSET = 1000

function staleNoticeText(state: StreamConnectionState): string | null {
  switch (state) {
    case 'offline':
      return 'Offline — showing last loaded standings. Live updates resume when reconnected.'
    case 'reconnecting':
      return 'Reconnecting — standings may briefly lag behind live over settlements.'
    case 'error':
      return 'Live connection interrupted — showing last fetched standings.'
    default:
      return null
  }
}

export function LeaderboardPanel({ match, connectionState }: LeaderboardPanelProps) {
  const { user, token, isAuthenticated } = useAuth()
  const [scope, setScope] = useState<LeaderboardScope>('all')
  const selectedCycle = scope === 'cycle' ? match.current_cycle : undefined
  const scopeKey = `${match.id}:${scope === 'all' ? 'all' : `cycle-${match.current_cycle}`}`
  const [pagination, setPagination] = useState<{ scopeKey: string; offset: number }>({
    scopeKey,
    offset: 0,
  })
  const offset = pagination.scopeKey === scopeKey ? pagination.offset : 0

  const leaderboardQuery = useQuery({
    queryKey: ['leaderboard', match.id, selectedCycle ?? 'all', PAGE_SIZE, offset],
    queryFn: ({ signal }) =>
      fetchLeaderboard(match.id, {
        cycle: selectedCycle,
        limit: PAGE_SIZE,
        offset,
        signal,
      }),
    retry: 1,
  })

  const mySummaryQuery = useQuery({
    queryKey: ['predictions', 'me', match.id, user?.id, selectedCycle ?? 'all'],
    queryFn: ({ signal }) =>
      fetchMyPredictions(match.id, token!, {
        cycle: selectedCycle,
        limit: selectedCycle === undefined ? 50 : 1,
        signal,
      }),
    enabled: isAuthenticated && Boolean(token),
    retry: 1,
  })

  const data = leaderboardQuery.data ?? null
  const entries = data?.leaderboard ?? []
  const totalRanked = data?.total_ranked ?? 0
  const staleNotice = staleNoticeText(connectionState)
  const mySummary = mySummaryQuery.data?.summary ?? null

  const rangeStart = entries.length > 0 ? offset + 1 : 0
  const rangeEnd = offset + entries.length
  const showPagination = totalRanked > PAGE_SIZE || offset > 0
  const hasPrev = offset > 0
  const nextOffset = offset + PAGE_SIZE
  const hasNext = nextOffset < totalRanked && nextOffset <= MAX_OFFSET
  const hitOffsetCap = totalRanked > MAX_OFFSET + PAGE_SIZE && !hasNext

  const handleScopeChange = (nextScope: LeaderboardScope) => {
    setScope(nextScope)
    const nextKey = `${match.id}:${nextScope === 'all' ? 'all' : `cycle-${match.current_cycle}`}`
    setPagination({ scopeKey: nextKey, offset: 0 })
  }

  return (
    <div className="leaderboard-panel">
      <div className="leaderboard-toolbar">
        <div className="filter-row" role="group" aria-label="Leaderboard scope" style={{ marginBottom: 0 }}>
          <button
            type="button"
            className={`filter-pill${scope === 'all' ? ' active' : ''}`}
            aria-pressed={scope === 'all'}
            onClick={() => handleScopeChange('all')}
          >
            All Cycles
          </button>
          <button
            type="button"
            className={`filter-pill${scope === 'cycle' ? ' active' : ''}`}
            aria-pressed={scope === 'cycle'}
            onClick={() => handleScopeChange('cycle')}
          >
            Cycle {match.current_cycle}
          </button>
        </div>

        <span className="form-hint mono">
          {scope === 'all' ? 'Cumulative points' : `Cycle ${match.current_cycle} only`}
          {totalRanked > 0 ? ` · ${totalRanked} ranked` : ''}
        </span>
      </div>

      {isAuthenticated && (
        <div className="leaderboard-user-callout" role="status" aria-live="polite">
          <div>
            <span className="metric-label">
              {scope === 'all' ? 'Your standing (All Cycles)' : `Your standing (Cycle ${match.current_cycle})`}
            </span>
            <p className="leaderboard-user-points">
              Your points:{' '}
              <strong className="mono">
                {mySummaryQuery.isLoading ? '…' : mySummary ? mySummary.total_points : '—'}
              </strong>
            </p>
          </div>
          {mySummary && (
            <p className="leaderboard-user-meta mono">
              {mySummary.exact_hits} exact · {mySummary.adjacent_hits} adj ·{' '}
              {mySummary.predictions_scored} scored
            </p>
          )}
        </div>
      )}

      {staleNotice && (
        <div className="alert alert-warn" role="status" aria-live="polite">
          <WifiOff size={16} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
          <span>{staleNotice}</span>
        </div>
      )}

      {leaderboardQuery.isLoading && !data ? (
        <div className="empty-state" role="status" aria-live="polite">
          <span className="empty-icon" aria-hidden="true">
            <RefreshCw size={20} className="spin" />
          </span>
          <p className="empty-text">Loading leaderboard…</p>
        </div>
      ) : leaderboardQuery.isError && !data ? (
        <div className="alert alert-error" role="alert">
          <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
          <div className="alert-inline-row">
            <span>
              {leaderboardQuery.error instanceof Error
                ? leaderboardQuery.error.message
                : 'Unable to load the leaderboard.'}
            </span>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => void leaderboardQuery.refetch()}
            >
              Retry
            </button>
          </div>
        </div>
      ) : (
        <>
          {leaderboardQuery.isError && data && (
            <div className="alert alert-error" role="alert">
              <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
              <div className="alert-inline-row">
                <span>Unable to refresh standings — showing last loaded leaderboard.</span>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => void leaderboardQuery.refetch()}
                >
                  Retry
                </button>
              </div>
            </div>
          )}

          {entries.length === 0 ? (
            <div className="empty-state">
              <span className="empty-icon" aria-hidden="true">
                <Trophy size={20} />
              </span>
              <h2 className="empty-title">No scored predictions yet</h2>
              <p className="empty-text">
                {scope === 'cycle'
                  ? `No scored predictions in Cycle ${match.current_cycle} yet — predict an over or switch to All Cycles.`
                  : 'No scored predictions yet — predict an over to appear here!'}
              </p>
              {offset > 0 && (
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => setPagination({ scopeKey, offset: 0 })}
                >
                  Back to page 1
                </button>
              )}
            </div>
          ) : (
            <div className="leaderboard-table-wrap">
              <table className="leaderboard-table" aria-label="Match prediction leaderboard">
                <thead>
                  <tr>
                    <th className="lb-col-rank">Rank</th>
                    <th className="lb-col-fan">Fan</th>
                    <th className="lb-col-pts lb-num">Pts</th>
                    <th className="lb-col-desktop lb-num">Exact</th>
                    <th className="lb-col-desktop lb-num">Adjacent</th>
                    <th className="lb-col-desktop lb-num">Scored</th>
                  </tr>
                </thead>
                <tbody>
                  {entries.map((entry) => {
                    const isSelf = Boolean(user?.id && entry.user_id === user.id)
                    return (
                      <tr
                        key={entry.user_id}
                        className={isSelf ? 'leaderboard-row-self' : undefined}
                      >
                        <td className="lb-col-rank mono">
                          <span className="lb-rank-num">#{entry.rank}</span>
                        </td>
                        <td className="lb-col-fan">
                          <div className="lb-fan-name-row">
                            <span className="lb-fan-name">{entry.name}</span>
                            {isSelf && (
                              <span className="badge badge-live leaderboard-you-badge">You</span>
                            )}
                          </div>
                          <span className="lb-mobile-sub mono">
                            {entry.exact_hits} exact · {entry.adjacent_hits} adj ·{' '}
                            {entry.predictions_scored} scored
                          </span>
                        </td>
                        <td className="lb-col-pts lb-num mono">
                          <strong>{entry.points}</strong>
                        </td>
                        <td className="lb-col-desktop lb-num mono">{entry.exact_hits}</td>
                        <td className="lb-col-desktop lb-num mono">{entry.adjacent_hits}</td>
                        <td className="lb-col-desktop lb-num mono">{entry.predictions_scored}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}

          {showPagination && (
            <div className="leaderboard-pagination" aria-label="Leaderboard pagination">
              <div>
                <span className="form-hint mono">
                  {entries.length > 0
                    ? `Showing ${rangeStart}–${rangeEnd} of ${totalRanked}`
                    : `${totalRanked} total ranked`}
                </span>
                {hitOffsetCap && (
                  <p className="form-hint" style={{ marginTop: 2 }}>
                    Showing top {MAX_OFFSET + PAGE_SIZE} ranked fans (pagination limit reached).
                  </p>
                )}
              </div>
              <div className="leaderboard-page-btns">
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={!hasPrev || leaderboardQuery.isFetching}
                  onClick={() =>
                    setPagination({
                      scopeKey,
                      offset: Math.max(0, offset - PAGE_SIZE),
                    })
                  }
                >
                  <ChevronLeft size={14} aria-hidden="true" />
                  Prev
                </button>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={!hasNext || leaderboardQuery.isFetching}
                  onClick={() =>
                    setPagination({
                      scopeKey,
                      offset: Math.min(MAX_OFFSET, nextOffset),
                    })
                  }
                >
                  Next
                  <ChevronRight size={14} aria-hidden="true" />
                </button>
              </div>
            </div>
          )}
        </>
      )}
    </div>
  )
}
