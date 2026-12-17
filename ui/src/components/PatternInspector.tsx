import { useState } from 'react'
import type { Pattern, PatternLabel, PatternScores } from '../types/pattern'
import './PatternInspector.css'

const SCORES: [keyof PatternScores, string][] = [
  ['climb', 'Sharp climb'],
  ['top', 'Rounded top'],
  ['hold', 'Stays up, above −DI'],
  ['plateau', 'Plateau'],
  ['smoothness', 'ADX smoothness'],
  ['di', '−DI and +DI'],
  ['taper', 'Downward taper'],
  ['reference', 'Reference match'],
]

interface Props {
  pattern: Pattern
  /** False when the bars are made up or edited, which must not end up as training examples. */
  canJudge: boolean
  onJudge: (pattern: Pattern, label: PatternLabel) => Promise<void>
  onClose: () => void
}

export function PatternInspector({ pattern, canJudge, onJudge, onClose }: Props) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const when = (time: number | null) =>
    time === null
      ? '–'
      : new Date(time * 1000).toLocaleDateString(undefined, {
          year: 'numeric',
          month: 'short',
          day: 'numeric',
          timeZone: 'UTC',
        })

  function judge(label: PatternLabel) {
    setBusy(true)
    setError(null)
    onJudge(pattern, label)
      .catch((err: Error) => setError(err.message))
      .finally(() => setBusy(false))
  }

  const { secondary_peak: secondary } = pattern
  const facts: [string, string][] = [
    ['Pattern', `${when(pattern.start)} – ${when(pattern.end)}`],
    ['First detected', when(pattern.detected_at)],
    ['Primary peak', when(pattern.primary_peak)],
    ['Rounded top', `${when(pattern.top_start)} – ${when(pattern.top_end)}`],
    ['Plateau', `${when(pattern.plateau_start)} – ${when(pattern.plateau_end)}`],
    ['Secondary peak', secondary ? `${when(secondary.time)} (ADX ${secondary.value.toFixed(1)})` : 'None'],
    ['Late +DI crossover', pattern.late_crossover === null ? 'Not yet' : when(pattern.late_crossover)],
  ]

  return (
    <aside className="pattern-inspector" aria-label="Pattern details">
      <header>
        <strong>Shoe · {pattern.scores.overall.toFixed(0)}</strong>
        <span>{pattern.status}</span>
        <button type="button" onClick={onClose} aria-label="Close pattern details">
          ×
        </button>
      </header>
      <dl className="pattern-scores">
        {SCORES.map(([key, name]) => (
          <div key={key}>
            <dt>{name}</dt>
            <dd>
              <i style={{ width: `${pattern.scores[key]}%` }} />
            </dd>
            <dd>{pattern.scores[key].toFixed(0)}</dd>
          </div>
        ))}
      </dl>
      <ul>
        {pattern.reasons.map((reason) => (
          <li key={reason}>{reason}</li>
        ))}
      </ul>
      <dl className="pattern-facts">
        {facts.map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      {canJudge ? (
        <div className="pattern-verdict">
          {(['accepted', 'rejected'] as const).map((label) => (
            <button
              key={label}
              type="button"
              className={pattern.label === label ? `active ${label}` : ''}
              aria-pressed={pattern.label === label}
              disabled={busy}
              onClick={() => judge(label)}
              title="Saved as a training example. Click again to take it back."
            >
              {label === 'accepted' ? 'Accept' : 'Reject'}
            </button>
          ))}
        </div>
      ) : (
        <p>These bars are edited or made up, so this pattern can't be accepted or rejected.</p>
      )}
      {error && (
        <p className="pattern-error" role="alert">
          Not saved: {error}
        </p>
      )}
    </aside>
  )
}
