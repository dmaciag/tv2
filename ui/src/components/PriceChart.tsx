import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import {
  CandlestickSeries,
  type AutoscaleInfo,
  ColorType,
  CrosshairMode,
  createChart,
  HistogramSeries,
  LineSeries,
  LineStyle,
  PriceScaleMode,
  type IChartApi,
  type ISeriesApi,
  type Logical,
  type MouseEventParams,
  type UTCTimestamp,
} from 'lightweight-charts'
import type { ChartRef, TimeRange } from '../api/chartStateApi'
import type { FibLevel } from '../api/fibApi'
import { INTRADAY_TIMEFRAMES, type Candle, type IndicatorResult } from '../types/candle'
import { futureTimes } from '../types/futureTimes'
import { indexAtTime, timeAtIndex } from '../types/viewport'
import { BoxesPrimitive, type PaneArrow, type PriceBox } from './boxesPrimitive'
import { attachFibEditing, FibPrimitive, type ChartPoint } from './fibPrimitive'
import { publishCrosshairTime, subscribeCrosshairTime } from './crosshairSync'

const UP = '#26a69a'
const DOWN = '#ef5350'

const LINE_COLORS: Record<string, string> = {
  'adx.plus_di': UP,
  'adx.minus_di': DOWN,
  'macd.macd': '#2962ff',
  'macd.signal': '#ff6d00',
}
const FALLBACK_COLOR = '#b2b5be'

const ADX_LINE = 'adx.adx'
const MACD_LINE = 'macd.macd'

const REFERENCE_LEVELS: Record<string, number[]> = {
  macd: [0],
}

const PRICE_PANE_STRETCH = 3

// Indicator panes from the top down; any not listed follow in the order they arrive.
const PANE_ORDER = ['macd', 'adx']
const paneRank = (id: string) => (PANE_ORDER.indexOf(id) + 1 || PANE_ORDER.length + 1)

const themes = {
  // The ADX line takes the text color: white on dark, and it would be invisible on light.
  dark: { background: '#131722', text: '#d1d4dc', grid: '#2a2e39', border: '#363a45', adx: '#ffffff' },
  light: { background: '#ffffff', text: '#191919', grid: '#f0f3fa', border: '#d6dcde', adx: '#191919' },
}

export type ChartTheme = keyof typeof themes

const PRICE_PANE_ID = 'price'

const AUTO_BY_DEFAULT: ReadonlySet<string> = new Set()

const VERTICAL_DRAG_THRESHOLD_PX = 6
const CLICK_SLOP_PX = 5

function manuallyScaledPanes(
  chart: IChartApi,
  paneIds: string[],
  autoPanes: Record<string, boolean>,
) {
  return paneIds.filter(
    (id, i) => autoPanes[id] && paneExists(chart, i) && !chart.priceScale('right', i).options().autoScale,
  )
}

function paneExists(chart: IChartApi, index: number) {
  return index < chart.panes().length
}

interface HoveredBar {
  time: string
  open: number
  high: number
  low: number
  close: number
  right: number
}

function formatBarTime(time: number, withClock: boolean) {
  return new Date(time * 1000).toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    ...(withClock && { hour: '2-digit', minute: '2-digit' }),
    timeZone: 'UTC',
  })
}

function hoveredBar(
  chart: IChartApi,
  bar: Omit<HoveredBar, 'time' | 'right'> & { time: number },
  interval: ChartRef['interval'] | undefined,
): HoveredBar {
  return {
    time: formatBarTime(bar.time, !!interval && INTRADAY_TIMEFRAMES.has(interval)),
    open: bar.open,
    high: bar.high,
    low: bar.low,
    close: bar.close,
    right: chart.priceScale('right').width() + 8,
  }
}

export interface ChangeBand {
  from: number
  to: number | null
}

function positionBand(chart: IChartApi, el: HTMLDivElement | null, band: ChangeBand | null) {
  if (!el) return
  const timeScale = chart.timeScale()
  const first = band && timeScale.timeToIndex(band.from as UTCTimestamp, true)
  const last = band?.to != null ? timeScale.timeToIndex(band.to as UTCTimestamp, true) : first
  if (first == null || last == null) {
    el.style.display = 'none'
    return
  }
  const width = timeScale.width()
  const clamp = (x: number | null) => Math.min(Math.max(x ?? 0, 0), width)
  const left = clamp(timeScale.logicalToCoordinate((first - 0.5) as Logical))
  const right = clamp(timeScale.logicalToCoordinate((last + 0.5) as Logical))
  el.style.display = 'block'
  el.style.left = `${left}px`
  el.style.width = `${Math.max(right - left, 2)}px`
}

function barAt(candles: Candle[], time: number): Candle | undefined {
  let lo = 0
  let hi = candles.length
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (candles[mid].time <= time) lo = mid + 1
    else hi = mid
  }
  return candles[lo - 1]
}

/** Dual chart: a dashed line at the join, and the time axis tinted differently on each side of it. */
function positionJoin(
  chart: IChartApi,
  container: HTMLDivElement | null,
  parts: (HTMLDivElement | null)[],
  joinTime: number | null,
) {
  const [line, before, after] = parts
  if (!container || !line || !before || !after) return
  const timeScale = chart.timeScale()
  const index = joinTime === null ? null : timeScale.timeToIndex(joinTime as UTCTimestamp, true)
  const x = index === null ? null : timeScale.logicalToCoordinate(index as unknown as Logical)
  if (x === null) {
    for (const el of parts) el!.style.display = 'none'
    return
  }
  const width = timeScale.width()
  const axisHeight = timeScale.height()
  const split = Math.min(Math.max(x, 0), width)
  line.style.display = x >= 0 && x <= width ? 'block' : 'none'
  line.style.left = `${x}px`
  line.style.height = `${container.clientHeight - axisHeight}px`
  for (const [el, left, size] of [
    [before, 0, split],
    [after, split, width - split],
  ] as const) {
    el.style.display = 'block'
    el.style.left = `${left}px`
    el.style.width = `${size}px`
    el.style.height = `${axisHeight}px`
  }
}

