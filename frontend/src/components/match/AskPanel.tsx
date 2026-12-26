import { useEffect, useRef, useState, type FormEvent } from 'react'
import { AlertTriangle, ShieldCheck, ShieldOff, Sparkles } from 'lucide-react'
import { askMatchQuestion } from '../../api/ai'
import { ApiError } from '../../api/client'
import { useAuth } from '../../context/AuthContext'
import type { AskQuestionResponse, MatchDetail } from '../../types/api'

const MAX_QUESTION_LENGTH = 400

const SAMPLE_QUESTIONS = [
  'Who is the top scorer?',
  'Which bowler has taken the most wickets?',
  'What is the current run rate?',
  'How many runs are needed to win?',
  'Which batter has the highest strike rate?',
  'Who won the 2011 World Cup?',
]

interface AskPanelProps {
  match: MatchDetail
}

function sourceLabel(source: AskQuestionResponse['source']): string {
  switch (source) {
    case 'llm':
      return 'AI (verified facts)'
    case 'template_fallback':
      return 'Verified SQL facts'
    case 'policy_refusal':
      return 'Refused (out of scope)'
  }
}

export function AskPanel({ match }: AskPanelProps) {
  const { token } = useAuth()
  const [question, setQuestion] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [result, setResult] = useState<{
    matchId: string
    question: string
    data: AskQuestionResponse
  } | null>(null)
  const [error, setError] = useState<{ matchId: string; message: string } | null>(null)
  const abortRef = useRef<AbortController | null>(null)

  useEffect(() => {
    return () => {
      abortRef.current?.abort()
    }
  }, [match.id])

  const submitQuestion = async (rawText: string) => {
    const trimmed = rawText.trim()
    if (!trimmed) {
      setError({ matchId: match.id, message: 'Enter a question about the match first.' })
      return
    }
    if (trimmed.length > MAX_QUESTION_LENGTH) {
      setError({
        matchId: match.id,
        message: `Questions must be ${MAX_QUESTION_LENGTH} characters or fewer.`,
      })
      return
    }
    if (submitting) return

    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller
    const targetMatchId = match.id

    setError(null)
    setSubmitting(true)
    try {
      const response = await askMatchQuestion(targetMatchId, trimmed, {
        token,
        signal: controller.signal,
      })
      if (controller.signal.aborted) return
      setResult({ matchId: targetMatchId, question: trimmed, data: response })
    } catch (err) {
      if (controller.signal.aborted) return
      if (err instanceof ApiError) {
        if (err.status === 429) {
          const waitHint = err.retryAfterSeconds
            ? ` Please wait ${err.retryAfterSeconds}s before asking again.`
            : ''
          setError({
            matchId: targetMatchId,
            message: `Too many questions right now.${waitHint}`,
          })
        } else {
          setError({ matchId: targetMatchId, message: err.message })
        }
      } else {
        setError({
          matchId: targetMatchId,
          message: err instanceof Error ? err.message : 'Unable to reach Ask the Match.',
        })
      }
    } finally {
      if (abortRef.current === controller) {
        setSubmitting(false)
      }
    }
  }

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    void submitQuestion(question)
  }

  const activeResult = result?.matchId === match.id ? result : null
  const activeError = error?.matchId === match.id ? error : null

  return (
    <div className="ask-panel">
      <div className="ask-header">
        <h2 className="scorecard-heading" style={{ marginBottom: 4 }}>
          Ask the Match · {match.id}
        </h2>
        <p className="form-hint">
          Grounded strictly in stored PostgreSQL match data. Numbers are verified against SQL
          facts; unsupported questions are explicitly refused.
        </p>
      </div>

      <div className="filter-row" style={{ marginBottom: 14 }}>
        {SAMPLE_QUESTIONS.map((sample) => (
          <button
            key={sample}
            type="button"
            className="filter-pill"
            disabled={submitting}
            onClick={() => {
              setQuestion(sample)
              void submitQuestion(sample)
            }}
          >
            {sample}
          </button>
        ))}
      </div>

      <form className="ask-form" onSubmit={handleSubmit} noValidate>
        <label htmlFor="ask-question-input" className="sr-only">
          Ask a question about this match
        </label>
        <div className="chat-input-row">
          <input
            id="ask-question-input"
            type="text"
            className="form-input"
            maxLength={MAX_QUESTION_LENGTH}
            placeholder="e.g., Who is the top scorer or what is the current run rate?"
            value={question}
            disabled={submitting}
            onChange={(e) => {
              setQuestion(e.target.value)
              if (activeError) setError(null)
            }}
          />
          <button
            id="ask-submit-btn"
            type="submit"
            className="btn btn-primary chat-send-btn"
            disabled={submitting || !question.trim()}
          >
            <Sparkles size={15} aria-hidden="true" />
            {submitting ? 'Checking…' : 'Ask'}
          </button>
        </div>
        <div className="chat-composer-footer">
          <span className="form-hint">
            {question.trim().length}/{MAX_QUESTION_LENGTH} characters
          </span>
        </div>
      </form>

      {activeError && (
        <div id="ask-error-alert" className="alert alert-error" role="alert" style={{ marginTop: 14 }}>
          <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
          <span>{activeError.message}</span>
        </div>
      )}

      {submitting && (
        <p className="empty-text" role="status" style={{ padding: '20px 0' }}>
          Querying verified match data…
        </p>
      )}

      {!submitting && activeResult && (
        <div
          id="ask-answer-card"
          className={`ask-answer-card${activeResult.data.refused ? ' ask-answer-refused' : ''}`}
          role="region"
          aria-live="polite"
          aria-label="Ask the Match response"
        >
          <div className="ask-answer-meta">
            <span
              className={`badge ${activeResult.data.refused ? 'badge-warn' : 'badge-live'}`}
            >
              {activeResult.data.refused ? (
                <ShieldOff size={12} aria-hidden="true" />
              ) : (
                <ShieldCheck size={12} aria-hidden="true" />
              )}
              {sourceLabel(activeResult.data.source)}
            </span>
            <span className="mono form-hint">intent: {activeResult.data.intent}</span>
          </div>
          <p className="ask-question-echo">“{activeResult.question}”</p>
          <p className="ask-answer-text">{activeResult.data.answer}</p>
          {activeResult.data.sources.length > 0 && (
            <p className="form-hint" style={{ marginTop: 10 }}>
              Sources: <span className="mono">{activeResult.data.sources.join(' · ')}</span>
            </p>
          )}
        </div>
      )}
    </div>
  )
}
