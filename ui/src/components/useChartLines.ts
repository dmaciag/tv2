import { useEffect, useRef, useState, type RefObject } from 'react'
import type { IChartApi } from 'lightweight-charts'
import type { Row } from './historyBars'
import { LinesPrimitive, type PlacedLine } from './linesPrimitive'

export type Tool = 'cursor' | 'horizontal' | 'vertical'

/** A line as saved. A horizontal line belongs to one series; a date is the same on all of them. */
type Line = { id: string } & ({ kind: 'horizontal'; view: string; price: number } | { kind: 'vertical'; time: number })

const STORAGE_KEY = 'history-lines'
/** How close to a line, in pixels, a click has to be to select it. */
const REACH = 6

function load(): Line[] {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '[]')
  } catch {
    return []
  }
}

const dateLabel = (time: number) =>
  new Date(time * 1000).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' })

/** The position of the bar a time falls in: the last one starting at or before it. */
function barAt(rows: Row[], time: number) {
  const after = rows.findIndex((r) => Number(r.time) > time)
  return Math.max(0, (after === -1 ? rows.length : after) - 1)
}

/**
 * Horizontal and vertical lines on the chart: placed with a toolbar tool, selected by clicking,
 * removed with Delete, and kept in this browser. Call it after the effect that creates the chart.
 */
export function useChartLines(
  container: RefObject<HTMLDivElement | null>,
  chartRef: RefObject<IChartApi | null>,
  rows: Row[],
  view: string,
) {
  const [lines, setLines] = useState<Line[]>(load)
  const [tool, setTool] = useState<Tool>('cursor')
  const [selected, setSelected] = useState<string | null>(null)
  /** The line being placed, while the mouse button is down. */
  const [preview, setPreview] = useState<Line | null>(null)
  const primitives = useRef<LinesPrimitive[]>([])
  /** Where the mouse button went down. A ref, as the listeners are replaced on every redraw. */
  const downAt = useRef<{ x: number; y: number } | null>(null)

  useEffect(() => localStorage.setItem(STORAGE_KEY, JSON.stringify(lines)), [lines])

  useEffect(() => {
    primitives.current = (chartRef.current?.panes() ?? []).map((pane, i) => {
      const primitive = new LinesPrimitive(i === 0)
      pane.getSeries()[0]?.attachPrimitive(primitive)
      return primitive
    })
  }, [chartRef, rows])

  const shown = (preview ? [...lines, preview] : lines).filter((l) => l.kind === 'vertical' || l.view === view)
  const placed = (line: Line): PlacedLine & { id: string } => {
    const isSelected = line.id === selected
    return line.kind === 'horizontal'
      ? { id: line.id, kind: line.kind, price: line.price, label: line.price.toFixed(2), selected: isSelected }
      : {
          id: line.id,
          kind: line.kind,
          index: barAt(rows, line.time),
          label: dateLabel(line.time),
          selected: isSelected,
        }
  }

  useEffect(() => {
    const drawn = rows.length ? shown.map(placed) : []
    for (const primitive of primitives.current) primitive.set(drawn)
  })

  // While a tool is chosen, dragging places a line, so it must not also scroll the chart.
  useEffect(() => {
    chartRef.current?.applyOptions({ handleScroll: { pressedMouseMove: tool === 'cursor' } })
  }, [chartRef, rows, tool])

  useEffect(() => {
    const element = container.current
    if (!element) return
    const point = (event: PointerEvent) => {
      const box = element.getBoundingClientRect()
      return { x: event.clientX - box.left, y: event.clientY - box.top }
    }

    /** The line the current tool would place at a point, or null where it can't. */
    const lineAt = ({ x, y }: { x: number; y: number }): Line | null => {
      const chart = chartRef.current
      if (!chart || rows.length === 0 || x < 0 || x > chart.timeScale().width()) return null
      const id = crypto.randomUUID()
      if (tool === 'horizontal') {
        const main = chart.panes()[0]
        const price = y >= 0 && y <= main.getHeight() ? main.getSeries()[0].coordinateToPrice(y) : null
        return price === null ? null : { id, kind: 'horizontal', view, price }
      }
      const index = chart.timeScale().coordinateToLogical(x)
      if (index === null) return null
      const row = rows[Math.min(rows.length - 1, Math.max(0, Math.round(index)))]
      return { id, kind: 'vertical', time: Number(row.time) }
    }

    const down = (event: PointerEvent) => {
      if (event.button !== 0) return
      downAt.current = point(event)
      if (tool !== 'cursor') setPreview(lineAt(downAt.current))
    }
    const move = (event: PointerEvent) => {
      if (downAt.current && tool !== 'cursor') setPreview(lineAt(point(event)))
    }
    const up = (event: PointerEvent) => {
      if (!downAt.current) return
      const at = point(event)
      const moved = Math.hypot(at.x - downAt.current.x, at.y - downAt.current.y)
      downAt.current = null
      if (tool !== 'cursor') {
        const line = lineAt(at)
        setPreview(null)
        if (line) {
          setLines((all) => [...all, line])
          setTool('cursor')
        }
        return
      }
      if (moved > 4) return // that was a scroll, not a click
      const mainHeight = chartRef.current?.panes()[0].getHeight() ?? 0
      const hit = shown.map(placed).find((line) => {
        const position = primitives.current[0]?.position(line)
        if (position === null || position === undefined) return false
        if (line.kind === 'vertical') return Math.abs(at.x - position) <= REACH
        return at.y <= mainHeight && Math.abs(at.y - position) <= REACH
      })
      setSelected(hit?.id ?? null)
    }

    element.addEventListener('pointerdown', down)
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
    return () => {
      element.removeEventListener('pointerdown', down)
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', up)
    }
  })

  const remove = () => {
    setLines((all) => all.filter((l) => l.id !== selected))
    setSelected(null)
  }

  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      if (!container.current?.offsetParent) return // another page is showing
      if (event.key === 'Escape') {
        setTool('cursor')
        setSelected(null)
        setPreview(null)
      } else if ((event.key === 'Delete' || event.key === 'Backspace') && selected) {
        event.preventDefault()
        remove()
      }
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  })

  const hasSelection = shown.some((l) => l.id === selected)
  return { tool, setTool, hasSelection, remove }
}