export interface ChartView {
  chart: ChartRef
  range: TimeRange | null
  /** Same chart on another timeframe: stay on the dates and prices now on screen instead of using `range`. */
  keep?: boolean
}

/** The window on screen, in dates and prices rather than bar positions. */
interface KeptWindow {
  from: number
  to: number
  /** Real (unscaled) prices at the pane's margins; `manual` if the user had positioned the axis. */
  price: { min: number; max: number; manual: boolean } | null
}

/**
 * The prices at the top and bottom of the price pane's plotted area. Read from coordinates because
 * priceScale().getVisibleRange() rounds to 2 decimals on a log axis, which ruins small prices.
 */
function shownPrices(chart: IChartApi, series: ISeriesApi<'Candlestick'>) {
  const scale = chart.priceScale('right', 0)
  const { scaleMargins, autoScale } = scale.options()
  const height = chart.panes()[0].getHeight()
  const max = series.coordinateToPrice(height * (scaleMargins?.top ?? 0))
  const min = series.coordinateToPrice(height * (1 - (scaleMargins?.bottom ?? 0)))
  return min === null || max === null || !(max > min) ? null : { min, max, manual: !autoScale }
}

interface Props {
  candles: Candle[]
  indicators: IndicatorResult[]
  view: ChartView | null
  onVisibleRangeChange: (chart: ChartRef, range: TimeRange) => void
  theme: ChartTheme
  logScale: boolean
  resetKey: number
  /** Goes up to centre the first bar in the price pane. */
  originKey?: number
  intraday?: boolean
  changeBand?: ChangeBand | null
  onPickTime?: (time: number) => void
  onDragPrice?: (ratio: number, done: boolean) => void
  crosshairSyncId?: string
  boxes?: PriceBox[]
  /** Boxes over the ADX pane. A click on one gives its id, and a click elsewhere on that pane null. */
  adxBoxes?: PriceBox[]
  onSelectAdxBox?: (id: string | null) => void
  /** Boxes and arrows over the MACD pane. */
  macdBoxes?: PriceBox[]
  macdArrows?: PaneArrow[]
  /** Height of each indicator pane relative to the price pane's 3. */
  indicatorStretch?: number
  /** What the prices have been multiplied by; the price axis refits when it changes. */
  priceFactor?: number
  /** Dual chart: the bar where the two series meet. */
  joinTime?: number | null
  /** Fib retracement: the top and then the bottom, and the ratios to draw between and beyond them. */
  fibPoints?: ChartPoint[]
  fibLevels?: FibLevel[]
  onPickPoint?: (point: ChartPoint) => void
  onHoverPoint?: (point: ChartPoint | null) => void
  /** Which price a picked point takes: the top of the bars there, or the bottom. */
  pickSnap?: 'high' | 'low'
  /** A drawn Fib was dragged. Leave out while it must not be edited. */
  onChangeFib?: (points: ChartPoint[]) => void
  onRemoveFib?: () => void
  /** A drawn Fib level was right-clicked. */
  onConfigureFib?: () => void
  /** Laid over the chart. */
  children?: ReactNode
}

const NO_BOXES: PriceBox[] = []
const NO_ARROWS: PaneArrow[] = []
const NO_POINTS: ChartPoint[] = []
const NO_LEVELS: FibLevel[] = []

const MAGNET_PX = 6

/** Empty time slots kept after the last bar, so there are dates to scroll and point into. */
const FUTURE_BARS = 500
/** Empty bars left to the right when fitting; the same as the time scale's rightOffset. */
const RIGHT_OFFSET = 5

/** Fit all the bars. Not fitContent(), which would fit the empty future slots too. */
function fitBars(chart: IChartApi, count: number) {
  if (count) chart.timeScale().setVisibleLogicalRange({ from: 0, to: count - 1 + RIGHT_OFFSET })
}

/** Bars shown each side of the first one by Origination: about three months of trading days. */
const ORIGIN_BARS = 63
/** How far from the middle of the price pane those bars may reach, as a share of its height. */
const ORIGIN_REACH = 0.4

/**
 * The bar under the crosshair (found by time, as the crosshair finds it), snapped to the highest high or
 * lowest low of it and the bars within a few pixels, so a click a bar off a peak still takes the peak.
 */
function snappedPoint(chart: IChartApi, candles: Candle[], time: number, snap: 'high' | 'low'): ChartPoint | null {
  const bar = barAt(candles, time)
  if (!bar) return null
  const index = candles.indexOf(bar)
  const reach = Math.round(MAGNET_PX / Math.max(chart.timeScale().options().barSpacing, 0.01))
  let best = bar
  for (let i = Math.max(0, index - reach); i <= Math.min(candles.length - 1, index + reach); i++) {
    const c = candles[i]
    if (snap === 'high' ? c.high > best.high : c.low < best.low) best = c
  }
  return { time: best.time, price: snap === 'high' ? best.high : best.low }
}

