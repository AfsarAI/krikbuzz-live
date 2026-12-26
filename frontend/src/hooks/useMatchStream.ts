import { useCallback, useEffect, useRef, useState } from 'react'
import { fetchMatchBalls } from '../api/matches'
import { buildWsUrl } from '../config/env'
import type {
  BallEvent,
  BallsListResponse,
  ChatMessage,
  InningsSummary,
  PredictionScoredEvent,
  WsServerEvent,
} from '../types/api'

export type StreamConnectionState =
  | 'connecting'
  | 'replaying'
  | 'live'
  | 'reconnecting'
  | 'offline'
  | 'error'

const MAX_DISPLAY_BALLS = 240
const MAX_DISPLAY_CHAT = 200
const MAX_CATCHUP_FOLLOWUP_PASSES = 3

interface UseMatchStreamResult {
  balls: BallEvent[]
  chatMessages: ChatMessage[]
  inningsSummaries: InningsSummary[]
  lastSeenSeq: number
  connectionState: StreamConnectionState
  historyTruncated: boolean
  streamError: string | null
  cycleVersion: number
  predictionVersion: number
  lastPredictionScored: PredictionScoredEvent | null
  syncVersion: number
  reconnectNow: () => void
}

function mergeBallsDescending(existing: BallEvent[], incoming: BallEvent[]): BallEvent[] {
  const bySeq = new Map<number, BallEvent>()
  for (const ball of existing) {
    bySeq.set(ball.seq, ball)
  }
  for (const ball of incoming) {
    const prev = bySeq.get(ball.seq)
    if (!prev) {
      bySeq.set(ball.seq, ball)
    } else if (!ball.replayed && prev.replayed) {
      bySeq.set(ball.seq, {
        ...ball,
        commentary: ball.commentary ?? prev.commentary,
        commentary_status: ball.commentary ? ball.commentary_status : prev.commentary_status,
        commentary_source: ball.commentary_source ?? prev.commentary_source,
      })
    } else if (ball.commentary && !prev.commentary) {
      bySeq.set(ball.seq, {
        ...prev,
        commentary: ball.commentary,
        commentary_status: ball.commentary_status,
        commentary_source: ball.commentary_source,
      })
    }
  }
  const ordered = Array.from(bySeq.values()).sort((a, b) => b.seq - a.seq)
  return ordered.slice(0, MAX_DISPLAY_BALLS)
}

interface StreamState {
  matchId: string
  balls: BallEvent[]
  chatMessages: ChatMessage[]
  inningsSummaries: InningsSummary[]
  lastSeenSeq: number
  connectionState: StreamConnectionState
  historyTruncated: boolean
  streamError: string | null
  cycleVersion: number
  predictionVersion: number
  lastPredictionScored: PredictionScoredEvent | null
  syncVersion: number
}

function emptyStreamState(matchId: string): StreamState {
  return {
    matchId,
    balls: [],
    chatMessages: [],
    inningsSummaries: [],
    lastSeenSeq: 0,
    connectionState: 'connecting',
    historyTruncated: false,
    streamError: null,
    cycleVersion: 0,
    predictionVersion: 0,
    lastPredictionScored: null,
    syncVersion: 0,
  }
}

