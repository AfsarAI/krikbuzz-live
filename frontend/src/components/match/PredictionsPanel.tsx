import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Lock,
  RefreshCw,
  Send,
  Target,
  WifiOff,
  X,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { ApiError } from '../../api/client'
import { fetchMyPredictions, submitPrediction } from '../../api/predictions'
import { useAuth } from '../../context/AuthContext'
import type { StreamConnectionState } from '../../hooks/useMatchStream'
import type {
  MatchDetail,
  Prediction,
  PredictionBucket,
  PredictionScoredEvent,
} from '../../types/api'

export interface PredictionsPanelProps {
  match: MatchDetail
  connectionState: StreamConnectionState
  lastPredictionScored: PredictionScoredEvent | null
}

const BUCKET_OPTIONS: Array<{
  value: PredictionBucket
  title: string
  hint: string
}> = [
  { value: '0-5', title: '0-5', hint: 'Tight over · 0 to 5 runs' },
  { value: '6-10', title: '6-10', hint: 'Steady over · 6 to 10 runs' },
  { value: '11+', title: '11+', hint: 'Big over · 11 or more runs' },
]

const CONFLICT_CODES_TO_REFETCH = new Set([
  'PREDICTION_LOCKED',
  'DUPLICATE_PREDICTION',
  'CYCLE_CHANGED',
  'INNINGS_CLOSED',
  'INNINGS_NOT_STARTED',
  'MATCH_NOT_LIVE',
  'INVALID_OVER',
])

function mapPredictionError(error: unknown): { message: string; shouldRefetch: boolean } {
  if (error instanceof ApiError) {
    const shouldRefetch = error.status === 409 || CONFLICT_CODES_TO_REFETCH.has(error.code)
    switch (error.code) {
      case 'PREDICTION_LOCKED':
        return {
          message:
            'Over locked — the first delivery of this over has already been bowled. Refreshed to show the latest window.',
          shouldRefetch: true,
        }
      case 'DUPLICATE_PREDICTION':
        return {
          message:
            'You already predicted this over. Only one prediction per fan per over is allowed.',
          shouldRefetch: true,
        }
      case 'CYCLE_CHANGED':
        return {
          message:
            'This demo match rolled over to a new cycle. Refreshed to the latest open over — please try again.',
          shouldRefetch: true,
        }
      case 'RATE_LIMITED':
        return {
          message:
            'Too many prediction requests right now. Please wait a moment before submitting again.',
          shouldRefetch: false,
        }
      case 'INNINGS_CLOSED':
        return {
          message:
            'This innings is already closed. Refreshed to show the current match state.',
          shouldRefetch: true,
        }
      case 'INNINGS_NOT_STARTED':
        return {
          message:
            'That innings has not started yet. Refreshed to show the active innings.',
          shouldRefetch: true,
        }
      case 'MATCH_NOT_LIVE':
        return {
          message: 'This match is not currently accepting live predictions.',
          shouldRefetch: true,
        }
      case 'INVALID_OVER':
        return {
          message: 'That over is outside the valid range for this match.',
          shouldRefetch: true,
        }
      case 'AUTHENTICATION_REQUIRED':
      case 'INVALID_TOKEN':
        return {
          message: 'Your session expired. Please sign in again to submit predictions.',
          shouldRefetch: false,
        }
      default:
        return {
          message: error.message || 'Could not submit your prediction. Please try again.',
          shouldRefetch,
        }
    }
  }

  return {
    message:
      error instanceof Error
        ? error.message
        : 'Could not submit your prediction. Please try again.',
    shouldRefetch: false,
  }
}

function getPredictionStatusMeta(prediction: Prediction): {
  label: string
  className: string
} {
  if (prediction.status === 'pending') {
    return { label: 'Pending', className: 'badge badge-warn' }
  }
  if (prediction.status === 'void') {
    return { label: 'Void', className: 'badge badge-planned' }
  }
  if (prediction.points_awarded === 10) {
    return { label: '+10 Exact', className: 'badge badge-live' }
  }
  if (prediction.points_awarded === 3) {
    return { label: '+3 Adjacent', className: 'badge badge-warn' }
  }
  return { label: '0 Miss', className: 'badge badge-planned' }
}

