import type {
  IChartApi,
  IPrimitivePaneRenderer,
  IPrimitivePaneView,
  ISeriesPrimitive,
  Logical,
  SeriesAttachedParameter,
  Time,
} from 'lightweight-charts'
import type { FibLevel } from '../api/fibApi'
import type { Candle } from '../types/candle'
import { indexAtTime, timeAtIndex } from '../types/viewport'

export interface ChartPoint {
  time: number
  price: number
}

/** A side border, the corner handle of one of the two picked points, or the body. */
type FibPart = 'left' | 'right' | 'p0' | 'p1' | 'move'

const HIT_PX = 8
const REMOVE_PX = 20
const HANDLE_PX = 8

const CURSORS: Record<FibPart, string> = {
  left: 'ew-resize',
  right: 'ew-resize',
  p0: 'nwse-resize',
  p1: 'nwse-resize',
  move: 'move',
}

interface Level {
  ratio: number
  price: number
  color: string
}

type DrawTarget = Parameters<IPrimitivePaneRenderer['draw']>[0]

export class FibPrimitive implements ISeriesPrimitive<Time> {
  private points: ChartPoint[] = []
  private ratios: FibLevel[] = []
  private candles: Candle[] = []
  private selected = false
  private params: SeriesAttachedParameter<Time> | null = null

  /** Told on every redraw where the remove button goes; null while there is nothing selected. */
  onRemoveButton: (at: { x: number; y: number } | null) => void = () => {}

  attached(params: SeriesAttachedParameter<Time>) {
    this.params = params
  }

  detached() {
    this.params = null
  }

  set(points: ChartPoint[], ratios: FibLevel[], candles: Candle[]) {
    this.points = points
    this.ratios = [...ratios].sort((a, b) => a.level - b.level)
    this.candles = candles
    if (points.length < 2) this.selected = false
    this.params?.requestUpdate()
  }

  setSelected(selected: boolean) {
    if (this.selected === selected) return
    this.selected = selected
    this.params?.requestUpdate()
  }

  isSelected() {
    return this.selected
  }

  /** The two points, once both are placed. */
  drawn(): [ChartPoint, ChartPoint] | null {
    const [first, second] = this.points
    return second && this.candles.length ? [first, second] : null
  }

  /** The bar position a point sits on; on another timeframe, the bar containing its time. */
  barIndex(point: ChartPoint): number {
    // Past the last bar this carries on in bar-sized steps, so a border can sit in the empty space.
    return Math.floor(indexAtTime(this.candles, point.time) + 0.5 + 1e-6)
  }

  timeAtBar(index: number): number {
    return timeAtIndex(this.candles, index - 0.5)
  }

  private x(point: ChartPoint): number | null {
    if (!this.candles.length) return null
    return this.params!.chart.timeScale().logicalToCoordinate(this.barIndex(point) as Logical)
  }

  /** 0 is the second point (the bottom), 1 the first (the top). */
  private levels(): Level[] {
    const [top, bottom] = this.points
    if (!bottom) return []
    return this.ratios.map(({ level, color }) => ({
      ratio: level,
      color,
      price: bottom.price + (top.price - bottom.price) * level,
    }))
  }

  /** Where the drawing is on screen. */
  private geometry() {
    const points = this.drawn()
    if (!this.params || !points) return null
    const { series } = this.params
    const xs = points.map((p) => this.x(p))
    const ys = points.map((p) => series.priceToCoordinate(p.price))
    if (xs[0] === null || xs[1] === null || ys[0] === null || ys[1] === null) return null
    const levelYs = this.levels()
      .map((level) => series.priceToCoordinate(level.price))
      .filter((y) => y !== null) as number[]
    return {
      left: Math.min(xs[0], xs[1]),
      right: Math.max(xs[0], xs[1]),
      y0: ys[0] as number,
      y1: ys[1] as number,
      top: Math.min(ys[0], ys[1], ...levelYs),
      bottom: Math.max(ys[0], ys[1], ...levelYs),
      levelYs,
    }
  }

  /** What part of the drawing a spot in the price pane is on. */
  partAt(x: number, y: number): FibPart | null {
    const g = this.geometry()
    if (!g || x < g.left - HIT_PX || x > g.right + HIT_PX) return null
    const near = (a: number, b: number) => Math.abs(a - b) <= HIT_PX
    // The corner handles, at level 1's left end and level 0's right end. They sit on the borders,
    // so they are tried before the borders themselves.
    if (near(x, g.left) && near(y, g.y0)) return 'p0'
    if (near(x, g.right) && near(y, g.y1)) return 'p1'
    if (y >= g.top - HIT_PX && y <= g.bottom + HIT_PX && (near(x, g.left) || near(x, g.right))) {
      return Math.abs(x - g.left) < Math.abs(x - g.right) ? 'left' : 'right'
    }
    const inBox = y >= Math.min(g.y0, g.y1) && y <= Math.max(g.y0, g.y1)
    return inBox || g.levelYs.some((ly) => near(y, ly)) ? 'move' : null
  }

