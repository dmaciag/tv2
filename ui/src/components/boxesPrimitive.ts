import type {
  IPrimitivePaneRenderer,
  IPrimitivePaneView,
  ISeriesPrimitive,
  Logical,
  PrimitiveHoveredItem,
  SeriesAttachedParameter,
  Time,
  UTCTimestamp,
} from 'lightweight-charts'

export interface PriceBox {
  start: number
  end: number
  low: number
  high: number
  label: string
  /** Set on a box that can be clicked. */
  id?: string
  tone?: 'selected' | 'dim'
}

const BOX_COLOR = '#f5c518'

type DrawTarget = Parameters<IPrimitivePaneRenderer['draw']>[0]

export class BoxesPrimitive implements ISeriesPrimitive<Time> {
  private boxes: PriceBox[] = []
  private params: SeriesAttachedParameter<Time> | null = null

  attached(params: SeriesAttachedParameter<Time>) {
    this.params = params
  }

  detached() {
    this.params = null
  }

  setBoxes(boxes: PriceBox[]) {
    this.boxes = boxes
    this.params?.requestUpdate()
  }

  paneViews(): IPrimitivePaneView[] {
    return [{ renderer: () => ({ draw: (target) => this.draw(target) }) }]
  }

  /** Where a box is, in pixels from the pane's top left corner. */
  private place(box: PriceBox) {
    if (!this.params) return null
    const { chart, series } = this.params
    const timeScale = chart.timeScale()
    const first = timeScale.timeToIndex(box.start as UTCTimestamp, true)
    const last = timeScale.timeToIndex(box.end as UTCTimestamp, true)
    if (first === null || last === null) return null
    // The chart only places whole bars (it gives 0 for a fraction), so the half bar each side is added here.
    const firstX = timeScale.logicalToCoordinate(first as unknown as Logical)
    const lastX = timeScale.logicalToCoordinate(last as unknown as Logical)
    const top = series.priceToCoordinate(box.high)
    const bottom = series.priceToCoordinate(box.low)
    if (firstX === null || lastX === null || top === null || bottom === null) return null
    const half = timeScale.options().barSpacing / 2
    return { left: firstX - half, right: lastX + half, top, bottom }
  }

  /** The clickable box at a point of this pane; the narrowest, if several are there. */
  boxAt(x: number, y: number): string | null {
    let best: { id: string; width: number } | null = null
    for (const box of this.boxes) {
      const at = box.id === undefined ? null : this.place(box)
      if (!at || x < at.left || x > at.right || y < at.top || y > at.bottom) continue
      const width = at.right - at.left
      if (!best || width < best.width) best = { id: box.id!, width }
    }
    return best?.id ?? null
  }

  hitTest(x: number, y: number): PrimitiveHoveredItem | null {
    const id = this.boxAt(x, y)
    return id === null ? null : { externalId: id, cursorStyle: 'pointer', zOrder: 'normal' }
  }

  private draw(target: DrawTarget) {
    if (!this.params || this.boxes.length === 0) return
    target.useMediaCoordinateSpace(({ context: ctx }) => {
      for (const box of this.boxes) {
        const at = this.place(box)
        if (!at) continue
        const { left, right, top, bottom } = at
        ctx.globalAlpha = box.tone === 'dim' ? 0.35 : 1
        ctx.fillStyle = `${BOX_COLOR}${box.tone === 'selected' ? '38' : '1a'}`
        ctx.fillRect(left, top, right - left, bottom - top)
        ctx.strokeStyle = BOX_COLOR
        ctx.lineWidth = box.tone === 'selected' ? 3 : 2
        ctx.strokeRect(left, top, right - left, bottom - top)
        ctx.fillStyle = BOX_COLOR
        ctx.font = '12px sans-serif'
        ctx.textBaseline = 'bottom'
        // Near the top of the pane there is only room for the label inside the box.
        ctx.fillText(box.label, left + 4, top < 16 ? top + 16 : top - 3)
        ctx.globalAlpha = 1
      }
    })
  }
}
