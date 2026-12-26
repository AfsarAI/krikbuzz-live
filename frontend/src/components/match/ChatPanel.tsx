import { useEffect, useMemo, useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, History, MessageSquare, Send, ShieldAlert } from 'lucide-react'
import { Link } from 'react-router-dom'
import { fetchChatMessages, postChatMessage } from '../../api/chat'
import { ApiError } from '../../api/client'
import { useAuth } from '../../context/AuthContext'
import type { StreamConnectionState } from '../../hooks/useMatchStream'
import type { ChatMessage, MatchDetail } from '../../types/api'

const CHAT_PAGE_SIZE = 50
const MAX_CHAT_LENGTH = 500

interface ChatPanelProps {
  match: MatchDetail
  connectionState: StreamConnectionState
  liveMessages: ChatMessage[]
  syncVersion: number
}

function mergeChronological(groups: ChatMessage[][]): ChatMessage[] {
  const byId = new Map<string, ChatMessage>()
  for (const group of groups) {
    for (const msg of group) {
      byId.set(msg.id, msg)
    }
  }
  return Array.from(byId.values()).sort((a, b) => {
    const tDiff = Date.parse(a.created_at) - Date.parse(b.created_at)
    if (tDiff !== 0) return tDiff
    return a.id.localeCompare(b.id)
  })
}

