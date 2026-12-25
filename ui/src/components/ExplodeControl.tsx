import { useEffect, useRef, useState } from 'react'
import { EXPLODE_LABELS, VARIATIONS, type ExplodeTarget, type Variation } from '../types/candle'
import { SCENARIOS, type ScenarioId } from '../types/explode'

interface Props {
  /** Timeframes this chart can be exploded into; empty when it can't be. */
  targets: readonly ExplodeTarget[]
  into: ExplodeTarget | undefined
  onIntoChange: (into: ExplodeTarget) => void
  variation: Variation
  onVariationChange: (variation: Variation) => void
  /** The scenario the chart is showing, or null while it shows real bars. */
  active: ScenarioId | null
  busy: boolean
  unavailable: string
  onPick: (scenario: ScenarioId) => void
  onBack: () => void
}

/** The Explode button with its menu of the four types, and the timeframe to explode into beside it. */
export function ExplodeControl(props: Props) {
  const { targets, into, variation, active, busy } = props
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const close = (e: Event) => {
      if (e instanceof KeyboardEvent ? e.key === 'Escape' : !ref.current?.contains(e.target as Node)) setOpen(false)
    }
    window.addEventListener('pointerdown', close, true)
    window.addEventListener('keydown', close)
    return () => {
      window.removeEventListener('pointerdown', close, true)
      window.removeEventListener('keydown', close)
    }
  }, [open])

  return (
    <div className="explode-control" ref={ref}>
      <button
        type="button"
        className={`tint-purple ${active ? 'active' : ''}`}
        aria-haspopup="menu"
        aria-expanded={open}
        disabled={!targets.length || busy}
        onClick={() => setOpen((v) => !v)}
        title={targets.length ? 'Replace this chart with one possible set of lower-timeframe bars' : props.unavailable}
      >
        {busy ? 'Exploding…' : 'Explode ▾'}
      </button>
      <label title={targets.length ? 'The timeframe to explode into' : props.unavailable}>
        into
        <select
          value={into ?? ''}
          disabled={!targets.length || busy}
          onChange={(e) => props.onIntoChange(e.target.value as ExplodeTarget)}
          aria-label="Explode into timeframe"
        >
          {!targets.length && <option value="">-</option>}
          {targets.map((t) => (
            <option key={t} value={t}>
              {EXPLODE_LABELS[t]}
            </option>
          ))}
        </select>
      </label>
      {open && targets.length > 0 && (
        <div className="explode-menu" role="menu">
          {SCENARIOS.map((s) => (
            <button
              key={s.id}
              type="button"
              role="menuitemradio"
              aria-checked={active === s.id}
              className={active === s.id ? 'active' : ''}
              title={s.hint}
              onClick={() => {
                setOpen(false)
                props.onPick(s.id)
              }}
            >
              {s.name}
            </button>
          ))}
          <label className="explode-menu-variation">
            Variation
            <select value={variation} onChange={(e) => props.onVariationChange(e.target.value as Variation)}>
              {VARIATIONS.map((v) => (
                <option key={v.value} value={v.value} title={v.hint}>
                  {v.label}
                </option>
              ))}
            </select>
          </label>
          {active && (
            <button
              type="button"
              role="menuitem"
              className="explode-menu-back"
              onClick={() => {
                setOpen(false)
                props.onBack()
              }}
            >
              Back to real bars
            </button>
          )}
        </div>
      )}
    </div>
  )
}