  /** Whether a spot in the price pane is on one of the drawn levels. */
  isOnLevel(x: number, y: number) {
    const g = this.geometry()
    if (!g || x < g.left - HIT_PX || x > g.right + HIT_PX) return false
    return g.levelYs.some((ly) => Math.abs(ly - y) <= HIT_PX)
  }

  paneViews(): IPrimitivePaneView[] {
    return [{ renderer: () => ({ draw: (target) => this.draw(target) }) }]
  }

  private draw(target: DrawTarget) {
    const [p1, p2] = this.points
    if (!this.params || !p1) {
      this.onRemoveButton(null)
      return
    }
    const { series } = this.params
    const y = (price: number) => series.priceToCoordinate(price)

    target.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
      const anchors = this.points.map((p) => ({ x: this.x(p), y: y(p.price) }))
      ctx.setLineDash([4, 4])
      ctx.strokeStyle = '#787b86'
      ctx.lineWidth = 1
      ctx.beginPath()
      anchors.forEach((a, i) => {
        if (a.x === null || a.y === null) return
        if (i === 0) ctx.moveTo(a.x, a.y)
        else ctx.lineTo(a.x, a.y)
      })
      ctx.stroke()
      ctx.setLineDash([])

      const g = p2 ? this.geometry() : null
      if (!g) {
        this.onRemoveButton(null)
        return
      }

      const levels = this.levels()
      levels.forEach((level, i) => {
        const ly = y(level.price)
        if (ly === null) return
        const next = levels[i + 1] && y(levels[i + 1].price)
        if (next != null) {
          ctx.fillStyle = `${level.color}14`
          ctx.fillRect(g.left, Math.min(ly, next), g.right - g.left, Math.abs(next - ly))
        }
        ctx.strokeStyle = level.color
        ctx.beginPath()
        ctx.moveTo(g.left, ly)
        ctx.lineTo(g.right, ly)
        ctx.stroke()
        ctx.fillStyle = level.color
        ctx.font = '11px sans-serif'
        ctx.textBaseline = 'middle'
        ctx.fillText(`${level.ratio} (${Number(level.price.toPrecision(5))})`, g.right + 8, ly)
      })

      if (!this.selected) {
        this.onRemoveButton(null)
        return
      }

      ctx.strokeStyle = '#2962ff'
      ctx.strokeRect(g.left, g.top, g.right - g.left, g.bottom - g.top)
      const middleY = (g.top + g.bottom) / 2
      ctx.fillStyle = '#ffffff'
      for (const [hx, hy] of [
        [g.left, middleY],
        [g.right, middleY],
        [g.left, g.y0],
        [g.right, g.y1],
      ]) {
        ctx.fillRect(hx - HANDLE_PX / 2, hy - HANDLE_PX / 2, HANDLE_PX, HANDLE_PX)
        ctx.strokeRect(hx - HANDLE_PX / 2, hy - HANDLE_PX / 2, HANDLE_PX, HANDLE_PX)
      }

      // Above the top right corner, kept on screen while any of the drawing is.
      const onScreen = g.right >= 0 && g.left <= mediaSize.width && g.bottom >= 0 && g.top <= mediaSize.height
      const clamp = (v: number, max: number) => Math.min(Math.max(v, 0), max)
      this.onRemoveButton(
        onScreen
          ? {
              x: clamp(g.right - REMOVE_PX, mediaSize.width - REMOVE_PX),
              y: clamp(g.top - REMOVE_PX - 4, mediaSize.height - REMOVE_PX),
            }
          : null,
      )
    })
  }
}

/**
 * Selecting a drawn Fib with a click, and dragging its borders, its two corners or the whole of it.
 * Call before adding other pointerdown listeners to `container`: a press on the drawing is kept from
 * them and from the chart, which would otherwise pan.
 */
