import { useState, type FormEvent } from 'react'
import type { FibLevel } from '../api/fibApi'
import { Modal } from './Modal'
import './FibConfigModal.css'

const PALETTE = [
  '#2962ff',
  '#f23645',
  '#ff9800',
  '#4caf50',
  '#9c27b0',
  '#00bcd4',
  '#ffeb3b',
  '#e91e63',
  '#089981',
  '#ffffff',
]

/** The colour last added, remembered while the page is open. */
let lastAdded: string | null = null

/** A colour no level has yet; once all are taken, the one after the last added. */
function nextColor(levels: FibLevel[], last: string | null) {
  const taken = new Set(levels.map((l) => l.color.toLowerCase()))
  const unused = PALETTE.find((c) => c !== last && !taken.has(c))
  return unused ?? PALETTE[(PALETTE.indexOf(last ?? '') + 1) % PALETTE.length]
}

interface Props {
  levels: FibLevel[]
  saveError: string | null
  onChange: (levels: FibLevel[]) => void
  onReset: () => void
  onClose: () => void
}

export function FibConfigModal({ levels, saveError, onChange, onReset, onClose }: Props) {
  const [adding, setAdding] = useState(false)
  const [value, setValue] = useState('')
  const [color, setColor] = useState(PALETTE[0])
  const [added, setAdded] = useState<number | null>(null)

  function startAdding() {
    // Keep a colour already chosen in the open form.
    if (!adding) setColor(nextColor(levels, lastAdded))
    setAdding(true)
  }

  function add(e: FormEvent) {
    e.preventDefault()
    const level = Number(value)
    if (value.trim() === '' || !Number.isFinite(level)) return
    // Entering a ratio that is already there changes its colour.
    onChange([...levels.filter((l) => l.level !== level), { level, color }])
    lastAdded = color
    setAdded(level)
    setValue('')
    setAdding(false)
  }

  return (
    <Modal label="Fib configuration" onClose={onClose}>
      <div className="fib-config">
        <h2>Fib levels</h2>
        <p>0 is the bottom you click, 1 is the top.</p>
        {saveError && (
          <p className="fib-save-error" role="alert">
            Not saved: {saveError}
          </p>
        )}
        <button type="button" className="fib-add" onClick={startAdding} title="Add a level">
          +
        </button>
        {adding && (
          <form onSubmit={add}>
            <input
              type="number"
              step="any"
              value={value}
              onChange={(e) => setValue(e.target.value)}
              placeholder="e.g. 0.886"
              aria-label="New level"
              autoFocus
            />
            <input type="color" value={color} onChange={(e) => setColor(e.target.value)} aria-label="Line colour" />
            <button type="submit">Add</button>
          </form>
        )}
        <ul>
          {[...levels]
            .sort((a, b) => b.level - a.level)
            .map(({ level, color }) => (
              <li key={level} className={level === added ? 'added' : ''}>
                <span>{level}</span>
                <input
                  type="color"
                  value={color}
                  onChange={(e) =>
                    onChange(levels.map((l) => (l.level === level ? { level, color: e.target.value } : l)))
                  }
                  aria-label={`Line colour of ${level}`}
                  title="Line colour"
                />
                <button
                  type="button"
                  onClick={() => onChange(levels.filter((l) => l.level !== level))}
                  aria-label={`Remove ${level}`}
                  title="Remove"
                >
                  ×
                </button>
              </li>
            ))}
        </ul>
        <button type="button" onClick={onReset}>
          Reset to defaults
        </button>
      </div>
    </Modal>
  )
}
