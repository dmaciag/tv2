import type {
  IPrimitivePaneRenderer,
  IPrimitivePaneView,
  ISeriesPrimitive,
  ISeriesPrimitiveAxisView,
  Logical,
  SeriesAttachedParameter,
  Time,
} from 'lightweight-charts'

/** A line as drawn: a price for a horizontal one, a bar position for a vertical one. */
export type PlacedLine =
  | { kind: 'horizontal'; price: number; label: string; selected: boolean }
  | { kind: 'vertical'; index: number; label: string; selected: boolean }

const COLOR = '#2962ff'
const SELECTED = '#f5c518'

type DrawTarget = Parameters<IPrimitivePaneRenderer['draw']>[0]

/**
 * The user's lines on one pane. Horizontal lines belong to the main pane, which also labels both
 * axes; the other panes only carry the vertical lines through.
 */
export class LinesPrimitive implements ISeriesPrimitive<Time> {
  private readonly main: boolean
  private lines: PlacedLine[] = []
  private params: SeriesAttachedParameter<Time> | null = null

  constructor(main: boolean) {
    this.main = main
  }

  attached(params: SeriesAttachedParameter<Time>) {
    this.params = params
  }

  detached() {
    this.params = null
  }

  set(lines: PlacedLine[]) {
    this.lines = lines
    this.params?.requestUpdate()
  }

  paneViews(): IPrimitivePaneView[] {
    return [{ renderer: () => ({ draw: (target) => this.draw(target) }) }]
  }

  priceAxisViews() {
    return this.labels('horizontal')
  }

  timeAxisViews() {
    return this.labels('vertical')
  }

  /** Where a line is across its axis: y for a horizontal one, x for a vertical one. */
  position(line: PlacedLine): number | null {
    if (!this.params) return null
    const { chart, series } = this.params
    return line.kind === 'horizontal'
      ? series.priceToCoordinate(line.price)
      : chart.timeScale().logicalToCoordinate(line.index as Logical)
  }

  private labels(kind: PlacedLine['kind']): ISeriesPrimitiveAxisView[] {
    if (!this.main) return []
    return this.lines
      .filter((line) => line.kind === kind)
      .map((line) => ({
        coordinate: () => this.position(line) ?? -100,
        visible: () => this.position(line) !== null,
        text: () => line.label,
        textColor: () => (line.selected ? '#000000' : '#ffffff'),
        backColor: () => (line.selected ? SELECTED : COLOR),
      }))
  }

  private draw(target: DrawTarget) {
    target.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
      for (const line of this.lines) {
        if (line.kind === 'horizontal' && !this.main) continue
        const at = this.position(line)
        if (at === null) continue
        ctx.strokeStyle = line.selected ? SELECTED : COLOR
        ctx.lineWidth = line.selected ? 3 : 1.5
        ctx.beginPath()
        if (line.kind === 'horizontal') {
          ctx.moveTo(0, at)
          ctx.lineTo(mediaSize.width, at)
        } else {
          ctx.moveTo(at, 0)
          ctx.lineTo(at, mediaSize.height)
        }
        ctx.stroke()
      }
    })
  }
}
