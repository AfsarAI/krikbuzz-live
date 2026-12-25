import { useCallback, useEffect, useRef, useState } from 'react'
import { fetchMatchBalls } from '../api/matches'
import { buildWsUrl } from '../config/env'
import type { BallEvent, WsServerEvent } from '../types/api'

export type StreamConnectionState =
  | 'connecting'
  | 'replaying'
  | 'live'
  | 'reconnecting'
  | 'offline'
  | 'error'

const MAX_DISPLAY_BALLS = 240

interface UseMatchStreamResult {
  balls: BallEvent[]
  lastSeenSeq: number
  connectionState: StreamConnectionState
  historyTruncated: boolean
  streamError: string | null
  cycleVersion: number
  reconnectNow: () => void
}

function mergeBallsDescending(existing: BallEvent[], incoming: BallEvent[]): BallEvent[] {
  const bySeq = new Map<number, BallEvent>()
  for (const ball of existing) {
    bySeq.set(ball.seq, ball)
  }
  for (const ball of incoming) {
    const prev = bySeq.get(ball.seq)
    if (!prev || (!ball.replayed && prev.replayed)) {
      bySeq.set(ball.seq, ball)
    }
  }
  const ordered = Array.from(bySeq.values()).sort((a, b) => b.seq - a.seq)
  return ordered.slice(0, MAX_DISPLAY_BALLS)
}

interface StreamState {
  matchId: string
  balls: BallEvent[]
  lastSeenSeq: number
  connectionState: StreamConnectionState
  historyTruncated: boolean
  streamError: string | null
  cycleVersion: number
}

function emptyStreamState(matchId: string): StreamState {
  return {
    matchId,
    balls: [],
    lastSeenSeq: 0,
    connectionState: 'connecting',
    historyTruncated: false,
    streamError: null,
    cycleVersion: 0,
  }
}