export function attachFibEditing(
  container: HTMLElement,
  chart: IChartApi,
  fib: FibPrimitive,
  /** Null while the drawing cannot be edited, e.g. while clicks are picking bars. */
  editor: () => ((points: ChartPoint[]) => void) | null,
  remove: () => void,
): () => void {
  let drag: {
    pointerId: number
    part: FibPart
    x: number
    y: number
    logical: number
    points: [ChartPoint, ChartPoint]
  } | null = null

  const locate = (clientX: number, clientY: number) => {
    const rect = container.getBoundingClientRect()
    const x = clientX - rect.left
    const y = clientY - rect.top
    const inPricePane = x <= chart.timeScale().width() && y <= chart.panes()[0].getHeight()
    return { x, y, part: inPricePane && editor() ? fib.partAt(x, y) : null }
  }
  const showCursor = (part: FibPart | null) => {
    if (part) container.dataset.fibCursor = CURSORS[part]
    else delete container.dataset.fibCursor
  }

  const down = (e: PointerEvent) => {
    if (e.button !== 0) return
    const { x, y, part } = locate(e.clientX, e.clientY)
    fib.setSelected(!!part)
    const points = fib.drawn()
    const logical = chart.timeScale().coordinateToLogical(x)
    if (!part || !points || logical === null) return
    // Cancelling the press also stops the mouse events the chart pans with.
    e.preventDefault()
    e.stopImmediatePropagation()
    container.setPointerCapture(e.pointerId)
    drag = { pointerId: e.pointerId, part, x, y, logical, points }
  }

  const touchStart = (e: TouchEvent) => {
    if (drag) e.stopPropagation()
  }

  const move = (e: PointerEvent) => {
    if (!drag) {
      showCursor(e.buttons ? null : locate(e.clientX, e.clientY).part)
      return
    }
    const onChange = editor()
    const series = chart.panes()[0].getSeries()[0]
    if (drag.pointerId !== e.pointerId || !onChange) return
    const { x, y } = locate(e.clientX, e.clientY)
    const logical = chart.timeScale().coordinateToLogical(x)
    if (logical === null) return
    const { part, points } = drag
    const bars = Math.round(logical - drag.logical)
    const dy = y - drag.y
    // A press that has not gone anywhere is only a click.
    if (!bars && Math.abs(x - drag.x) < 2 && Math.abs(dy) < 2) return

    const shiftedPrice = (price: number) => {
      const from = series.priceToCoordinate(price)
      return from === null ? price : (series.coordinateToPrice(from + dy) ?? price)
    }
    const indexes = points.map((p) => fib.barIndex(p))
    const leftmost = indexes[0] <= indexes[1] ? 0 : 1

    // A corner takes its side border with it, and its own point's price.
    const movesLeft = part === 'left' || part === 'p0'
    const movesRight = part === 'right' || part === 'p1'

    onChange(
      points.map((point, i) => {
        if (part === 'move') {
          return { time: fib.timeAtBar(indexes[i] + bars), price: shiftedPrice(point.price) }
        }
        let { time, price } = point
        if (movesLeft && i === leftmost) time = fib.timeAtBar(Math.min(indexes[i] + bars, indexes[1 - i] - 1))
        if (movesRight && i !== leftmost) time = fib.timeAtBar(Math.max(indexes[i] + bars, indexes[1 - i] + 1))
        if (part === `p${i}`) price = shiftedPrice(price)
        return { time, price }
      }),
    )
  }

  const up = (e: PointerEvent) => {
    if (drag?.pointerId === e.pointerId) drag = null
  }
  const leave = () => {
    if (!drag) showCursor(null)
  }

  // Only one chart's drawing stays selected, so that Delete cannot reach one left selected elsewhere.
  const pressedOutside = (e: PointerEvent) => {
    const target = e.target as Element
    // The remove button sits outside the chart but belongs to the selection.
    if (!container.contains(target) && !target.closest('.fib-remove')) fib.setSelected(false)
  }
  const key = (e: KeyboardEvent) => {
    if ((e.key !== 'Delete' && e.key !== 'Backspace') || !fib.isSelected() || !editor()) return
    // In a box or a dialog the key is for what is there.
    const target = e.target as Element
    if (target.closest?.('input, textarea, select, [contenteditable]') || document.querySelector('dialog[open]')) return
    e.preventDefault()
    remove()
  }

  window.addEventListener('pointerdown', pressedOutside, true)
  window.addEventListener('keydown', key)
  container.addEventListener('pointerdown', down, true)
  container.addEventListener('touchstart', touchStart, { capture: true, passive: true })
  container.addEventListener('pointermove', move)
  container.addEventListener('pointerup', up)
  container.addEventListener('pointercancel', up)
  container.addEventListener('pointerleave', leave)
  return () => {
    window.removeEventListener('pointerdown', pressedOutside, true)
    window.removeEventListener('keydown', key)
    container.removeEventListener('pointerdown', down, true)
    container.removeEventListener('touchstart', touchStart, true)
    container.removeEventListener('pointermove', move)
    container.removeEventListener('pointerup', up)
    container.removeEventListener('pointercancel', up)
    container.removeEventListener('pointerleave', leave)
  }
}