export function useMatchStream(matchId: string, enabled: boolean): UseMatchStreamResult {
  const [state, setState] = useState<StreamState>(() => emptyStreamState(matchId))
  const [manualAttempt, setManualAttempt] = useState<number>(0)

  const contiguousSeqRef = useRef<number>(0)
  const highestSeqRef = useRef<number>(0)
  const seenSeqsRef = useRef<Set<number>>(new Set())
  const retryAttemptRef = useRef<number>(0)
  const activeMatchRef = useRef<string>(matchId)

  const reconnectNow = useCallback(() => {
    retryAttemptRef.current = 0
    setManualAttempt((prev) => prev + 1)
  }, [])

  useEffect(() => {
    if (!enabled) {
      return
    }
    if (activeMatchRef.current !== matchId) {
      activeMatchRef.current = matchId
      contiguousSeqRef.current = 0
      highestSeqRef.current = 0
      seenSeqsRef.current = new Set()
      retryAttemptRef.current = 0
    }

    let cancelled = false
    let fatalClose = false
    let currentSocket: WebSocket | null = null
    let retryTimer: number | null = null
    let catchupInFlight = false
    let catchupPending = false
    const catchupAbort = new AbortController()

    const pruneSeenSeqs = () => {
      for (const seq of seenSeqsRef.current) {
        if (seq <= contiguousSeqRef.current) {
          seenSeqsRef.current.delete(seq)
        }
      }
    }

    const advanceContiguous = () => {
      while (seenSeqsRef.current.has(contiguousSeqRef.current + 1)) {
        contiguousSeqRef.current += 1
        seenSeqsRef.current.delete(contiguousSeqRef.current)
      }
    }

    const hasSeenSeq = (seq: number) =>
      seq <= contiguousSeqRef.current || seenSeqsRef.current.has(seq)

    const recordSeq = (seq: number) => {
      if (seq > highestSeqRef.current) {
        highestSeqRef.current = seq
      }
      if (seq <= contiguousSeqRef.current) {
        return
      }
      seenSeqsRef.current.add(seq)
      advanceContiguous()
    }

    const updateState = (updater: (prev: StreamState) => StreamState) => {
      if (cancelled) return
      setState((prev) => {
        const base = prev.matchId === matchId ? prev : emptyStreamState(matchId)
        return updater(base)
      })
    }

    const clearRetryTimer = () => {
      if (retryTimer !== null) {
        window.clearTimeout(retryTimer)
        retryTimer = null
      }
    }

    const runGapCatchup = async (fromSeq: number) => {
      if (cancelled) return
      if (catchupInFlight) {
        catchupPending = true
        return
      }
      catchupInFlight = true
      try {
        let cursor = fromSeq
        let followUpPasses = 0

        while (!cancelled && activeMatchRef.current === matchId) {
          let res: BallsListResponse
          try {
            res = await fetchMatchBalls(matchId, cursor, 200, catchupAbort.signal)
          } catch {
            // Leave contiguousSeqRef untouched so later gap events or reconnect retry missing seqs.
            break
          }
          if (cancelled || activeMatchRef.current !== matchId) return

          if (res.history_truncated) {
            if (res.earliest_available_seq !== null) {
              const floor = Math.max(0, res.earliest_available_seq - 1)
              if (floor > contiguousSeqRef.current) {
                contiguousSeqRef.current = floor
                pruneSeenSeqs()
                advanceContiguous()
              }
            }
            updateState((s) => ({ ...s, historyTruncated: true }))
          }

          if (res.balls.length > 0) {
            for (const b of res.balls) {
              recordSeq(b.seq)
            }
            const latestSeq = highestSeqRef.current
            updateState((s) => ({
              ...s,
              lastSeenSeq: latestSeq,
              balls: mergeBallsDescending(s.balls, res.balls),
            }))
          }

          if (res.has_more) {
            let nextCursor = cursor
            if (res.balls.length > 0) {
              nextCursor = Math.max(nextCursor, res.balls[res.balls.length - 1].seq)
            } else if (res.history_truncated && res.earliest_available_seq !== null) {
              nextCursor = Math.max(nextCursor, Math.max(0, res.earliest_available_seq - 1))
            }
            if (nextCursor <= cursor) {
              break
            }
            cursor = nextCursor
            continue
          }

          if (
            catchupPending &&
            highestSeqRef.current > contiguousSeqRef.current &&
            followUpPasses < MAX_CATCHUP_FOLLOWUP_PASSES
          ) {
            catchupPending = false
            followUpPasses += 1
            cursor = contiguousSeqRef.current
            continue
          }
          break
        }
      } finally {
        catchupPending = false
        catchupInFlight = false
      }
    }

    const connect = () => {
      if (cancelled || fatalClose) return
      if (!navigator.onLine) {
        updateState((s) => ({ ...s, connectionState: 'offline' }))
        return
      }

      clearRetryTimer()
      const since = contiguousSeqRef.current
      updateState((s) => ({
        ...s,
        connectionState: retryAttemptRef.current > 0 ? 'reconnecting' : 'connecting',
      }))
      const url = buildWsUrl(`/ws?matchId=${encodeURIComponent(matchId)}&since=${since}`)
      const socket = new WebSocket(url)
      currentSocket = socket

      socket.onopen = () => {
        if (cancelled || currentSocket !== socket) {
          socket.close()
          return
        }
        updateState((s) => ({ ...s, streamError: null, connectionState: 'replaying' }))
      }

      socket.onmessage = (evt: MessageEvent<string>) => {
        if (cancelled || currentSocket !== socket) return
        let payload: WsServerEvent
        try {
          payload = JSON.parse(evt.data) as WsServerEvent
        } catch {
          return
        }

        if (payload.type === 'ping') {
          try {
            socket.send(JSON.stringify({ type: 'pong' }))
          } catch {
            // Socket closing; onclose handles reconnect.
          }
          return
        }

        if (payload.type === 'error') {
          const isNotFound = payload.code === 'MATCH_NOT_FOUND'
          if (isNotFound) {
            fatalClose = true
          }
          updateState((s) => ({
            ...s,
            streamError: payload.message,
            connectionState: isNotFound ? 'error' : s.connectionState,
          }))
          if (isNotFound) {
            socket.close(1000)
          }
          return
        }

        if (payload.type === 'replay_complete') {
          retryAttemptRef.current = 0
          if (payload.replayed_through_seq > contiguousSeqRef.current) {
            contiguousSeqRef.current = payload.replayed_through_seq
          }
          if (payload.replayed_through_seq > highestSeqRef.current) {
            highestSeqRef.current = payload.replayed_through_seq
          }
          pruneSeenSeqs()
          advanceContiguous()
          const latestSeq = highestSeqRef.current
          updateState((s) => ({
            ...s,
            historyTruncated: payload.history_truncated,
            lastSeenSeq: latestSeq,
            connectionState: 'live',
            syncVersion: s.syncVersion + 1,
          }))
          return
        }

        if (payload.type === 'cycle_started') {
          updateState((s) => ({ ...s, cycleVersion: s.cycleVersion + 1 }))
          return
        }

        if (payload.type === 'prediction_scored') {
          if (payload.match_id && payload.match_id !== matchId) {
            return
          }
          updateState((s) => ({
            ...s,
            predictionVersion: s.predictionVersion + 1,
            lastPredictionScored: payload,
          }))
          return
        }

        if (payload.type === 'chat') {
          if (payload.match_id && payload.match_id !== matchId) {
            return
          }
          if (payload.message.match_id && payload.message.match_id !== matchId) {
            return
          }
          updateState((s) => {
            if (s.chatMessages.some((m) => m.id === payload.message.id)) {
              return s
            }
            const next = [...s.chatMessages, payload.message].slice(-MAX_DISPLAY_CHAT)
            return { ...s, chatMessages: next }
          })
          return
        }

        if (payload.type === 'commentary') {
          if (payload.match_id && payload.match_id !== matchId) {
            return
          }
          updateState((s) => {
            const idx = s.balls.findIndex((b) => b.seq === payload.seq)
            if (idx === -1) return s
            const target = s.balls[idx]
            const updated: BallEvent = {
              ...target,
              commentary: payload.commentary,
              commentary_status: payload.commentary_status,
              commentary_source: payload.commentary_source,
            }
            const nextBalls = s.balls.slice()
            nextBalls[idx] = updated
            return { ...s, balls: nextBalls }
          })
          return
        }

        if (payload.type === 'innings_summary') {
          if (payload.match_id && payload.match_id !== matchId) {
            return
          }
          updateState((s) => {
            const existingIdx = s.inningsSummaries.findIndex(
              (item) => item.innings_id === payload.innings_id,
            )
            if (existingIdx !== -1) return s
            return {
              ...s,
              inningsSummaries: [...s.inningsSummaries, payload].sort(
                (a, b) => a.cycle - b.cycle || a.innings - b.innings,
              ),
            }
          })
          return
        }

        if (payload.type === 'ball') {
          if (hasSeenSeq(payload.seq)) {
            return
          }
          const expectedNext = contiguousSeqRef.current + 1
          const shouldCatchup = !payload.replayed && payload.seq > expectedNext
          recordSeq(payload.seq)
          const latestSeq = highestSeqRef.current
          updateState((s) => ({
            ...s,
            lastSeenSeq: latestSeq,
            balls: mergeBallsDescending(s.balls, [payload]),
          }))
          if (shouldCatchup) {
            void runGapCatchup(contiguousSeqRef.current)
          }
        }
      }

      socket.onerror = () => {
        if (!cancelled && currentSocket === socket) {
          updateState((s) => ({
            ...s,
            streamError: 'Live connection interrupted. Retrying automatically.',
          }))
        }
      }

      socket.onclose = (event: CloseEvent) => {
        if (cancelled || currentSocket !== socket) return
        currentSocket = null
        if (event.code === 4000 || event.code === 4001 || event.code === 4004) {
          fatalClose = true
          updateState((s) => ({
            ...s,
            connectionState: 'error',
            ...(event.code === 4001
              ? { streamError: event.reason || 'WebSocket authentication failed.' }
              : {}),
          }))
          return
        }
        if (fatalClose) {
          return
        }
        if (!navigator.onLine) {
          updateState((s) => ({ ...s, connectionState: 'offline' }))
          return
        }
        updateState((s) => ({ ...s, connectionState: 'reconnecting' }))
        const attempt = retryAttemptRef.current
        retryAttemptRef.current = Math.min(attempt + 1, 10)
        const delayMs = Math.min(30_000, 500 * 2 ** attempt) + Math.random() * 500
        retryTimer = window.setTimeout(connect, delayMs)
      }
    }

    const handleOnline = () => {
      if (fatalClose) return
      retryAttemptRef.current = 0
      if (!currentSocket || currentSocket.readyState === WebSocket.CLOSED) {
        connect()
      }
    }

    const handleOffline = () => {
      clearRetryTimer()
      updateState((s) => ({ ...s, connectionState: 'offline' }))
    }

    const handleVisibility = () => {
      if (
        !fatalClose &&
        document.visibilityState === 'visible' &&
        (!currentSocket || currentSocket.readyState === WebSocket.CLOSED)
      ) {
        retryAttemptRef.current = 0
        connect()
      }
    }

    window.addEventListener('online', handleOnline)
    window.addEventListener('offline', handleOffline)
    document.addEventListener('visibilitychange', handleVisibility)

    connect()

    return () => {
      cancelled = true
      catchupAbort.abort()
      clearRetryTimer()
      window.removeEventListener('online', handleOnline)
      window.removeEventListener('offline', handleOffline)
      document.removeEventListener('visibilitychange', handleVisibility)
      if (currentSocket) {
        const sock = currentSocket
        currentSocket = null
        sock.close(1000)
      }
    }
  }, [enabled, matchId, manualAttempt])

  const current = state.matchId === matchId ? state : emptyStreamState(matchId)

  return {
    balls: current.balls,
    chatMessages: current.chatMessages,
    inningsSummaries: current.inningsSummaries,
    lastSeenSeq: current.lastSeenSeq,
    connectionState: current.connectionState,
    historyTruncated: current.historyTruncated,
    streamError: current.streamError,
    cycleVersion: current.cycleVersion,
    predictionVersion: current.predictionVersion,
    lastPredictionScored: current.lastPredictionScored,
    syncVersion: current.syncVersion,
    reconnectNow,
  }
}