function explainNoOpenOver(match: MatchDetail): { title: string; body: string } {
  if (match.status === 'completed') {
    return {
      title: 'Match completed',
      body: 'Predictions are closed for this match. Check your settled results below or view the Board tab.',
    }
  }
  if (match.status === 'innings_break') {
    return {
      title: 'Innings break',
      body: 'The next prediction window will open automatically when the second innings starts.',
    }
  }
  if (match.status === 'scheduled') {
    return {
      title: 'Waiting for first ball',
      body: 'Match has not started yet. Predictions open before Over 1 begins.',
    }
  }
  return {
    title: 'Over in progress',
    body: 'The current over is locked and no future over is open right now — the next over opens soon.',
  }
}

function streamNoticeText(state: StreamConnectionState): string | null {
  switch (state) {
    case 'offline':
      return 'You appear to be offline. Reconnect to submit predictions — your last loaded history is shown below.'
    case 'reconnecting':
      return 'Reconnecting to the live feed. Reconnect to submit predictions once the lock window syncs.'
    case 'error':
      return 'Live connection interrupted. Reconnect to submit predictions so the over lock stays accurate.'
    default:
      return null
  }
}

export function PredictionsPanel({
  match,
  connectionState,
  lastPredictionScored,
}: PredictionsPanelProps) {
  const { user, token, isAuthenticated, isLoading: authLoading } = useAuth()
  const queryClient = useQueryClient()

  const [selectedPick, setSelectedPick] = useState<{
    key: string
    bucket: PredictionBucket
  } | null>(null)
  const [submitError, setSubmitError] = useState<{ key: string; message: string } | null>(null)
  const [submitSuccess, setSubmitSuccess] = useState<{ key: string; message: string } | null>(
    null,
  )

  const openOver = match.status === 'live' ? match.open_prediction_over : null
  const targetKey = `${match.id}:${match.current_cycle}:${match.current_innings}:${openOver ?? 'closed'}`
  const selectedBucket = selectedPick?.key === targetKey ? selectedPick.bucket : null
  const activeError = submitError?.key === targetKey ? submitError.message : null
  const isStreamDisconnected =
    connectionState === 'offline' || connectionState === 'reconnecting' || connectionState === 'error'
  const disconnectNotice = streamNoticeText(connectionState)
  const encodedNext = encodeURIComponent(`/matches/${match.id}`)

  const myPredictionsQuery = useQuery({
    queryKey: ['predictions', 'me', match.id, user?.id, 'all'],
    queryFn: ({ signal }) => fetchMyPredictions(match.id, token!, { limit: 100, signal }),
    enabled: isAuthenticated && Boolean(token),
    retry: 1,
  })

  const createMutation = useMutation({
    mutationFn: (payload: {
      innings: number
      over: number
      bucket: PredictionBucket
      cycle: number
      targetKey: string
    }) =>
      submitPrediction(match.id, token!, {
        innings: payload.innings,
        over: payload.over,
        bucket: payload.bucket,
        cycle: payload.cycle,
      }),
    onSuccess: (response) => {
      const saved = response.prediction
      setSubmitError(null)
      setSelectedPick(null)
      setSubmitSuccess({
        key: `${match.id}:${saved.cycle}:${saved.innings}:${saved.over}`,
        message: `Prediction saved for Cycle ${saved.cycle} · Inn ${saved.innings} · Over ${saved.over}: ${saved.bucket} runs.`,
      })
      void queryClient.invalidateQueries({ queryKey: ['predictions', 'me', match.id] })
      void queryClient.invalidateQueries({ queryKey: ['match', match.id] })
    },
    onError: (error: unknown, variables) => {
      const mapped = mapPredictionError(error)
      setSubmitSuccess(null)
      setSubmitError({ key: variables.targetKey, message: mapped.message })
      if (mapped.shouldRefetch) {
        void queryClient.invalidateQueries({ queryKey: ['match', match.id] })
        void queryClient.invalidateQueries({ queryKey: ['predictions', 'me', match.id] })
      }
    },
  })

  const predictions = myPredictionsQuery.data?.predictions ?? []
  const summary = myPredictionsQuery.data?.summary ?? null
  const currentPrediction =
    openOver !== null
      ? (predictions.find(
          (p) =>
            p.cycle === match.current_cycle &&
            p.innings === match.current_innings &&
            p.over === openOver,
        ) ?? null)
      : null

  const activeSuccess = submitSuccess?.key === targetKey ? submitSuccess.message : null
  const relevantSettlement =
    lastPredictionScored && lastPredictionScored.match_id === match.id
      ? lastPredictionScored
      : null

  const formDisabled =
    createMutation.isPending || isStreamDisconnected || myPredictionsQuery.isLoading

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (
      !isAuthenticated ||
      !token ||
      openOver === null ||
      selectedBucket === null ||
      currentPrediction !== null ||
      formDisabled
    ) {
      return
    }
    setSubmitError(null)
    createMutation.mutate({
      innings: match.current_innings,
      over: openOver,
      bucket: selectedBucket,
      cycle: match.current_cycle,
      targetKey,
    })
  }

  return (
    <div className="predictions-panel">
      <div className="predict-header-card">
        <div className="predict-target-meta">
          {openOver !== null ? (
            <>
              <span className="badge badge-live">
                <Target size={12} aria-hidden="true" />
                Open Window
              </span>
              <h2 className="predict-target-title">
                Open: Cycle {match.current_cycle} · Inn {match.current_innings} · Over {openOver}
              </h2>
              <p className="predict-target-sub">
                Deliveries <span className="mono">{openOver - 1}.1–{openOver - 1}.6</span> · locks
                on the first ball (incl. wides &amp; no-balls). <strong>10 pts</strong> exact ·{' '}
                <strong>3 pts</strong> adjacent · <strong>0 pts</strong> miss.
              </p>
            </>
          ) : (
            <>
              <span className="badge badge-planned">
                <Lock size={12} aria-hidden="true" />
                Locked
              </span>
              <h2 className="predict-target-title">{explainNoOpenOver(match).title}</h2>
              <p className="predict-target-sub">{explainNoOpenOver(match).body}</p>
            </>
          )}
        </div>

        {relevantSettlement && (
          <div className="settled-banner" role="status" aria-live="polite">
            <span className="settled-banner-label">Last settled</span>
            <p className="settled-banner-value">
              Ov {relevantSettlement.over}: {relevantSettlement.actual_runs} runs →{' '}
              <span className="mono">{relevantSettlement.winning_bucket}</span>
            </p>
            <p className="settled-banner-sub">
              Cycle {relevantSettlement.cycle} · Inn {relevantSettlement.innings} ·{' '}
              {relevantSettlement.predictions_scored} scored
              {relevantSettlement.settlement_reason === 'innings_completed'
                ? ' · innings ended'
                : ''}
            </p>
          </div>
        )}
      </div>

      {disconnectNotice && (
        <div className="alert alert-warn" role="status" aria-live="polite">
          <WifiOff size={16} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
          <span>{disconnectNotice}</span>
        </div>
      )}

      {activeError && (
        <div className="alert alert-error predict-feedback" role="alert">
          <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
          <span style={{ flex: 1 }}>{activeError}</span>
          <button
            type="button"
            className="alert-dismiss-btn"
            onClick={() => setSubmitError(null)}
            aria-label="Dismiss error"
          >
            <X size={14} aria-hidden="true" />
          </button>
        </div>
      )}

      {activeSuccess && (
        <div className="alert alert-ok predict-feedback" role="status" aria-live="polite">
          <CheckCircle2 size={16} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
          <span>{activeSuccess}</span>
        </div>
      )}

      {authLoading ? (
        <div className="predict-card empty-state" role="status" aria-live="polite">
          <span className="empty-icon" aria-hidden="true">
            <RefreshCw size={20} className="spin" />
          </span>
          <p className="empty-text">Checking your account session…</p>
        </div>
      ) : !isAuthenticated ? (
        <div className="predict-card empty-state">
          <span className="empty-icon" aria-hidden="true">
            <Target size={20} />
          </span>
          <h3 className="empty-title">Sign in to lock your over prediction</h3>
          <p className="empty-text">
            Pick whether the next over goes for <strong>0-5</strong>, <strong>6-10</strong>, or{' '}
            <strong>11+</strong> runs to earn leaderboard points automatically when the over ends.
          </p>
          <div className="predict-auth-actions">
            <Link to={`/login?next=${encodedNext}`} className="btn btn-primary btn-sm">
              Log in
            </Link>
            <Link to={`/signup?next=${encodedNext}`} className="btn btn-secondary btn-sm">
              Sign up
            </Link>
          </div>
        </div>
      ) : (
        <>
          {myPredictionsQuery.isLoading ? (
            <div className="predict-card empty-state" role="status" aria-live="polite">
              <span className="empty-icon" aria-hidden="true">
                <RefreshCw size={20} className="spin" />
              </span>
              <p className="empty-text">Loading your predictions for {match.title}…</p>
            </div>
          ) : (
            <>
              {myPredictionsQuery.isError && (
                <div className="alert alert-error" role="alert">
                  <AlertTriangle
                    size={16}
                    style={{ flexShrink: 0, marginTop: 2 }}
                    aria-hidden="true"
                  />
                  <div className="alert-inline-row">
                    <span>
                      {myPredictionsQuery.data
                        ? 'Unable to refresh your predictions — showing your last loaded history.'
                        : myPredictionsQuery.error instanceof Error
                          ? myPredictionsQuery.error.message
                          : 'Unable to load your predictions.'}
                    </span>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => void myPredictionsQuery.refetch()}
                    >
                      Retry
                    </button>
                  </div>
                </div>
              )}

              {openOver !== null && currentPrediction !== null ? (
                <div className="predict-card predict-locked-card" role="status" aria-live="polite">
                  <div className="predict-locked-top">
                    <span className="badge badge-warn">
                      <Lock size={12} aria-hidden="true" />
                      {currentPrediction.status === 'pending'
                        ? 'Prediction Locked'
                        : getPredictionStatusMeta(currentPrediction).label}
                    </span>
                    <span className="mono predict-bucket-pill">{currentPrediction.bucket} runs</span>
                  </div>
                  <h3 className="predict-locked-title">
                    Submitted for Cycle {currentPrediction.cycle} · Inn {currentPrediction.innings}{' '}
                    · Over {currentPrediction.over}
                  </h3>
                  <p className="predict-target-sub">
                    {currentPrediction.status === 'pending'
                      ? 'Waiting for over completion… One prediction per fan per over is allowed.'
                      : 'This prediction has already been settled for the over.'}
                  </p>
                  <button type="button" className="btn btn-secondary prediction-submit-btn" disabled>
                    <Lock size={15} aria-hidden="true" />
                    Already Submitted
                  </button>
                </div>
              ) : openOver !== null ? (
                <form className="predict-card" onSubmit={handleSubmit}>
                  <fieldset className="prediction-fieldset" disabled={formDisabled}>
                    <legend className="prediction-legend">
                      Predict total runs in Over {openOver}
                    </legend>
                    <div className="prediction-bucket-grid">
                      {BUCKET_OPTIONS.map((option) => {
                        const inputId = `predict-bucket-${option.value.replace('+', 'plus')}`
                        const checked = selectedBucket === option.value
                        return (
                          <label key={option.value} htmlFor={inputId} className="prediction-bucket-label">
                            <input
                              id={inputId}
                              type="radio"
                              name="prediction-bucket"
                              value={option.value}
                              checked={checked}
                              onChange={() => {
                                setSelectedPick({ key: targetKey, bucket: option.value })
                                if (activeError) setSubmitError(null)
                              }}
                              className="sr-only prediction-radio-input"
                            />
                            <span
                              className={`prediction-bucket-card${checked ? ' selected' : ''}`}
                            >
                              <span className="prediction-bucket-value mono">{option.title}</span>
                              <span className="prediction-bucket-hint">{option.hint}</span>
                            </span>
                          </label>
                        )
                      })}
                    </div>
                  </fieldset>

                  <div className="prediction-submit-row">
                    <button
                      id="submit-prediction-btn"
                      type="submit"
                      className="btn btn-primary prediction-submit-btn"
                      disabled={formDisabled || selectedBucket === null}
                    >
                      {createMutation.isPending ? (
                        <>
                          <RefreshCw size={15} className="spin" aria-hidden="true" />
                          Submitting…
                        </>
                      ) : (
                        <>
                          <Send size={15} aria-hidden="true" />
                          Submit Prediction
                        </>
                      )}
                    </button>
                    {selectedBucket === null && !isStreamDisconnected && (
                      <p className="form-hint">Choose a runs bucket above to submit.</p>
                    )}
                    {isStreamDisconnected && (
                      <p className="form-hint">Submission pauses while disconnected.</p>
                    )}
                  </div>
                </form>
              ) : (
                <div className="predict-card predict-locked-card">
                  <div className="predict-locked-top">
                    <span className="badge badge-planned">
                      <Clock size={12} aria-hidden="true" />
                      Window Closed
                    </span>
                  </div>
                  <h3 className="predict-locked-title">{explainNoOpenOver(match).title}</h3>
                  <p className="predict-target-sub">{explainNoOpenOver(match).body}</p>
                </div>
              )}

              {summary && (
                <div className="predict-summary-strip" aria-label="Your prediction summary">
                  <div className="predict-stat">
                    <span className="metric-label">Points</span>
                    <span className="predict-stat-value mono">{summary.total_points}</span>
                  </div>
                  <div className="predict-stat">
                    <span className="metric-label">Exact</span>
                    <span className="predict-stat-value mono">{summary.exact_hits}</span>
                  </div>
                  <div className="predict-stat">
                    <span className="metric-label">Adjacent</span>
                    <span className="predict-stat-value mono">{summary.adjacent_hits}</span>
                  </div>
                  <div className="predict-stat">
                    <span className="metric-label">Pending</span>
                    <span className="predict-stat-value mono">{summary.predictions_pending}</span>
                  </div>
                </div>
              )}

              <section className="predict-history-section" aria-label="Your prediction history">
                <div className="predict-history-header">
                  <h3 className="scorecard-subheading" style={{ margin: 0 }}>
                    Your Predictions ({predictions.length})
                  </h3>
                  {summary && (
                    <span className="form-hint mono">
                      {summary.predictions_scored} scored · {summary.predictions_void} void
                    </span>
                  )}
                </div>

                {predictions.length === 0 ? (
                  <div className="predict-empty-history">
                    <p className="empty-text">
                      No predictions yet for this match. Lock in a runs bucket before the next over
                      starts!
                    </p>
                  </div>
                ) : (
                  <ul className="predict-history-list">
                    {predictions.map((prediction) => {
                      const statusMeta = getPredictionStatusMeta(prediction)
                      return (
                        <li key={prediction.id} className="predict-history-row">
                          <div className="predict-history-main">
                            <span className="mono predict-history-over">
                              Cycle {prediction.cycle} · Inn {prediction.innings} · Over{' '}
                              {prediction.over}
                            </span>
                            <div className="predict-history-detail">
                              <span>
                                Picked: <strong className="mono">{prediction.bucket}</strong>
                              </span>
                              {prediction.status === 'scored' && prediction.actual_runs !== null && (
                                <span className="predict-history-actual">
                                  Actual: <strong className="mono">{prediction.actual_runs}</strong>{' '}
                                  run{prediction.actual_runs === 1 ? '' : 's'}
                                </span>
                              )}
                            </div>
                          </div>
                          <span className={statusMeta.className}>{statusMeta.label}</span>
                        </li>
                      )
                    })}
                  </ul>
                )}
              </section>
            </>
          )}
        </>
      )}
    </div>
  )
}
