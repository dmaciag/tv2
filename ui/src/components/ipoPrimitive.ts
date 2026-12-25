import type {
  IPrimitivePaneRenderer,
  IPrimitivePaneView,
  ISeriesPrimitive,
  Logical,
  SeriesAttachedParameter,
  Time,
} from 'lightweight-charts'

/** One company's icon and the bar it belongs to. */
export interface IpoMark {
  /** Position of the bar among the series' bars. */
  index: number
  price: number
  logo: HTMLImageElement
}

type DrawTarget = Parameters<IPrimitivePaneRenderer['draw']>[0]

interface Rect {
  left: number
  right: number
  top: number
  bottom: number
}

/** How far the line rises from the price before the icon starts. */
const STEM = 30
const HEIGHT = 24
const MAX_WIDTH = 46
const PAD = 2
const GAP = 3

/**
 * The brands drawn on a background of their own, by logo file; `white` repaints the mark in white.
 * Every other logo is transparent or brings its own background, so it gets nothing behind it.
 */
const TILES: Record<string, { color: string; white?: boolean }> = {
  'MCD.png': { color: '#da291c' },
  'KO.svg': { color: '#e61d2b', white: true },
  'WMT.png': { color: '#0053e2' },
  'INTC.png': { color: '#0068b5', white: true },
  'IBM.svg': { color: '#1f70c1', white: true },
  'NFLX.png': { color: '#000000' },
  'NVDA.png': { color: '#000000' },
  'MSFT.png': { color: '#000000' },
}

/**
 * Company icons above the price, each on a line rising from its bar. An icon clears every price
 * under its whole width, not only its own bar's, and icons that would collide are stacked.
 */
export class IpoPrimitive implements ISeriesPrimitive<Time> {
  private marks: IpoMark[] = []
  /** The highest value drawn at each bar, whichever series it belongs to. */
  private tops: number[] = []
  private stemColor = '#888888'
  private params: SeriesAttachedParameter<Time> | null = null

  attached(params: SeriesAttachedParameter<Time>) {
    this.params = params
  }

  detached() {
    this.params = null
  }

  set(marks: IpoMark[], tops: number[], stemColor: string) {
    this.marks = [...marks].sort((a, b) => a.index - b.index)
    this.tops = tops
    this.stemColor = stemColor
    this.params?.requestUpdate()
  }

  /** Redraws, once an icon has loaded. */
  refresh() {
    this.params?.requestUpdate()
  }

  paneViews(): IPrimitivePaneView[] {
    return [{ zOrder: () => 'top', renderer: () => ({ draw: (target) => this.draw(target) }) }]
  }

  /** The pixel height of the highest price between two x positions; Infinity where there is none. */
  private highestUnder(left: number, right: number) {
    const { chart, series } = this.params!
    const from = chart.timeScale().coordinateToLogical(left) ?? 0
    const to = chart.timeScale().coordinateToLogical(right) ?? this.tops.length - 1
    let price = -Infinity
    for (let i = Math.max(0, Math.floor(from)); i <= Math.min(this.tops.length - 1, Math.ceil(to)); i++) {
      price = Math.max(price, this.tops[i])
    }
    return price === -Infinity ? Infinity : (series.priceToCoordinate(price) ?? Infinity)
  }

  /** Where an icon goes: straight above its bar if it fits there, otherwise a little to one side. */
  private place(x: number, pointY: number, width: number, paneWidth: number, taken: Rect[]): Rect {
    let fallback: Rect | null = null
    for (const step of [0, -1, 1, -2, 2, -3, 3]) {
      const centre = Math.min(Math.max(x + step * (width + GAP) * 0.6, width / 2), paneWidth - width / 2)
      const left = centre - width / 2
      const right = centre + width / 2
      let bottom = Math.min(pointY, this.highestUnder(left, right)) - STEM
      for (;;) {
        const hit = taken.find(
          (t) => left < t.right + GAP && right > t.left - GAP && bottom > t.top - GAP && bottom - HEIGHT < t.bottom + GAP,
        )
        if (!hit) break
        bottom = hit.top - GAP
      }
      const rect = { left, right, top: bottom - HEIGHT, bottom }
      if (rect.top >= 0) return rect
      fallback ??= { left, right, top: 0, bottom: HEIGHT }
    }
    return fallback!
  }

  private draw(target: DrawTarget) {
    if (!this.params || this.marks.length === 0) return
    target.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
      const { chart, series } = this.params!
      const taken: Rect[] = []
      for (const { index, price, logo } of this.marks) {
        const x = chart.timeScale().logicalToCoordinate(index as Logical)
        const y = series.priceToCoordinate(price)
        if (x === null || y === null || x < 0 || x > mediaSize.width || !logo.naturalWidth) continue
        const tile = TILES[logo.src.slice(logo.src.lastIndexOf('/') + 1)]
        // Without a background the logo takes the whole height.
        const inner = HEIGHT - (tile ? 2 * PAD : 0)
        const shape = logo.naturalWidth / logo.naturalHeight
        const drawn = Math.min(inner * shape, MAX_WIDTH - 2 * PAD)
        const rect = this.place(x, y, drawn + 2 * PAD, mediaSize.width, taken)
        taken.push(rect)

        ctx.strokeStyle = ctx.fillStyle = this.stemColor
        ctx.lineWidth = 1
        ctx.beginPath()
        ctx.moveTo(x, y - 2)
        ctx.lineTo((rect.left + rect.right) / 2, rect.bottom)
        ctx.stroke()
        ctx.beginPath()
        ctx.arc(x, y - 2, 2.5, 0, 2 * Math.PI)
        ctx.fill()

        if (tile) {
          ctx.fillStyle = tile.color
          ctx.beginPath()
          ctx.roundRect(rect.left, rect.top, rect.right - rect.left, HEIGHT, 6)
          ctx.fill()
        }
        const tall = drawn / shape
        ctx.filter = tile?.white ? 'brightness(0) invert(1)' : 'none'
        ctx.drawImage(logo, rect.left + PAD, rect.top + (HEIGHT - tall) / 2, drawn, tall)
        ctx.filter = 'none'
      }
    })
  }
}