export function PriceChart({
  crosshairSyncId,
  boxes = NO_BOXES,
  adxBoxes = NO_BOXES,
  onSelectAdxBox,
  macdBoxes = NO_BOXES,
  macdArrows = NO_ARROWS,
  indicatorStretch = 1,
  priceFactor = 1,
  joinTime = null,
  fibPoints = NO_POINTS,
  fibLevels = NO_LEVELS,
  onPickPoint,
  onHoverPoint,
  pickSnap = 'high',
  onConfigureFib,
  onChangeFib,
  onRemoveFib,
  candles,
  indicators: unorderedIndicators,
  view,
  onVisibleRangeChange,
  theme,
  logScale,
  resetKey,
  originKey = 0,
  intraday = false,
  changeBand = null,
  onPickTime,
  onDragPrice,
  children,
}: Props) {
  const containerRef = useRef<HTMLDivElement>(null)
  const chartRef = useRef<IChartApi | null>(null)
  const candleSeriesRef = useRef<ISeriesApi<'Candlestick'> | null>(null)
  const volumeSeriesRef = useRef<ISeriesApi<'Histogram'> | null>(null)
  const lineSeriesRef = useRef(new Map<string, ISeriesApi<'Line'>>())
  const futureSeriesRef = useRef<ISeriesApi<'Line'> | null>(null)
  const shownChartRef = useRef<ChartRef | null>(null)
  const onRangeChangeRef = useRef(onVisibleRangeChange)

  const onPickTimeRef = useRef(onPickTime)
  const onDragPriceRef = useRef(onDragPrice)
  const bandRef = useRef<HTMLDivElement>(null)
  const changeBandRef = useRef(changeBand)
  const joinTimeRef = useRef(joinTime)
  const fibPrimitiveRef = useRef<FibPrimitive | null>(null)
  const onPickPointRef = useRef(onPickPoint)
  const onHoverPointRef = useRef(onHoverPoint)
  const pickSnapRef = useRef(pickSnap)
  pickSnapRef.current = pickSnap
  const onConfigureFibRef = useRef(onConfigureFib)
  const removeFibRef = useRef<HTMLButtonElement>(null)
  // Clicks and drags belong to Change while it is picking or dragging bars.
  const fibEditor = onPickTime || onDragPrice ? undefined : onChangeFib
  const onChangeFibRef = useRef(fibEditor)
  useEffect(() => {
    onChangeFibRef.current = fibEditor
    if (!fibEditor) fibPrimitiveRef.current?.setSelected(false)
  }, [fibEditor])
  useEffect(() => {
    onPickPointRef.current = onPickPoint
    onHoverPointRef.current = onHoverPoint
    onConfigureFibRef.current = onConfigureFib
  }, [onPickPoint, onHoverPoint, onConfigureFib])
  const joinLineRef = useRef<HTMLDivElement>(null)
  const beforeJoinRef = useRef<HTMLDivElement>(null)
  const afterJoinRef = useRef<HTMLDivElement>(null)
  const candlesRef = useRef(candles)
  const previousViewRef = useRef<ChartView | null>(null)
  const keptRef = useRef<KeptWindow | null>(null)
  const priceFactorRef = useRef(priceFactor)
  const priceHeldRef = useRef<{ manual: boolean } | null>(null)
  const boxesPrimitiveRef = useRef<BoxesPrimitive | null>(null)
  const adxBoxesRef = useRef<BoxesPrimitive | null>(null)
  const macdBoxesRef = useRef<BoxesPrimitive | null>(null)
  const onSelectAdxBoxRef = useRef(onSelectAdxBox)

  useEffect(() => {
    onRangeChangeRef.current = onVisibleRangeChange
    onPickTimeRef.current = onPickTime
    onDragPriceRef.current = onDragPrice
    onSelectAdxBoxRef.current = onSelectAdxBox
  }, [onVisibleRangeChange, onPickTime, onDragPrice, onSelectAdxBox])

  const indicators = useMemo(
    () => [...unorderedIndicators].sort((a, b) => paneRank(a.id) - paneRank(b.id)),
    [unorderedIndicators],
  )

  const panes = useMemo(
    () => [
      { id: PRICE_PANE_ID, label: 'Price' },
      ...indicators.map((ind) => ({ id: ind.id, label: ind.name })),
    ],
    [indicators],
  )
  const [autoPanes, setAutoPanes] = useState<Record<string, boolean>>({})
  const isAuto = (id: string) => autoPanes[id] ?? AUTO_BY_DEFAULT.has(id)
  const [paneBottoms, setPaneBottoms] = useState<number[]>([])
  const autoStateRef = useRef({ paneIds: [] as string[], autoPanes })
  const prevAutoPanesRef = useRef<Record<string, boolean>>({})
  const [hovered, setHovered] = useState<HoveredBar | null>(null)

  /**
   * Stop holding the prices carried over from another timeframe. With `freeze`, an axis the user had
   * positioned by hand stays where it is; otherwise it goes back to fitting the bars.
   */
  const releasePrices = useCallback((freeze: boolean) => {
    const held = priceHeldRef.current
    if (!held) return
    priceHeldRef.current = null
    if (freeze && held.manual) chartRef.current?.priceScale('right', 0).setAutoScale(false)
    candleSeriesRef.current?.applyOptions({ autoscaleInfoProvider: (original: () => AutoscaleInfo | null) => original() })
  }, [])

  useEffect(() => {
    const chart = createChart(containerRef.current!, {
      autoSize: true,
      crosshair: { mode: CrosshairMode.Normal, vertLine: { style: LineStyle.Dotted } },
      handleScale: { axisPressedMouseMove: { time: true, price: true }, axisDoubleClickReset: true },
      timeScale: {
        rightOffset: RIGHT_OFFSET,
        rightBarStaysOnScroll: true,
        timeVisible: false,
        lockVisibleTimeRangeOnResize: true,
        minBarSpacing: 0.01,
      },
    })
    candleSeriesRef.current = chart.addSeries(CandlestickSeries, {
      upColor: UP,
      downColor: DOWN,
      wickUpColor: UP,
      wickDownColor: DOWN,
      borderVisible: false,
    })
    boxesPrimitiveRef.current = new BoxesPrimitive()
    candleSeriesRef.current.attachPrimitive(boxesPrimitiveRef.current)
    adxBoxesRef.current = new BoxesPrimitive()
    macdBoxesRef.current = new BoxesPrimitive()
    fibPrimitiveRef.current = new FibPrimitive()
    candleSeriesRef.current.attachPrimitive(fibPrimitiveRef.current)
    volumeSeriesRef.current = chart.addSeries(HistogramSeries, {
      priceScaleId: '',
      priceFormat: { type: 'volume' },
      lastValueVisible: false,
      priceLineVisible: false,
    })
    chart.priceScale('').applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } })
    chart.priceScale('right').applyOptions({ scaleMargins: { top: 0.1, bottom: 0.25 } })
    // Holds only times, no values, so it draws nothing.
    futureSeriesRef.current = chart.addSeries(LineSeries, {
      priceScaleId: '',
      lastValueVisible: false,
      priceLineVisible: false,
      crosshairMarkerVisible: false,
    })
    chartRef.current = chart

    const releaseManuallyScaled = () => {
      const { paneIds, autoPanes } = autoStateRef.current
      const released = manuallyScaledPanes(chart, paneIds, autoPanes)
      if (released.length > 0) {
        setAutoPanes((prev) => ({ ...prev, ...Object.fromEntries(released.map((id) => [id, false])) }))
      }
    }
    window.addEventListener('pointerup', releaseManuallyScaled)

    const container = containerRef.current!
    fibPrimitiveRef.current.onRemoveButton = (at) => {
      const button = removeFibRef.current
      if (!button) return
      button.style.display = at ? 'block' : 'none'
      if (at) button.style.transform = `translate(${at.x}px, ${at.y}px)`
    }
    // First, so a press on a Fib drawing does not also drag the chart.
    const detachFibEditing = attachFibEditing(
      container,
      chart,
      fibPrimitiveRef.current,
      () => onChangeFibRef.current ?? null,
      () => removeFibRef.current?.click(),
    )

    let verticalDrag: {
      pointerId: number
      pane: number
      x: number
      y: number
      height: number
      range: { from: number; to: number } | null
    } | null = null
    const paneAt = (clientX: number, clientY: number) => {
      const rect = container.getBoundingClientRect()
      if (clientX - rect.left > chart.timeScale().width()) return -1
      return chart.panes().findIndex((pane) => {
        const r = pane.getHTMLElement()?.getBoundingClientRect()
        return !!r && clientY >= r.top && clientY < r.bottom
      })
    }
    const startVerticalDrag = (e: PointerEvent) => {
      verticalDrag = null
      if (e.button !== 0 || onDragPriceRef.current) return
      const pane = paneAt(e.clientX, e.clientY)
      if (pane < 0 || !chart.priceScale('right', pane).options().autoScale) return
      const height = chart.panes()[pane].getHeight()
      verticalDrag = { pointerId: e.pointerId, pane, x: e.clientX, y: e.clientY, height, range: null }
    }
    const moveVerticalDrag = (e: PointerEvent) => {
      if (!verticalDrag || verticalDrag.pointerId !== e.pointerId) return
      const scale = chart.priceScale('right', verticalDrag.pane)
      const series = verticalDrag.pane === 0 ? candleSeriesRef.current : null
      const dy = e.clientY - verticalDrag.y
      if (!verticalDrag.range) {
        const dx = e.clientX - verticalDrag.x
        if (Math.abs(dy) < VERTICAL_DRAG_THRESHOLD_PX || Math.abs(dy) < Math.abs(dx)) return
        // setVisibleRange() breaks a log axis of small prices, so the price pane is moved through
        // the candle series' autoscale range instead (see end of drag). Indicator panes are linear.
        const prices = series && shownPrices(chart, series)
        const range = series ? prices && { from: prices.min, to: prices.max } : scale.getVisibleRange()
        if (!range) return
        if (!series) scale.setAutoScale(false)
        verticalDrag.range = range
      }
      const { from, to } = verticalDrag.range
      const share = dy / verticalDrag.height
      let moved: { from: number; to: number }
      if (scale.options().mode === PriceScaleMode.Logarithmic && from > 0 && to > 0) {
        const factor = (to / from) ** share
        moved = { from: from * factor, to: to * factor }
      } else {
        const shift = (to - from) * share
        moved = { from: from + shift, to: to + shift }
      }
      if (!series) {
        scale.setVisibleRange(moved)
        return
      }
      const priceRange = { minValue: moved.from, maxValue: moved.to }
      series.applyOptions({ autoscaleInfoProvider: () => ({ priceRange }) })
      scale.setAutoScale(true)
      priceHeldRef.current = { manual: true }
    }
    const endVerticalDrag = () => {
      // Leave a dragged price axis where it was put, as a hand-positioned one.
      if (verticalDrag?.pane === 0 && verticalDrag.range) releasePrices(true)
      verticalDrag = null
    }
    container.addEventListener('pointerdown', startVerticalDrag, true)
    window.addEventListener('pointermove', moveVerticalDrag)
    window.addEventListener('pointerup', endVerticalDrag)
    window.addEventListener('pointercancel', endVerticalDrag)

    const placeBand = () => {
      positionBand(chart, bandRef.current, changeBandRef.current)
      positionJoin(
        chart,
        containerRef.current,
        [joinLineRef.current, beforeJoinRef.current, afterJoinRef.current],
        joinTimeRef.current,
      )
    }
    chart.timeScale().subscribeVisibleLogicalRangeChange(placeBand)
    chart.timeScale().subscribeSizeChange(placeBand)

    const configureFib = (e: MouseEvent) => {
      const rect = container.getBoundingClientRect()
      if (!fibPrimitiveRef.current?.isOnLevel(e.clientX - rect.left, e.clientY - rect.top)) return
      e.preventDefault()
      onConfigureFibRef.current?.()
    }
    container.addEventListener('contextmenu', configureFib)

    // Clicks that pick a bar, read from the pointer: the chart's own click event is not sent for a
    // second click that follows quickly, which is normal when picking a top and then a bottom.
    // Where the crosshair is: the bar a click picks is the one it shows.
    let crosshairTime: number | null = null
    let pressed: { x: number; y: number } | null = null
    const press = (e: PointerEvent) => {
      pressed = e.button === 0 ? { x: e.clientX, y: e.clientY } : null
    }
    const pickClick = (e: PointerEvent) => {
      const from = pressed
      pressed = null
      const series = candleSeriesRef.current
      // A drag pans the chart; only a press and release in one spot is a pick.
      if (!from || !series || Math.hypot(e.clientX - from.x, e.clientY - from.y) > CLICK_SLOP_PX) return
      const rect = container.getBoundingClientRect()
      const x = e.clientX - rect.left
      const y = e.clientY - rect.top
      if (x > chart.timeScale().width() || y > chart.panes()[0].getHeight() || crosshairTime === null) return
      const bar = barAt(candlesRef.current, crosshairTime)
      if (!bar) return
      onPickTimeRef.current?.(bar.time)
      const pick = onPickPointRef.current
      const point = pick && snappedPoint(chart, candlesRef.current, bar.time, pickSnapRef.current)
      if (point) pick(point)
    }
    container.addEventListener('pointerdown', press)
    container.addEventListener('pointerup', pickClick)

    chart.timeScale().subscribeVisibleTimeRangeChange((range) => {
      // What is saved and passed on ends at the last bar, not out in the empty slots.
      const last = candlesRef.current.at(-1)
      if (range && shownChartRef.current && last && (range.from as number) < last.time) {
        onRangeChangeRef.current(shownChartRef.current, {
          from: range.from as number,
          to: Math.min(range.to as number, last.time),
        })
      }
    })

    chart.subscribeClick((param) => {
      const adxPane = lineSeriesRef.current.get(ADX_LINE)?.getPane().paneIndex()
      if (!param.point || adxPane === undefined || param.paneIndex !== adxPane) return
      onSelectAdxBoxRef.current?.(adxBoxesRef.current?.boxAt(param.point.x, param.point.y) ?? null)
    })

    chart.subscribeCrosshairMove((param) => {
      // Past the last bar there is a date on the axis but no bar to hover or pick.
      const last = candlesRef.current.at(-1)
      crosshairTime = param.time === undefined || !last || (param.time as number) > last.time ? null : (param.time as number)
      const hoverPoint = onHoverPointRef.current
      if (hoverPoint) {
        hoverPoint(
          crosshairTime === null
            ? null
            : snappedPoint(chart, candlesRef.current, crosshairTime, pickSnapRef.current),
        )
      }

      const bar = candleSeriesRef.current && param.seriesData.get(candleSeriesRef.current)
      if (!bar || !('open' in bar)) {
        setHovered(null)
        return
      }
      setHovered(hoveredBar(chart, { ...bar, time: bar.time as number }, shownChartRef.current?.interval))
    })

    const lineSeries = lineSeriesRef.current
    return () => {
      window.removeEventListener('pointerup', releaseManuallyScaled)
      detachFibEditing()
      container.removeEventListener('pointerdown', startVerticalDrag, true)
      window.removeEventListener('pointermove', moveVerticalDrag)
      window.removeEventListener('pointerup', endVerticalDrag)
      window.removeEventListener('pointercancel', endVerticalDrag)
      container.removeEventListener('contextmenu', configureFib)
      container.removeEventListener('pointerdown', press)
      container.removeEventListener('pointerup', pickClick)
      chart.remove()
      chartRef.current = null
      lineSeries.clear()
    }
  }, [releasePrices])

  useEffect(() => {
    const t = themes[theme]
    chartRef.current?.applyOptions({
      layout: {
        background: { type: ColorType.Solid, color: t.background },
        textColor: t.text,
        panes: { separatorColor: t.border },
      },
      grid: { vertLines: { color: t.grid }, horzLines: { color: t.grid } },
      rightPriceScale: { borderColor: t.border },
      timeScale: { borderColor: t.border },
    })
  }, [theme])

  useEffect(() => {
    chartRef.current?.applyOptions({ timeScale: { timeVisible: intraday } })
  }, [intraday])

  useEffect(() => {
    chartRef.current?.priceScale('right', 0).applyOptions({
      mode: logScale ? PriceScaleMode.Logarithmic : PriceScaleMode.Normal,
    })
  }, [logScale])

  useEffect(() => {
    // Note where the chart is before the new bars replace the old ones.
    if (view !== previousViewRef.current) {
      const chart = chartRef.current
      const old = candlesRef.current
      const shown = chart?.timeScale().getVisibleLogicalRange()
      const sameChart = view?.keep && shownChartRef.current?.ticker === view.chart.ticker
      keptRef.current = null
      if (chart && shown && sameChart && old.length && candles.length) {
        // A price pane left on Auto goes on fitting itself; otherwise its prices are held too.
        const series = candleSeriesRef.current
        const prices =
          autoStateRef.current.autoPanes[PRICE_PANE_ID] || !series ? null : shownPrices(chart, series)
        const factor = priceFactorRef.current
        keptRef.current = {
          from: timeAtIndex(old, shown.from),
          to: timeAtIndex(old, shown.to),
          price: prices && { ...prices, min: prices.min / factor, max: prices.max / factor },
        }
      }
      previousViewRef.current = view
    }
    shownChartRef.current = view?.chart ?? null
    candlesRef.current = candles
    candleSeriesRef.current?.setData(
      candles.map((c) => ({
        time: c.time as UTCTimestamp,
        open: c.open,
        high: c.high,
        low: c.low,
        close: c.close,
      })),
    )
    futureSeriesRef.current?.setData(
      futureTimes(candles, FUTURE_BARS).map((time) => ({ time: time as UTCTimestamp })),
    )
    volumeSeriesRef.current?.setData(
      candles.map((c) => ({
        time: c.time as UTCTimestamp,
        value: c.volume,
        color: c.close >= c.open ? `${UP}66` : `${DOWN}66`,
      })),
    )
  }, [candles, view])

  // A manually positioned price axis would leave rescaled bars off screen.
  // The hold ends as soon as the user touches the chart.
  useEffect(() => {
    const container = containerRef.current
    if (!container) return
    const release = () => releasePrices(true)
    container.addEventListener('pointerdown', release, true)
    container.addEventListener('wheel', release, { capture: true, passive: true })
    return () => {
      container.removeEventListener('pointerdown', release, true)
      container.removeEventListener('wheel', release, true)
    }
  }, [releasePrices])

  useEffect(() => {
    priceFactorRef.current = priceFactor
    releasePrices(false)
    chartRef.current?.priceScale('right', 0).applyOptions({ autoScale: true })
  }, [priceFactor, releasePrices])

  useEffect(() => {
    boxesPrimitiveRef.current?.setBoxes(boxes)
  }, [boxes])

  useEffect(() => {
    adxBoxesRef.current?.setBoxes(adxBoxes)
  }, [adxBoxes])

  useEffect(() => {
    macdBoxesRef.current?.setBoxes(macdBoxes)
    macdBoxesRef.current?.setArrows(macdArrows)
  }, [macdBoxes, macdArrows])

  useEffect(() => {
    changeBandRef.current = changeBand
    if (chartRef.current) positionBand(chartRef.current, bandRef.current, changeBand)
  }, [changeBand, candles])

  useEffect(() => {
    joinTimeRef.current = joinTime
    const chart = chartRef.current
    if (!chart) return
    const place = () =>
      positionJoin(
        chart,
        containerRef.current,
        [joinLineRef.current, beforeJoinRef.current, afterJoinRef.current],
        joinTime,
      )
    place()
    // Again once the chart has applied its new window.
    const frame = requestAnimationFrame(() => requestAnimationFrame(place))
    return () => cancelAnimationFrame(frame)
  }, [joinTime, candles, view])

  useEffect(() => {
    fibPrimitiveRef.current?.set(fibPoints, fibLevels, candles)
  }, [fibPoints, fibLevels, candles])

  const dragEnabled = !!onDragPrice
  useEffect(() => {
    const chart = chartRef.current
    const container = containerRef.current
    if (!chart || !container || !dragEnabled) return
    const panning = (on: boolean) =>
      chart.applyOptions({
        handleScroll: { pressedMouseMove: on, horzTouchDrag: on, vertTouchDrag: on },
      })
    panning(false)

    let drag: { pointerId: number; startPrice: number; ratio: number } | null = null
    const priceAt = (e: PointerEvent) => {
      const rect = container.getBoundingClientRect()
      const x = e.clientX - rect.left
      const y = e.clientY - rect.top
      const inPricePane = x <= chart.timeScale().width() && y <= chart.panes()[0].getHeight()
      const price = candleSeriesRef.current?.coordinateToPrice(y)
      return { inPricePane, price: price != null && price > 0 ? price : null }
    }
    const down = (e: PointerEvent) => {
      const { inPricePane, price } = priceAt(e)
      if (e.button !== 0 || !inPricePane || price === null) return
      chart.priceScale('right', 0).applyOptions({ autoScale: false })
      container.setPointerCapture(e.pointerId)
      drag = { pointerId: e.pointerId, startPrice: price, ratio: 1 }
      onDragPriceRef.current?.(1, false)
    }
    const move = (e: PointerEvent) => {
      if (drag?.pointerId !== e.pointerId) return
      const { price } = priceAt(e)
      if (price === null) return
      drag.ratio = price / drag.startPrice
      onDragPriceRef.current?.(drag.ratio, false)
    }
    const up = (e: PointerEvent) => {
      if (drag?.pointerId !== e.pointerId) return
      onDragPriceRef.current?.(drag.ratio, true)
      drag = null
    }
    container.addEventListener('pointerdown', down)
    container.addEventListener('pointermove', move)
    container.addEventListener('pointerup', up)
    container.addEventListener('pointercancel', up)
    return () => {
      container.removeEventListener('pointerdown', down)
      container.removeEventListener('pointermove', move)
      container.removeEventListener('pointerup', up)
      container.removeEventListener('pointercancel', up)
      panning(true)
    }
  }, [dragEnabled])

  useEffect(() => {
    const chart = chartRef.current
    const container = containerRef.current
    if (!chart || !container || !crosshairSyncId) return
    let showingSynced = false
    const showHorzLine = (visible: boolean) =>
      chart.applyOptions({ crosshair: { horzLine: { visible, labelVisible: visible } } })
    const hideSynced = () => {
      if (!showingSynced) return
      showingSynced = false
      chart.clearCrosshairPosition()
      showHorzLine(true)
      setHovered(null)
    }

    const onMove = (param: MouseEventParams) => {
      if (!param.sourceEvent) return
      if (showingSynced) {
        showingSynced = false
        showHorzLine(true)
      }
      const last = candlesRef.current.at(-1)
      const time = param.time as number | undefined
      publishCrosshairTime(crosshairSyncId, time === undefined || !last || time > last.time ? null : time)
    }
    const onLeave = () => publishCrosshairTime(crosshairSyncId, null)

    const unsubscribe = subscribeCrosshairTime((sourceId, time) => {
      if (sourceId === crosshairSyncId) return
      const series = candleSeriesRef.current
      const bar = time === null ? undefined : barAt(candlesRef.current, time)
      const index = bar && chart.timeScale().timeToIndex(bar.time as UTCTimestamp)
      const range = chart.timeScale().getVisibleLogicalRange()
      if (!series || !bar || index == null || !range || index < range.from || index > range.to) {
        hideSynced()
        return
      }
      if (!showingSynced) {
        showingSynced = true
        showHorzLine(false)
      }
      chart.setCrosshairPosition(bar.close, bar.time as UTCTimestamp, series)
      setHovered(hoveredBar(chart, bar, shownChartRef.current?.interval))
    })

    chart.subscribeCrosshairMove(onMove)
    container.addEventListener('mouseleave', onLeave)
    return () => {
      unsubscribe()
      chart.unsubscribeCrosshairMove(onMove)
      container.removeEventListener('mouseleave', onLeave)
      hideSynced()
    }
  }, [crosshairSyncId])

  useEffect(() => {
    const chart = chartRef.current
    if (!chart) return
    const lineSeries = lineSeriesRef.current
    const current = new Set<string>()

    indicators.forEach((indicator, i) => {
      indicator.lines.forEach((line) => {
        const key = `${indicator.id}.${line.key}`
        current.add(key)
        let series = lineSeries.get(key)
        if (!series) {
          series = chart.addSeries(
            LineSeries,
            {
              color: LINE_COLORS[key] ?? FALLBACK_COLOR,
              lineWidth: 1,
              title: line.label,
              priceLineVisible: false,
            },
            i + 1,
          )
          for (const level of REFERENCE_LEVELS[indicator.id] ?? []) {
            if (line === indicator.lines[0]) {
              series.createPriceLine({
                price: level,
                color: FALLBACK_COLOR,
                lineStyle: LineStyle.Dashed,
                lineWidth: 1,
                axisLabelVisible: false,
              })
            }
          }
          if (key === ADX_LINE && adxBoxesRef.current) series.attachPrimitive(adxBoxesRef.current)
          if (key === MACD_LINE && macdBoxesRef.current) series.attachPrimitive(macdBoxesRef.current)
          lineSeries.set(key, series)
        }
        series.setData(line.values.map((p) => ({ time: p.time as UTCTimestamp, value: p.value })))
      })
    })

    for (const [key, series] of lineSeries) {
      if (!current.has(key)) {
        chart.removeSeries(series)
        lineSeries.delete(key)
      }
    }
    chart.panes().forEach((pane, i) => {
      pane.setStretchFactor(i === 0 ? PRICE_PANE_STRETCH : indicatorStretch)
      if (i > 0) pane.priceScale('right').applyOptions({ mode: PriceScaleMode.Normal })
    })
  }, [indicators, indicatorStretch])

  useEffect(() => {
    lineSeriesRef.current.get(ADX_LINE)?.applyOptions({ color: themes[theme].adx })
  }, [indicators, theme])

  useEffect(() => {
    const timeScale = chartRef.current?.timeScale()
    timeScale?.applyOptions({
      timeVisible: !!view && INTRADAY_TIMEFRAMES.has(view.chart.interval),
    })
    const showView = () => {
      const chart = chartRef.current
      const kept = keptRef.current
      const bars = candlesRef.current
      // Prices held for the previous bars mean nothing for these.
      if (priceHeldRef.current) {
        releasePrices(false)
        chart?.priceScale('right', 0).setAutoScale(true)
      }
      if (kept && chart && bars.length) {
        timeScale?.setVisibleLogicalRange({
          from: indexAtTime(bars, kept.from),
          to: indexAtTime(bars, kept.to),
        })
        if (kept.price) {
          const factor = priceFactorRef.current
          const priceRange = { minValue: kept.price.min * factor, maxValue: kept.price.max * factor }
          candleSeriesRef.current?.applyOptions({ autoscaleInfoProvider: () => ({ priceRange }) })
          chart.priceScale('right', 0).setAutoScale(true)
          priceHeldRef.current = { manual: kept.price.manual }
        }
      } else if (view?.range) {
        timeScale?.setVisibleRange({
          from: view.range.from as UTCTimestamp,
          to: view.range.to as UTCTimestamp,
        })
      } else {
        if (chart) fitBars(chart, bars.length)
      }
    }
    if (!timeScale || timeScale.width() > 0) {
      showView()
      return
    }
    let frame = requestAnimationFrame(function waitForWidth() {
      if (timeScale.width() > 0) showView()
      else frame = requestAnimationFrame(waitForWidth)
    })
    return () => cancelAnimationFrame(frame)
  }, [view])

  useEffect(() => {
    const resolved = Object.fromEntries(
      panes.map((p) => [p.id, autoPanes[p.id] ?? AUTO_BY_DEFAULT.has(p.id)]),
    )
    autoStateRef.current = { paneIds: panes.map((p) => p.id), autoPanes: resolved }
    if (resolved[PRICE_PANE_ID]) releasePrices(false)
    const chart = chartRef.current
    if (!chart) return
    panes.forEach((pane, i) => {
      const on = resolved[pane.id]
      if (on !== !!prevAutoPanesRef.current[pane.id] && paneExists(chart, i)) {
        chart.priceScale('right', i).applyOptions({ autoScale: on })
      }
    })
    prevAutoPanesRef.current = resolved
  }, [panes, autoPanes, releasePrices])

  useEffect(() => {
    const chart = chartRef.current
    const container = containerRef.current
    if (!chart || !container) return
    const measure = () => {
      const base = container.getBoundingClientRect().top
      const bottoms = chart
        .panes()
        .map((pane) => (pane.getHTMLElement()?.getBoundingClientRect().bottom ?? base) - base)
      setPaneBottoms((prev) =>
        prev.length === bottoms.length && prev.every((b, i) => b === bottoms[i]) ? prev : bottoms,
      )
    }
    const observer = new ResizeObserver(measure)
    const frame = requestAnimationFrame(() => {
      observer.observe(container)
      for (const pane of chart.panes()) {
        const el = pane.getHTMLElement()
        if (el) observer.observe(el)
      }
      measure()
    })
    return () => {
      cancelAnimationFrame(frame)
      observer.disconnect()
    }
  }, [panes])

  useEffect(() => {
    if (resetKey === 0) return
    releasePrices(false)
    chartRef.current?.priceScale('right').applyOptions({ autoScale: true })
    if (chartRef.current) fitBars(chartRef.current, candlesRef.current.length)
  }, [resetKey, releasePrices])

  // Zoom in on the first bar, with it in the middle of the price pane.
  useEffect(() => {
    const chart = chartRef.current
    const series = candleSeriesRef.current
    const first = candlesRef.current[0]
    if (originKey === 0 || !chart || !series || !first) return
    // The first bar is at logical index 0.
    chart.timeScale().setVisibleLogicalRange({ from: -ORIGIN_BARS, to: ORIGIN_BARS })

    const scale = chart.priceScale('right', 0)
    const { mode, scaleMargins } = scale.options()
    const near = candlesRef.current.slice(0, ORIGIN_BARS + 1)
    const log = mode === PriceScaleMode.Logarithmic && near.every((c) => c.low > 0)
    const to = log ? Math.log : (price: number) => price
    const back = log ? Math.exp : (value: number) => value
    const centre = (to(first.high) + to(first.low)) / 2
    const reach = Math.max(...near.map((c) => Math.max(to(c.high) - centre, centre - to(c.low))))
    // The margins are uneven, so the pane's middle is not the middle of the price range.
    const top = scaleMargins?.top ?? 0
    const bottom = scaleMargins?.bottom ?? 0
    const middle = (0.5 - top) / (1 - top - bottom)
    // Flat bars have no reach to fit, so they get a span of their own.
    const span = (reach * (1 - top - bottom)) / ORIGIN_REACH || Math.abs(centre) * 0.1 || 1
    const max = centre + middle * span
    const priceRange = { minValue: back(max - span), maxValue: back(max) }

    // Auto would pull the prices straight back to fitting the bars.
    prevAutoPanesRef.current = { ...prevAutoPanesRef.current, [PRICE_PANE_ID]: false }
    setAutoPanes((prev) => ({ ...prev, [PRICE_PANE_ID]: false }))
    series.applyOptions({ autoscaleInfoProvider: () => ({ priceRange }) })
    scale.setAutoScale(true)
    priceHeldRef.current = { manual: true }
  }, [originKey])

  return (
    <div
      className={`price-chart-wrap ${onPickTime || onPickPoint ? 'change-pick' : ''} ${dragEnabled ? 'change-drag' : ''}`}
    >
      <div ref={containerRef} className="price-chart" />
      <button
        ref={removeFibRef}
        type="button"
        className="fib-remove"
        onClick={onRemoveFib}
        title="Remove the Fib drawing"
        aria-label="Remove the Fib drawing"
      >
        ✕
      </button>
      <div ref={bandRef} className="change-band" />
      <div ref={joinLineRef} className="join-line" />
      <div ref={beforeJoinRef} className="axis-tint before-join" />
      <div ref={afterJoinRef} className="axis-tint after-join" />
      {hovered && (
        <div
          className={`ohlc-tooltip ${hovered.close >= hovered.open ? 'up' : 'down'}`}
          style={{ right: hovered.right }}
        >
          <div className="ohlc-time">{hovered.time}</div>
          <span>O</span>
          <b>{hovered.open.toFixed(2)}</b>
          <span>H</span>
          <b>{hovered.high.toFixed(2)}</b>
          <span>L</span>
          <b>{hovered.low.toFixed(2)}</b>
          <span>C</span>
          <b>{hovered.close.toFixed(2)}</b>
        </div>
      )}
      {panes.map((pane, i) =>
        paneBottoms[i] === undefined ? null : (
          <button
            key={pane.id}
            type="button"
            className={`pane-auto ${isAuto(pane.id) ? 'active' : ''}`}
            style={{ top: paneBottoms[i] - 4 }}
            onClick={() => setAutoPanes((prev) => ({ ...prev, [pane.id]: !isAuto(pane.id) }))}
            title={`${pane.label}: keep this pane's y-axis fitted to the visible bars`}
          >
            Auto
          </button>
        ),
      )}
      {children}
    </div>
  )
}
