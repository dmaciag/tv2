import { useState, type KeyboardEvent } from 'react'

import { ratioMatchApi, type RatioPreset, type SavedPattern } from '../api/ratioMatchApi'

export const PATTERN_TIMEFRAMES = [
  '1H', '2H', '3H', '4H', '6H', '8H', '1D', '2D', '3D', '4D', '5D', '6D', '7D', '1W', '2W', '3W', '4W',
] as const

const MAX_TAGS = 2
const TICKER = /^\^?[A-Z0-9][A-Z0-9.=-]{0,15}$/
/** The pattern's key: the tickers on each side in any order, and the timeframe. No two saved patterns share one. */
export const patternId = (p: RatioPreset) =>
  `${[...p.numerators].sort().join('*')}/${[...p.denominators].sort().join('*')}|${p.timeframe}`

export const patternName = (p: RatioPreset) => {
  const basket = (t: string[]) => (t.length > 1 ? `(${t.map((x) => `${x}^0.5`).join('*')})` : t[0])
  return `${basket(p.numerators)}/${basket(p.denominators)}`
}

interface TagsProps {
  label: string
  tags: string[]
  others: string[]
  disabled: boolean
  onChange: (tags: string[]) => void
}

/** Tickers as tags: type one, Enter adds it. Backspace in an empty box takes the last one off. */
function Tags({ label, tags, others, disabled, onChange }: TagsProps) {
  const [text, setText] = useState('')
  const full = tags.length >= MAX_TAGS
  const wanted = text.trim().toUpperCase()
  const invalid = !!wanted && (!TICKER.test(wanted) || tags.includes(wanted) || others.includes(wanted))

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'Enter') {
      event.preventDefault()
      if (wanted && !invalid && !full) {
        onChange([...tags, wanted])
        setText('')
      }
    } else if (event.key === 'Backspace' && !text && tags.length) {
      onChange(tags.slice(0, -1))
    }
  }

  return (
    <div className="pattern-tags" aria-label={label} data-invalid={invalid || undefined}>
      {tags.map((t) => (
        <span key={t} className="pattern-tag">
          {t}
          <button type="button" aria-label={`Remove ${t}`} disabled={disabled} onClick={() => onChange(tags.filter((x) => x !== t))}>
            ×
          </button>
        </span>
      ))}
      {!full && (
        <input
          value={text}
          placeholder={label}
          disabled={disabled}
          spellCheck={false}
          onChange={(e) => setText(e.target.value.toUpperCase())}
          onKeyDown={onKeyDown}
        />
      )}
    </div>
  )
}

interface Props {
  patterns: SavedPattern[]
  chosen: Set<string>
  disabled: boolean
  onPatterns: (patterns: SavedPattern[]) => void
  onChosen: (chosen: Set<string>) => void
}

/** The saved historical patterns, each a pair and a bar size, and the always-open row that adds one. */
export function SavedPatterns({ patterns, chosen, disabled, onPatterns, onChosen }: Props) {
  const [numerators, setNumerators] = useState<string[]>([])
  const [denominators, setDenominators] = useState<string[]>([])
  const [timeframe, setTimeframe] = useState('1W')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const draft = { numerators, denominators, timeframe }
  const taken = new Set(patterns.map(patternId))
  const duplicate = taken.has(patternId(draft))
  const all = patterns.length > 0 && patterns.every((p) => chosen.has(patternId(p)))

  function toggle(id: string) {
    const next = new Set(chosen)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    onChosen(next)
  }

  /** Runs one change against the database, showing why it failed if it did. */
  async function change(work: () => Promise<void>) {
    setBusy(true)
    setError(null)
    try {
      await work()
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const save = () =>
    change(async () => {
      if (duplicate) return
      const saved = await ratioMatchApi.addPattern(draft)
      onPatterns([...patterns, saved])
      setNumerators([])
      setDenominators([])
    })

  /** A new timeframe for a saved pattern, unless that pair already has one saved at it. */
  const retime = (p: SavedPattern, timeframe: string) =>
    change(async () => {
      const id = patternId(p)
      const next = patternId({ ...p, timeframe })
      if (taken.has(next)) return
      const moved = await ratioMatchApi.retimePattern(p.id, timeframe)
      onPatterns(patterns.map((x) => (x.id === p.id ? moved : x)))
      if (chosen.has(id)) {
        const picked = new Set(chosen)
        picked.delete(id)
        picked.add(next)
        onChosen(picked)
      }
    })

  const remove = (p: SavedPattern) =>
    change(async () => {
      await ratioMatchApi.deletePattern(p.id)
      onPatterns(patterns.filter((x) => x.id !== p.id))
      const next = new Set(chosen)
      next.delete(patternId(p))
      onChosen(next)
    })

  return (
    <div className="saved-patterns">
      <div className="pattern-add" role="group" aria-label="Add a historical pattern">
        <Tags label="Numerator" tags={numerators} others={denominators} disabled={disabled || busy} onChange={setNumerators} />
        <span className="pattern-divider" aria-hidden>/</span>
        <Tags label="Denominator" tags={denominators} others={numerators} disabled={disabled || busy} onChange={setDenominators} />
        <select className="pattern-timeframe" value={timeframe} disabled={disabled || busy} aria-label="Timeframe"
          onChange={(e) => setTimeframe(e.target.value)}>
          {PATTERN_TIMEFRAMES.map((tf) => (
            <option key={tf} value={tf}>{tf}</option>
          ))}
        </select>
        <button type="button" className="pattern-icon pattern-save" aria-label="Save"
          disabled={disabled || busy || !numerators.length || !denominators.length || duplicate}
          title={duplicate ? 'Already saved' : 'Save'} onClick={save}>
          ✓
        </button>
        <button type="button" className="pattern-icon pattern-clear" aria-label="Clear"
          disabled={disabled || busy || (!numerators.length && !denominators.length)} title="Clear" onClick={() => {
            setNumerators([])
            setDenominators([])
          }}>
          ×
        </button>
      </div>

      <button type="button" className="ratio-box" aria-pressed={all} disabled={disabled || busy || !patterns.length}
        onClick={() => onChosen(all ? new Set() : new Set(patterns.map(patternId)))}>
        Select all historical patterns
      </button>
      <div className="pattern-list">
        {patterns.map((p) => {
          const id = patternId(p)
          return (
            <div key={p.id} className="pattern-row">
              <button type="button" className="ratio-box pattern-pick" aria-pressed={chosen.has(id)} disabled={disabled || busy}
                onClick={() => toggle(id)}>
                {patternName(p)}
              </button>
              <select className="pattern-timeframe" value={p.timeframe} disabled={disabled || busy}
                aria-label={`Timeframe of ${patternName(p)}`} onChange={(e) => retime(p, e.target.value)}>
                {PATTERN_TIMEFRAMES.map((tf) => (
                  <option key={tf} value={tf} disabled={tf !== p.timeframe && taken.has(patternId({ ...p, timeframe: tf }))}>
                    {tf}
                  </option>
                ))}
              </select>
              <button type="button" className="pattern-icon pattern-clear" aria-label={`Delete ${patternName(p)} ${p.timeframe}`}
                disabled={disabled || busy} onClick={() => remove(p)}>
                ×
              </button>
            </div>
          )
        })}
      </div>
      {error && <span className="recognition-error" role="alert">{error}</span>}
      <span className="ratio-hint">{chosen.size ? `${chosen.size} of ${patterns.length} selected` : 'Select at least one to run'}</span>
    </div>
  )
}
