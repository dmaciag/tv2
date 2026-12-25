import { useState, type KeyboardEvent } from 'react'
import type { SavedView } from '../api/savedViewApi'
import { matchesTicker, savedViewLabel } from './savedViewLabels'

interface Props {
  views: SavedView[]
  onPick: (view: SavedView) => void
}

/** A chart's list of saved views, narrowed by typing part of a ticker. */
export function SavedViewPicker({ views, onPick }: Props) {
  const [text, setText] = useState('')
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0) // the row Enter picks
  const matches = views.filter((v) => matchesTicker(v, text))

  function pick(view: SavedView) {
    setText('')
    setOpen(false)
    // Leave the box, so that the same view can be picked again and Ctrl+Z acts on the chart.
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()
    onPick(view)
  }

  function handleKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === 'Enter') {
      e.preventDefault() // the box is inside the ticker form, which would load its ticker
      if (open && matches[active]) pick(matches[active])
    } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      setOpen(true)
      const next = active + (e.key === 'ArrowDown' ? 1 : -1)
      const row = Math.max(0, Math.min(next, matches.length - 1))
      setActive(row)
      e.currentTarget.parentElement?.querySelectorAll('li')[row]?.scrollIntoView({ block: 'nearest' })
    } else if (e.key === 'Escape') {
      setText('')
      setOpen(false)
    }
  }

  return (
    <div className="saved-view-picker">
      <input
        role="combobox"
        aria-expanded={open}
        aria-label="Open a saved view"
        title="Open a saved view in this chart, at its timeframe and dates. Type a ticker to narrow the list."
        placeholder={views.length ? `Saved views (${views.length}): type a ticker` : 'No saved views yet'}
        disabled={views.length === 0}
        value={text}
        onFocus={() => setOpen(true)}
        onClick={() => setOpen(true)}
        onBlur={() => {
          setText('')
          setOpen(false)
        }}
        onChange={(e) => {
          setText(e.target.value)
          setActive(0)
          setOpen(true)
        }}
        onKeyDown={handleKeyDown}
      />
      {open && views.length > 0 && (
        // Keeps the focus in the box while clicking or scrolling the list
        <ul role="listbox" onMouseDown={(e) => e.preventDefault()}>
          {matches.map((v, i) => (
            <li
              key={v.id}
              role="option"
              aria-selected={i === active}
              onMouseEnter={() => setActive(i)}
              onClick={() => pick(v)}
            >
              {savedViewLabel(v)}
            </li>
          ))}
          {matches.length === 0 && <li className="none">No saved view matches “{text}”</li>}
        </ul>
      )}
    </div>
  )
}