function formatMessageTime(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

function mapChatError(error: unknown): { message: string; isModeration: boolean } {
  if (error instanceof ApiError) {
    if (error.code === 'CHAT_MODERATION_BLOCKED' || error.status === 422) {
      const normalized = error.message.replace(/\.?$/, '.')
      return {
        message: `${normalized} This message was not posted or broadcast.`,
        isModeration: error.code === 'CHAT_MODERATION_BLOCKED',
      }
    }
    if (error.code === 'RATE_LIMITED' || error.status === 429) {
      const waitHint = error.retryAfterSeconds
        ? ` Please wait ${error.retryAfterSeconds}s before posting again.`
        : ' Limit is 5 messages per 10 seconds.'
      return {
        message: `Sending too fast.${waitHint}`,
        isModeration: false,
      }
    }
    if (error.status === 401) {
      return {
        message: 'Your session expired. Sign in again to post in fan chat.',
        isModeration: false,
      }
    }
    if (error.status === 503 || error.code === 'MODERATION_UNAVAILABLE') {
      return {
        message: 'Chat moderation is temporarily unavailable. Please retry in a moment.',
        isModeration: false,
      }
    }
    return { message: error.message, isModeration: false }
  }
  return {
    message: error instanceof Error ? error.message : 'Unable to send chat message.',
    isModeration: false,
  }
}

export function ChatPanel({
  match,
  connectionState,
  liveMessages,
  syncVersion,
}: ChatPanelProps) {
  const { user, token, isAuthenticated, isLoading: authLoading } = useAuth()
  const queryClient = useQueryClient()

  const [draft, setDraft] = useState('')
  const [formError, setFormError] = useState<{
    matchId: string
    message: string
    isModeration: boolean
  } | null>(null)
  const [olderState, setOlderState] = useState<{
    matchId: string
    messages: ChatMessage[]
    nextCursor: string | null
    hasMore: boolean
    loading: boolean
    error: string | null
  }>({
    matchId: match.id,
    messages: [],
    nextCursor: null,
    hasMore: false,
    loading: false,
    error: null,
  })
  const [acceptedMessages, setAcceptedMessages] = useState<{
    matchId: string
    messages: ChatMessage[]
  }>({ matchId: match.id, messages: [] })

  const historyQuery = useQuery({
    queryKey: ['chat', match.id],
    queryFn: ({ signal }) => fetchChatMessages(match.id, { limit: CHAT_PAGE_SIZE, signal }),
    retry: 1,
  })

  // Refresh latest chat page on reconnect (`syncVersion > 1`) so offline messages are never missed.
  useEffect(() => {
    if (syncVersion <= 1 || connectionState !== 'live') return
    void queryClient.invalidateQueries({ queryKey: ['chat', match.id] })
  }, [connectionState, match.id, queryClient, syncVersion])

  const sendMutation = useMutation({
    mutationFn: (payload: { matchId: string; text: string }) =>
      postChatMessage(payload.matchId, token!, payload.text),
    onSuccess: (res, variables) => {
      if (variables.matchId !== match.id) return
      setDraft('')
      setFormError(null)
      setAcceptedMessages((prev) => ({
        matchId: match.id,
        messages: prev.matchId === match.id ? [...prev.messages, res.message] : [res.message],
      }))
    },
    onError: (err: unknown, variables) => {
      if (variables.matchId !== match.id) return
      const mapped = mapChatError(err)
      setFormError({
        matchId: match.id,
        message: mapped.message,
        isModeration: mapped.isModeration,
      })
    },
  })

  const currentOlder =
    olderState.matchId === match.id
      ? olderState
      : {
          matchId: match.id,
          messages: [],
          nextCursor: null,
          hasMore: false,
          loading: false,
          error: null,
        }
  const hasLoadedOlder = olderState.matchId === match.id && olderState.messages.length > 0
  const effectiveCursor = hasLoadedOlder
    ? currentOlder.nextCursor
    : (historyQuery.data?.next_cursor ?? null)
  const effectiveHasMore = hasLoadedOlder
    ? currentOlder.hasMore
    : (historyQuery.data?.has_more ?? false)

  const messages = useMemo(() => {
    const historyRows = historyQuery.data?.messages ?? []
    const localAccepted = acceptedMessages.matchId === match.id ? acceptedMessages.messages : []
    return mergeChronological([currentOlder.messages, historyRows, localAccepted, liveMessages])
  }, [acceptedMessages, currentOlder.messages, historyQuery.data?.messages, liveMessages, match.id])

  const isDisconnected =
    connectionState === 'offline' || connectionState === 'reconnecting' || connectionState === 'error'
  const activeError = formError?.matchId === match.id ? formError : null
  const encodedNext = encodeURIComponent(`/matches/${match.id}`)

  const handleLoadOlder = async () => {
    if (!effectiveCursor || currentOlder.loading) return
    const targetMatchId = match.id
    setOlderState((prev) => ({
      matchId: targetMatchId,
      messages: prev.matchId === targetMatchId ? prev.messages : [],
      nextCursor: effectiveCursor,
      hasMore: effectiveHasMore,
      loading: true,
      error: null,
    }))
    try {
      const page = await fetchChatMessages(targetMatchId, {
        before: effectiveCursor,
        limit: CHAT_PAGE_SIZE,
      })
      setOlderState((prev) => ({
        matchId: targetMatchId,
        messages: mergeChronological([
          page.messages,
          prev.matchId === targetMatchId ? prev.messages : [],
        ]),
        nextCursor: page.next_cursor,
        hasMore: page.has_more,
        loading: false,
        error: null,
      }))
    } catch (err) {
      setOlderState((prev) => ({
        matchId: targetMatchId,
        messages: prev.matchId === targetMatchId ? prev.messages : [],
        nextCursor: effectiveCursor,
        hasMore: effectiveHasMore,
        loading: false,
        error: err instanceof Error ? err.message : 'Unable to load older messages.',
      }))
    }
  }

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!isAuthenticated || !token || isDisconnected || sendMutation.isPending) return
    const trimmed = draft.trim()
    if (!trimmed) {
      setFormError({
        matchId: match.id,
        message: 'Enter a message before sending.',
        isModeration: false,
      })
      return
    }
    if (trimmed.length > MAX_CHAT_LENGTH) {
      setFormError({
        matchId: match.id,
        message: `Messages must be ${MAX_CHAT_LENGTH} characters or fewer.`,
        isModeration: false,
      })
      return
    }
    setFormError(null)
    sendMutation.mutate({ matchId: match.id, text: trimmed })
  }

  return (
    <div className="chat-panel">
      <div className="chat-header">
        <div>
          <h2 className="scorecard-heading" style={{ marginBottom: 4 }}>
            Fan Chat · {match.id}
          </h2>
          <p className="form-hint">
            Rate limit: <strong>5 messages / 10s</strong> · Automated moderation blocks abuse (HTTP
            422). Cricket banter is welcome.
          </p>
        </div>
        {isDisconnected && (
          <span className="badge badge-warn" role="status" aria-live="polite">
            {connectionState === 'offline' ? 'Offline' : 'Reconnecting…'}
          </span>
        )}
      </div>

      {effectiveHasMore && effectiveCursor && (
        <div className="chat-load-older">
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => void handleLoadOlder()}
            disabled={currentOlder.loading}
          >
            <History size={14} aria-hidden="true" />
            {currentOlder.loading ? 'Loading older…' : 'Load older messages'}
          </button>
          {currentOlder.error && <span className="form-hint chat-error-inline">{currentOlder.error}</span>}
        </div>
      )}

      {historyQuery.isLoading && (
        <p className="empty-text" role="status" style={{ padding: 24 }}>
          Loading match chat…
        </p>
      )}

      {historyQuery.isError && (
        <div className="alert alert-error" role="alert" style={{ marginBottom: 14 }}>
          <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
          <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
            <span>Unable to load chat history from the backend.</span>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => void historyQuery.refetch()}
            >
              Retry
            </button>
          </div>
        </div>
      )}

      {!historyQuery.isLoading && messages.length === 0 ? (
        <div className="empty-state" style={{ padding: '28px 16px' }}>
          <span className="empty-icon" aria-hidden="true">
            <MessageSquare size={20} />
          </span>
          <h3 className="empty-title">No chat messages yet</h3>
          <p className="empty-text">Be the first fan to react to the match in real time.</p>
        </div>
      ) : (
        <ul className="chat-list" aria-label="Live fan chat messages" aria-live="polite">
          {messages.map((msg) => {
            const isOwn = Boolean(user && msg.user_id && msg.user_id === user.id)
            return (
              <li key={msg.id} className={`chat-item${isOwn ? ' chat-item-own' : ''}`}>
                <div className="chat-item-meta">
                  <span className="chat-author">
                    {msg.name}
                    {isOwn && <span className="chat-you-tag">You</span>}
                  </span>
                  <span className="chat-meta-right">
                    <span
                      className="chat-mod-tag"
                      title={
                        msg.moderation_status === 'approved'
                          ? 'Checked by safety rules and LLM safeguard'
                          : 'Checked by deterministic safety rules'
                      }
                    >
                      {msg.moderation_status === 'approved' ? 'AI checked' : 'Rule checked'}
                    </span>
                    <time className="mono chat-time" dateTime={msg.created_at}>
                      {formatMessageTime(msg.created_at)}
                    </time>
                  </span>
                </div>
                <p className="chat-text">{msg.text}</p>
              </li>
            )
          })}
        </ul>
      )}

      <div className="chat-composer-wrap">
        {!authLoading && !isAuthenticated ? (
          <div className="chat-auth-prompt">
            <span>Sign in to join the live fan chat.</span>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <Link to={`/login?next=${encodedNext}`} className="btn btn-primary btn-sm">
                Log in
              </Link>
              <Link to={`/signup?next=${encodedNext}`} className="btn btn-secondary btn-sm">
                Sign up
              </Link>
            </div>
          </div>
        ) : (
          <form className="chat-composer" onSubmit={handleSubmit} noValidate>
            {activeError && (
              <div
                id="chat-error-alert"
                className={`alert ${activeError.isModeration ? 'alert-warn' : 'alert-error'}`}
                role="alert"
              >
                {activeError.isModeration ? (
                  <ShieldAlert size={16} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
                ) : (
                  <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
                )}
                <span>{activeError.message}</span>
              </div>
            )}
            <label htmlFor="chat-message-input" className="sr-only">
              Chat message
            </label>
            <div className="chat-input-row">
              <textarea
                id="chat-message-input"
                className="form-input chat-textarea"
                rows={2}
                maxLength={MAX_CHAT_LENGTH}
                placeholder={
                  isDisconnected
                    ? 'Reconnect to send messages…'
                    : 'Share your reaction to the over…'
                }
                value={draft}
                disabled={sendMutation.isPending || isDisconnected}
                onChange={(e) => {
                  setDraft(e.target.value)
                  if (activeError) setFormError(null)
                }}
              />
              <button
                id="chat-send-btn"
                type="submit"
                className="btn btn-primary chat-send-btn"
                disabled={sendMutation.isPending || isDisconnected || !draft.trim()}
              >
                <Send size={15} aria-hidden="true" />
                {sendMutation.isPending ? 'Sending…' : 'Send'}
              </button>
            </div>
            <div className="chat-composer-footer">
              <span className="form-hint">
                {draft.trim().length}/{MAX_CHAT_LENGTH} characters
              </span>
              {isDisconnected && (
                <span className="form-hint">Sending paused while stream is offline.</span>
              )}
            </div>
          </form>
        )}
      </div>
    </div>
  )
}