export function useMatchStream(matchId: string, enabled: boolean): UseMatchStreamResult {
  const [state, setState] = useState<StreamState>(() => emptyStreamState(matchId))
  const [manualAttempt, setManualAttempt] = useState<number>(0)

  const lastSeqRef = useRef<number>(0)
  const seenSeqsRef = useRef<Set<number>>(new Set())
  const wsRef = useRef<WebSocket | null>(null)
  const retryAttemptRef = useRef<number>(0)
  const retryTimerRef = useRef<number | null>(null)
  const catchupInFlightRef = useRef<boolean>(false)
  const unmountedRef = useRef<boolean>(false)
  const activeMatchRef = useRef<string>(matchId)

  const reconnectNow = useCallback(() => {
    retryAttemptRef.current = 0
    setManualAttempt((prev) => prev + 1)
  }, [])

  useEffect(() => {
    if (!enabled) {
      return
    }
    unmountedRef.current = false
    if (activeMatchRef.current !== matchId) {
      activeMatchRef.current = matchId
      lastSeqRef.current = 0
      seenSeqsRef.current = new Set()
      retryAttemptRef.current = 0
    }

    const updateState = (updater: (prev: StreamState) => StreamState) => {
      setState((prev) => {
        const base = prev.matchId === matchId ? prev : emptyStreamState(matchId)
        return updater(base)
      })
    }

    const clearRetryTimer = () => {
      if (retryTimerRef.current !== null) {
        window.clearTimeout(retryTimerRef.current)
        retryTimerRef.current = null
      }
    }

    const runGapCatchup = async (fromSeq: number) => {
      if (catchupInFlightRef.current) return
      catchupInFlightRef.current = true
      try {
        const res = await fetchMatchBalls(matchId, fromSeq, 200)
        if (unmountedRef.current) return
        if (res.history_truncated) {
          updateState((s) => ({ ...s, historyTruncated: true }))
        }
        if (res.balls.length > 0) {
          for (const b of res.balls) {
            seenSeqsRef.current.add(b.seq)
            if (b.seq > lastSeqRef.current) {
              lastSeqRef.current = b.seq
            }
          }
          const latestSeq = lastSeqRef.current
          updateState((s) => ({
            ...s,
            lastSeenSeq: latestSeq,
            balls: mergeBallsDescending(s.balls, res.balls),
          }))
        }
      } catch {
        // Keep current stream active; next reconnect will catch up via since=.
      } finally {
        catchupInFlightRef.current = false
      }
    }

    const connect = () => {
      if (unmountedRef.current) return
      if (!navigator.onLine) {
        updateState((s) => ({ ...s, connectionState: 'offline' }))
        return
      }

      clearRetryTimer()
      const since = lastSeqRef.current
      updateState((s) => ({
        ...s,
        connectionState: retryAttemptRef.current > 0 ? 'reconnecting' : 'connecting',
      }))
      const url = buildWsUrl(`/ws?matchId=${encodeURIComponent(matchId)}&since=${since}`)
      const socket = new WebSocket(url)
      wsRef.current = socket

      socket.onopen = () => {
        if (unmountedRef.current) {
          socket.close()
          return
        }
        updateState((s) => ({ ...s, streamError: null, connectionState: 'replaying' }))
      }

      socket.onmessage = (evt: MessageEvent<string>) => {
        if (unmountedRef.current) return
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
          updateState((s) => ({
            ...s,
            streamError: payload.message,
            connectionState: payload.code === 'MATCH_NOT_FOUND' ? 'error' : s.connectionState,
          }))
          if (payload.code === 'MATCH_NOT_FOUND') {
            socket.close(1000)
          }
          return
        }

        if (payload.type === 'replay_complete') {
          retryAttemptRef.current = 0
          if (payload.replayed_through_seq > lastSeqRef.current) {
            lastSeqRef.current = payload.replayed_through_seq
          }
          const latestSeq = lastSeqRef.current
          updateState((s) => ({
            ...s,
            historyTruncated: payload.history_truncated,
            lastSeenSeq: latestSeq,
            connectionState: 'live',
          }))
          return
        }

        if (payload.type === 'cycle_started') {
          updateState((s) => ({ ...s, cycleVersion: s.cycleVersion + 1 }))
          return
        }

        if (payload.type === 'ball') {
          if (seenSeqsRef.current.has(payload.seq)) {
            return
          }
          const expectedNext = lastSeqRef.current + 1
          if (lastSeqRef.current > 0 && payload.seq > expectedNext && !payload.replayed) {
            void runGapCatchup(lastSeqRef.current)
          }
          seenSeqsRef.current.add(payload.seq)
          if (payload.seq > lastSeqRef.current) {
            lastSeqRef.current = payload.seq
          }
          const latestSeq = lastSeqRef.current
          updateState((s) => ({
            ...s,
            lastSeenSeq: latestSeq,
            balls: mergeBallsDescending(s.balls, [payload]),
          }))
        }
      }

      socket.onerror = () => {
        if (!unmountedRef.current) {
          updateState((s) => ({
            ...s,
            streamError: 'Live connection interrupted. Retrying automatically.',
          }))
        }
      }

      socket.onclose = (event: CloseEvent) => {
        if (unmountedRef.current || wsRef.current !== socket) return
        wsRef.current = null
        if (event.code === 4004 || event.code === 4000) {
          updateState((s) => ({ ...s, connectionState: 'error' }))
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
        retryTimerRef.current = window.setTimeout(connect, delayMs)
      }
    }

    const handleOnline = () => {
      retryAttemptRef.current = 0
      if (!wsRef.current || wsRef.current.readyState === WebSocket.CLOSED) {
        connect()
      }
    }

    const handleOffline = () => {
      clearRetryTimer()
      updateState((s) => ({ ...s, connectionState: 'offline' }))
    }

    const handleVisibility = () => {
      if (
        document.visibilityState === 'visible' &&
        (!wsRef.current || wsRef.current.readyState === WebSocket.CLOSED)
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
      unmountedRef.current = true
      clearRetryTimer()
      window.removeEventListener('online', handleOnline)
      window.removeEventListener('offline', handleOffline)
      document.removeEventListener('visibilitychange', handleVisibility)
      if (wsRef.current) {
        const sock = wsRef.current
        wsRef.current = null
        sock.close(1000)
      }
    }
  }, [enabled, matchId, manualAttempt])

  const current = state.matchId === matchId ? state : emptyStreamState(matchId)

  return {
    balls: current.balls,
    lastSeenSeq: current.lastSeenSeq,
    connectionState: current.connectionState,
    historyTruncated: current.historyTruncated,
    streamError: current.streamError,
    cycleVersion: current.cycleVersion,
    reconnectNow,
  }
}
