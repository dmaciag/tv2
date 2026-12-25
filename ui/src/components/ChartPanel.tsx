import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import type { FibLevel } from '../api/fibApi'
import type { ChartBoxes, MatchChart } from '../api/chartMatchingApi'
import { chartStateApi, type ChartRef, type TimeRange } from '../api/chartStateApi'
import { fractalApi, type FractalMatch } from '../api/fractalApi'
import { indicatorApi } from '../api/indicatorApi'
import { SavedViewPicker } from './SavedViewPicker'
import { savedViewApi, type SavedView, type SavedViewInput } from '../api/savedViewApi'
import { normalizeTicker, symbolApi } from '../api/symbolApi'
import {
  EXPLODE_LABELS,
  INTERVAL_LABELS,
  isSynthetic,
  SYNTHETIC_BY_VALUE,
  SYNTHETIC_TIMEFRAMES,
  TIMEFRAMES,
  type Candle,
  type ChartData,
  type ChartTimeframe,
  type ExplodeTarget,
  type IndicatorLine,
  type IndicatorResult,
  type Timeframe,
  type Variation,
} from '../types/candle'
import { explodeDown, explodeTargets, SCENARIOS, type ScenarioId } from '../types/explode'
import { joinSeries } from '../types/dual'
import { shiftCandles } from '../types/priceShift'
import { isShoeTimeframe } from '../types/pattern'
import type { Theme } from '../types/theme'
import { mergeCandles } from '../types/synthetic'
import { scaleCandles, zeroBaseFactor } from '../types/zeroBase'
import { ExplodeControl } from './ExplodeControl'
import type { ChartPoint } from './fibPrimitive'
import { PatternInspector } from './PatternInspector'
import { PriceChart, type ChartView } from './PriceChart'
import { usePatterns } from './usePatterns'
import './ChartPanel.css'

const NO_DATA = { candles: [], indicators: [] }

const SOURCE_LABELS: Record<ChartData['source'], string> = {
  cache: 'cached',
  yfinance: 'downloaded',
  computed: 'computed',
}

const SAVE_VIEW_DELAY_MS = 500

interface Query {
  ticker: string
  timeframe: ChartTimeframe
  force: boolean
  /** Set when only the timeframe was changed, so the chart stays where it is. */
  keepView?: boolean
  /** Dual chart: `ticker` up to `date`, then this one, rescaled to meet it. */
  dual?: { ticker: string; date: string }
  /** Set when undo or redo asked for this, so it is not recorded as a new step. */
  fromHistory?: boolean
}

const chartKey = (chart: ChartRef) => `${chart.ticker}:${chart.interval}`
const syntheticKey = (ticker: string, timeframe: ChartTimeframe) => `${ticker}:${timeframe}`

// The real timeframes along the bottom row, the calculated ones stacked above them.
const TIMEFRAME_ROWS = 3
// Every button with its grid column and row. Calculated timeframes marked `next` get columns after their real one.
const TIMEFRAME_BUTTONS = (() => {
  let column = 0
  return TIMEFRAMES.flatMap((real) => {
    const mine = SYNTHETIC_TIMEFRAMES.filter((s) => s.column === real.value)
    const here = column + 1
    const buttons = [
      ...mine.filter((s) => !('next' in s)).map((tf) => ({ tf, column: here, row: TIMEFRAME_ROWS - tf.row })),
      { tf: real, column: here, row: TIMEFRAME_ROWS },
    ]
    const extra = mine.flatMap((tf) => ('next' in tf ? [{ tf, column: here + tf.next, row: TIMEFRAME_ROWS - tf.row }] : []))
    buttons.push(...extra)
    column = Math.max(here, ...extra.map((b) => b.column))
    return buttons
  })
})()

/** What the chart is showing, as far as undo is concerned: not its zoom, scale or overlays. */
const stateKey = ({ ticker, timeframe, dual }: Query) =>
  JSON.stringify([ticker, timeframe, dual?.ticker ?? '', dual?.date ?? ''])

/** Typing in a box keeps the browser's own Ctrl+Z and Ctrl+X. */
function isTextEntry(target: EventTarget | null) {
  return (
    target instanceof HTMLTextAreaElement ||
    (target instanceof HTMLInputElement && ['text', 'search', ''].includes(target.getAttribute('type') ?? '')) ||
    (target instanceof HTMLElement && target.isContentEditable)
  )
}

const dualKey = (query: Query) =>
  `dual:${query.ticker}|${query.dual?.ticker}|${query.dual?.date}:${query.timeframe}`

type ChangeState =
  | { phase: 'left' }
  | { phase: 'right'; from: number }
  | { phase: 'drag'; from: number; to: number; factor: number; committed: number; seed: number }

const RECALC_DELAY_MS = 150

type FractalState = { candles: Candle[] } & (
  | { status: 'loading' }
  | { status: 'done'; match: FractalMatch }
  | { status: 'error'; message: string }
)

/** Exploded bars standing in for the chart's real ones. */
interface Explosion {
  scenario: ScenarioId
  into: ExplodeTarget
  candles: Candle[]
  indicators: IndicatorResult[]
  view: ChartView
  /** The real chart's window, to explode again from and to return to. */
  returnRange: TimeRange | null
}

export interface OpenRequest {
  view: SavedViewInput
  nonce: number
}

interface Props {
  panelId: string
  label: string
  defaultChart: ChartRef
  openRequest?: OpenRequest | null
  onSaveView: (view: SavedViewInput) => Promise<unknown>
  /** What is already in Saved views, so the same ticker and timeframe is not added twice. */
  savedViews: SavedView[]
  /** Open a saved view in this chart. */
  onOpenView: (view: SavedView, panelId: string) => void
  /** The chart the keyboard acts on. */
  selected: boolean
  onSelect: (panelId: string) => void
  fibLevels: FibLevel[]
  onConfigureFib: () => void
  /** Changes when the detection settings do. */
  patternSettingsVersion: number
  onConfigurePatterns: () => void
  /** Shared by the page and every chart. */
  theme: Theme
  onToggleTheme: () => void
  /** Matching: send this chart's bars and lines up, and draw the shapes it shares with the other charts. */
  matching?: boolean
  onMatchSeries?: (panelId: string, chart: MatchChart | null) => void
  matchBoxes?: ChartBoxes | null
}

export function ChartPanel({ panelId, label, defaultChart, openRequest, onSaveView, savedViews, onOpenView, selected, onSelect, fibLevels, onConfigureFib, patternSettingsVersion, onConfigurePatterns, theme, onToggleTheme, matching = false, onMatchSeries, matchBoxes = null }: Props) {
  // The top, then the bottom; `hover` follows the mouse while the bottom is still to be picked.
  const [fib, setFib] = useState<{ points: ChartPoint[]; hover: ChartPoint | null } | null>(null)
  // Everything this chart has shown since the page loaded, and where undo has got to in it.
  const historyRef = useRef<{ steps: Query[]; index: number }>({ steps: [], index: -1 })
  const [tickerInput, setTickerInput] = useState('')
  const [force, setForce] = useState(false)
  const [query, setQuery] = useState<Query | null>(null)
  const [loaded, setLoaded] = useState<{
    query: Query
    data: ChartData
    view: ChartView
    /** Dual chart: the bar where the two series meet. */
    joinTime: number | null
  } | null>(null)
  const [dualOn, setDualOn] = useState(false)
  const [secondInput, setSecondInput] = useState('')
  const [joinDate, setJoinDate] = useState('')
  const [failed, setFailed] = useState<{ query: Query; message: string } | null>(null)

  const [logScale, setLogScale] = useState(true)
  const [resetKey, setResetKey] = useState(0)
  const [originKey, setOriginKey] = useState(0)

  const rangesRef = useRef(new Map<string, TimeRange>())
  const pendingSaveRef = useRef<{ chart: ChartRef; range: TimeRange } | null>(null)
  const saveTimerRef = useRef<number | undefined>(undefined)

  const flushViewSave = useCallback(() => {
    window.clearTimeout(saveTimerRef.current)
    const pending = pendingSaveRef.current
    pendingSaveRef.current = null
    if (pending) {
      chartStateApi
        .saveView(pending.chart.ticker, pending.chart.interval, pending.range)
        .catch(() => {})
    }
  }, [])

  const [change, setChange] = useState<ChangeState | null>(null)
  const [editedIndicators, setEditedIndicators] = useState<IndicatorResult[] | null>(null)
  const recalcRequestRef = useRef(0)
  const [zeroFactor, setZeroFactor] = useState<number | null>(null) // set while Zero base is on


  const [fractal, setFractal] = useState<FractalState | null>(null)
  const fractalRequestRef = useRef(0)

  const [explosion, setExplosion] = useState<Explosion | null>(null)
  const [explodeBusy, setExplodeBusy] = useState<Query | null>(null) // the query being exploded
  const [explodeError, setExplodeError] = useState<string | null>(null)
  const explodeRequestRef = useRef(0)
  const [explodeVariation, setExplodeVariation] = useState<Variation>('realistic')
  const [explodeIntoChoice, setExplodeIntoChoice] = useState<ExplodeTarget | null>(null)
  const explodedRangeKey = `exploded:${panelId}`

  const handleVisibleRangeChange = useCallback(
    (chart: ChartRef, range: TimeRange) => {
      rangesRef.current.set(chartKey(chart), range)
      const pending = pendingSaveRef.current
      if (pending && chartKey(pending.chart) !== chartKey(chart)) flushViewSave()
      pendingSaveRef.current = { chart, range }
      window.clearTimeout(saveTimerRef.current)
      saveTimerRef.current = window.setTimeout(flushViewSave, SAVE_VIEW_DELAY_MS)
    },
    [flushViewSave],
  )

  useEffect(() => {
    window.addEventListener('pagehide', flushViewSave)
    return () => {
      window.removeEventListener('pagehide', flushViewSave)
      flushViewSave()
    }
  }, [flushViewSave])

  const openedViewRef = useRef(false)

  /** Show a saved view: its inputs, timeframe and window. */
  const showView = useCallback((view: SavedViewInput) => {
    const { ticker, interval, from, to, ticker2, join_date } = view
    const dual = ticker2 && join_date ? { ticker: ticker2, date: join_date } : undefined
    const opened: Query = { ticker, timeframe: interval, force: false, dual }
    const key = dual
      ? dualKey(opened)
      : isSynthetic(interval)
        ? syntheticKey(ticker, interval)
        : chartKey({ ticker, interval })
    rangesRef.current.set(key, { from, to })
    setDualOn(!!dual)
    if (dual) {
      setSecondInput(dual.ticker)
      setJoinDate(dual.date)
    }
    setTickerInput(ticker)
    setQuery(opened)
  }, [])

  // On load: the panel's default saved view if it has one, else the chart it showed last.
  useEffect(() => {
    let cancelled = false
    Promise.all([savedViewApi.defaults(), savedViewApi.list()])
      .then(([defaults, views]) => views.find((v) => v.id === defaults[panelId]) ?? null)
      .catch(() => null)
      .then(async (preferred) => {
        if (cancelled || openedViewRef.current) return
        if (preferred) return showView(preferred)
        const saved = await chartStateApi.getPanel(panelId).catch(() => null)
        if (cancelled || openedViewRef.current) return
        const chart = saved ?? defaultChart
        setTickerInput(chart.ticker)
        setQuery({ ticker: chart.ticker, timeframe: chart.interval, force: false })
      })
    return () => {
      cancelled = true
    }
  }, [panelId, defaultChart, showView])

  useEffect(() => {
    if (!openRequest) return
    openedViewRef.current = true
    showView(openRequest.view)
  }, [openRequest, showView])

  useEffect(() => {
    if (!query) return
    let stale = false
    explodeRequestRef.current++ // drop an explosion still on its way
    const { timeframe: shownTimeframe } = query
    const synthetic = isSynthetic(shownTimeframe)
    const base = isSynthetic(shownTimeframe) ? SYNTHETIC_BY_VALUE[shownTimeframe].base : shownTimeframe
    const chart: ChartRef = { ticker: query.ticker, interval: base }
    const { dual } = query
    // A dual chart is not one ticker, so its window is never read from or saved to the server.
    const knownRange = dual
      ? (rangesRef.current.get(dualKey(query)) ?? null)
      : (rangesRef.current.get(syntheticKey(query.ticker, query.timeframe)) ??
        rangesRef.current.get(chartKey(chart)))
    const loadData = Promise.all([
      symbolApi.chart(query.ticker, base, query.force),
      dual ? symbolApi.chart(dual.ticker, base, query.force) : null,
    ]).then(async ([data, second]) => {
      const joined =
        dual && second
          ? joinSeries(data.candles, second.candles, dual.date, { left: data.ticker, right: second.ticker })
          : null
      if (!synthetic && !joined) return { data, joinTime: null }
      let candles = joined?.candles ?? data.candles
      if (synthetic) candles = mergeCandles(candles, base, SYNTHETIC_BY_VALUE[shownTimeframe].size)
      // After merging, the join falls inside the last bar that starts at or before it.
      const joinTime = joined ? (candles.findLast((c) => c.time <= joined.joinTime)?.time ?? null) : null
      const ids = data.indicators.map((i) => i.id)
      return { data: { ...data, candles, indicators: await indicatorApi.calculate(candles, ids) }, joinTime }
    })
    Promise.all([
      loadData,
      knownRange !== undefined
        ? knownRange
        : chartStateApi.getView(chart.ticker, chart.interval).catch(() => null),
    ])
      .then(([{ data, joinTime }, range]) => {
        if (stale) return
        const shown: ChartRef = { ticker: data.ticker, interval: data.interval }
        setLoaded({ query, data, joinTime, view: { chart: shown, range, keep: query.keepView } })
        // Only what actually loaded is a step, and a new one replaces anything that had been undone.
        const history = historyRef.current
        const current = history.steps[history.index]
        if (!query.fromHistory && (!current || stateKey(current) !== stateKey(query))) {
          history.steps = [...history.steps.slice(0, history.index + 1), query]
          history.index++
        }
        setChange(null)
        setZeroFactor(null)
        setEditedIndicators(null)
        setExplosion(null)
        setExplodeBusy(null)
        setExplodeError(null)
        if (!synthetic && !dual) chartStateApi.setPanel(panelId, shown).catch(() => {})
      })
      .catch((err: Error) => !stale && setFailed({ query, message: err.message }))
    return () => {
      stale = true
    }
  }, [query, panelId])

  const loading = !query || (loaded?.query !== query && failed?.query !== query)
  const error = query && failed?.query === query ? failed.message : null
  const { candles, indicators } = explosion ?? loaded?.data ?? NO_DATA
  const timeframe = query?.timeframe ?? defaultChart.interval

  const changedCandles = useMemo(
    () => (change?.phase === 'drag' ? shiftCandles(candles, change) : candles),
    [candles, change],
  )
  const shownCandles = useMemo(
    () => (zeroFactor === null ? changedCandles : scaleCandles(changedCandles, zeroFactor)),
    [changedCandles, zeroFactor],
  )
  const edited = shownCandles !== candles
  const shownIndicators = edited ? (editedIndicators ?? indicators) : indicators

  useEffect(() => {
    if (!edited) return
    const request = ++recalcRequestRef.current
    const ids = indicators.map((i) => i.id)
    const timer = window.setTimeout(() => {
      indicatorApi
        .calculate(shownCandles, ids)
        .then((result) => request === recalcRequestRef.current && setEditedIndicators(result))
        .catch(() => {})
    }, RECALC_DELAY_MS)
    return () => window.clearTimeout(timer)
  }, [edited, shownCandles, indicators])

  function startChange() {
    recalcRequestRef.current++
    setEditedIndicators(null)
    setChange({ phase: 'left' })
  }

  function clearChange() {
    recalcRequestRef.current++
    setEditedIndicators(null)
    setChange(null)
  }

  const pickChangeEdge = useCallback((time: number) => {
    setChange((c) => {
      if (c?.phase === 'left') return { phase: 'right', from: time }
      if (c?.phase === 'right') {
        const [from, to] = c.from <= time ? [c.from, time] : [time, c.from]
        const seed = Math.floor(Math.random() * 2 ** 32)
        return { phase: 'drag', from, to, factor: 1, committed: 1, seed }
      }
      return c
    })
  }, [])

  const dragChange = useCallback((ratio: number, done: boolean) => {
    setChange((c) => {
      if (c?.phase !== 'drag') return c
      const factor = c.committed * ratio
      return { ...c, factor, committed: done ? factor : c.committed }
    })
  }, [])

  const changeBand =
    change?.phase === 'right'
      ? { from: change.from, to: null }
      : change?.phase === 'drag'
        ? { from: change.from, to: change.to }
        : null
  const changeHint =
    change?.phase === 'left'
      ? 'Change: click the left edge'
      : change?.phase === 'right'
        ? 'Change: click the right edge'
        : change?.phase === 'drag'
          ? `Change: drag the price pane up or down · ${change.factor >= 1 ? '+' : ''}${((change.factor - 1) * 100).toFixed(2)}%`
          : null

  const shownFractal = fractal?.candles === shownCandles ? fractal : null
  const fractalBoxes = useMemo(() => {
    if (shownFractal?.status !== 'done') return undefined
    const { small, big, time_scale, price_scale } = shownFractal.match
    return [
      { ...small, label: 'Small' },
      { ...big, label: `Big · ${time_scale.toFixed(1)}× longer · ${price_scale.toFixed(1)}× the move` },
    ]
  }, [shownFractal])
  const fractalHint =
    shownFractal?.status === 'loading'
      ? 'Fractal: searching the visible bars…'
      : shownFractal?.status === 'done'
        ? `Fractal: ${(shownFractal.match.correlation * 100).toFixed(0)}% shape match`
        : shownFractal?.status === 'error'
          ? `Fractal: ${shownFractal.message}`
          : null

  const [patternsOn, setPatternsOn] = useState(false)
  const [selectedPattern, setSelectedPattern] = useState<string | null>(null)
  // Bars the user dragged or exploded are not market data; Zero base only rescales, which ADX ignores.
  const madeUp = !!explosion || changedCandles !== candles
  const patternSymbol = loaded
    ? loaded.data.ticker +
      (loaded.query.dual ? ` then ${loaded.query.dual.ticker} from ${loaded.query.dual.date}` : '') +
      (madeUp ? ' (edited)' : '')
    : ''
  const shownTimeframe = explosion?.into ?? loaded?.query.timeframe ?? ''
  const canFindShoes = isShoeTimeframe(shownTimeframe)
  const { patterns, error: patternError, scanning, judge } = usePatterns(
    changedCandles,
    patternSymbol,
    shownTimeframe,
    patternsOn,
    patternSettingsVersion,
  )
  const inspected = patterns.find((p) => String(p.primary_peak) === selectedPattern)
  const patternBoxes = useMemo(
    () =>
      patterns.map((p) => {
        const id = String(p.primary_peak)
        return {
          id,
          start: p.start,
          end: p.end,
          low: p.low,
          high: p.high,
          label: `${p.scores.overall.toFixed(0)}${p.status === 'developing' ? ' developing' : ''}${p.label === 'accepted' ? ' ✓' : p.label === 'rejected' ? ' ✕' : ''}`,
          tone: id === selectedPattern ? ('selected' as const) : p.label === 'rejected' ? ('dim' as const) : undefined,
        }
      }),
    [patterns, selectedPattern],
  )
  const patternHint = !patternsOn || !canFindShoes
    ? null
    : patternError
      ? `Shoes: ${patternError}`
      : scanning
        ? 'Shoes: scanning…'
        : `Shoes: ${patterns.length}`

  /** Rescale so the lowest price now in view is 1; press again to go back to real prices. */
  function handleZeroBase() {
    recalcRequestRef.current++
    setEditedIndicators(null)
    if (zeroFactor !== null) {
      setZeroFactor(null)
      return
    }
    const range = rangesRef.current.get(rangeKey())
    const visible = range ? shownCandles.filter((c) => c.time >= range.from && c.time <= range.to) : shownCandles
    setZeroFactor(zeroBaseFactor(visible.length > 0 ? visible : shownCandles))
  }

  function handleFractal() {
    const request = ++fractalRequestRef.current
    if (shownFractal) {
      setFractal(null)
      return
    }
    const range = rangesRef.current.get(rangeKey())
    const bars = shownCandles
    const visible = range ? bars.filter((c) => c.time >= range.from && c.time <= range.to) : bars
    setFractal({ candles: bars, status: 'loading' })
    fractalApi
      .find(visible.length > 0 ? visible : bars)
      .then(
        (match) =>
          request === fractalRequestRef.current && setFractal({ candles: bars, status: 'done', match }),
      )
      .catch(
        (err: Error) =>
          request === fractalRequestRef.current &&
          setFractal({ candles: bars, status: 'error', message: err.message }),
      )
  }

  const fibPicking = !!fib && fib.points.length < 2
  const fibPoints = useMemo(
    () => (fib?.hover && fibPicking ? [...fib.points, fib.hover] : fib?.points),
    [fib, fibPicking],
  )
  const fibHint = !fib ? null : ['Fib: click the top', 'Fib: click the bottom', null][fib.points.length]

  const pickFibPoint = useCallback((point: ChartPoint) => {
    setFib((f) => (f && f.points.length < 2 ? { points: [...f.points, point], hover: null } : f))
  }, [])
  const hoverFibPoint = useCallback((point: ChartPoint | null) => {
    setFib((f) => (f?.points.length === 1 ? { ...f, hover: point } : f))
  }, [])

  const changeFib = useCallback((points: ChartPoint[]) => setFib({ points, hover: null }), [])
  const removeFib = useCallback(() => setFib(null), [])

  // A drawing belongs to the prices it was made on: it stays across timeframes, not tickers or rescaling.
  const drawnOn = JSON.stringify([loaded?.query.ticker, loaded?.query.dual, zeroFactor])
  const [fibDrawnOn, setFibDrawnOn] = useState(drawnOn)
  if (fibDrawnOn !== drawnOn) {
    setFibDrawnOn(drawnOn)
    setFib(null)
  }

  const shownSynthetic =
    loaded && isSynthetic(loaded.query.timeframe) ? SYNTHETIC_BY_VALUE[loaded.query.timeframe] : null
  const baseInterval = loaded?.view.chart.interval
  const targets = loaded ? explodeTargets(loaded.query.timeframe) : []
  const explodeInto = targets.find((t) => t === explodeIntoChoice) ?? targets[0]

  /** Where the visible window of the real (not exploded) chart is remembered. */
  function realRangeKey() {
    if (!loaded) return ''
    if (loaded.query.dual) return dualKey(loaded.query)
    return shownSynthetic
      ? syntheticKey(loaded.query.ticker, shownSynthetic.value)
      : chartKey(loaded.view.chart)
  }

  function rangeKey() {
    return explosion ? explodedRangeKey : realRangeKey()
  }

  /** Anything laid over the previous bars no longer applies. */
  function dropEdits() {
    recalcRequestRef.current++
    setEditedIndicators(null)
    setChange(null)
    setZeroFactor(null)
  }

  function runExplode(scenario: ScenarioId, into: ExplodeTarget, variation: Variation) {
    if (!loaded || !baseInterval) return
    const { query: shownQuery, data, view } = loaded
    const request = ++explodeRequestRef.current
    const returnRange = explosion ? explosion.returnRange : (rangesRef.current.get(realRangeKey()) ?? null)
    const bars = data.candles
    const from = returnRange?.from ?? bars[0].time
    const to = returnRange?.to ?? Number.MAX_SAFE_INTEGER
    setExplodeBusy(shownQuery)
    setExplodeError(null)
    explodeDown({
      symbol: data.ticker,
      interval: baseInterval,
      candles: bars,
      from,
      to: Math.min(to, bars[bars.length - 1].time),
      into,
      scenario,
      variation,
    })
      .then((result) => {
        if (request !== explodeRequestRef.current) return
        const range = { from: result.candles[0].time, to: result.candles[result.candles.length - 1].time }
        rangesRef.current.set(explodedRangeKey, range)
        dropEdits()
        setExplosion({
          ...result,
          scenario,
          into,
          returnRange,
          // Only the axis reads this interval; the cast covers targets with no chart timeframe of their own.
          view: { chart: { ticker: view.chart.ticker, interval: into as Timeframe }, range },
        })
        setExplodeBusy(null)
      })
      .catch((err: Error) => {
        if (request !== explodeRequestRef.current) return
        setExplodeError(err.message)
        setExplodeBusy(null)
      })
  }

  function backToRealBars() {
    if (!explosion) return
    explodeRequestRef.current++
    dropEdits()
    setLoaded((l) => l && { ...l, view: { chart: l.view.chart, range: explosion.returnRange } })
    setExplosion(null)
    setExplodeBusy(null)
    setExplodeError(null)
  }

  function changeExplodeInto(into: ExplodeTarget) {
    setExplodeIntoChoice(into)
    if (explosion) runExplode(explosion.scenario, into, explodeVariation)
  }

  function changeExplodeVariation(variation: Variation) {
    setExplodeVariation(variation)
    if (explosion) runExplode(explosion.scenario, explosion.into, variation)
  }

  // Exploded bars are made up, so their window is never saved to the server.
  const handleRangeChange = explosion
    ? (_: ChartRef, range: TimeRange) => rangesRef.current.set(explodedRangeKey, range)
    : loaded?.query.dual
      ? (_: ChartRef, range: TimeRange) => rangesRef.current.set(dualKey(loaded.query), range)
      : shownSynthetic
      ? (chart: ChartRef, range: TimeRange) =>
          rangesRef.current.set(syntheticKey(chart.ticker, shownSynthetic.value), range)
      : handleVisibleRangeChange

  // Matching looks at the bars on screen. The range settles a moment after a pan or zoom stops.
  const [matchRange, setMatchRange] = useState<TimeRange | null>(null)
  const matchTimerRef = useRef<number | undefined>(undefined)
  useEffect(() => () => window.clearTimeout(matchTimerRef.current), [])
  const onRangeChange = (chart: ChartRef, range: TimeRange) => {
    handleRangeChange(chart, range)
    window.clearTimeout(matchTimerRef.current)
    matchTimerRef.current = window.setTimeout(() => setMatchRange(range), 400)
  }
  const matchTicker = loaded?.data.ticker ?? ''
  useEffect(() => {
    if (!onMatchSeries) return
    if (!matching || shownCandles.length === 0) {
      onMatchSeries(panelId, null)
      return
    }
    const lines = new Map<string, IndicatorLine>(
      shownIndicators.flatMap((i) => i.lines.map((l): [string, IndicatorLine] => [`${i.id}.${l.key}`, l])),
    )
    const column = (key: string) => {
      const line = lines.get(key)
      if (!line) return []
      const byTime = new Map(line.values.map((v) => [v.time, v.value]))
      return shownCandles.map((c) => byTime.get(c.time) ?? null)
    }
    onMatchSeries(panelId, {
      id: panelId,
      label: `${label} ${matchTicker} ${shownTimeframe}`.trim(),
      times: shownCandles.map((c) => c.time),
      close: shownCandles.map((c) => c.close),
      high: shownCandles.map((c) => c.high),
      low: shownCandles.map((c) => c.low),
      macd: column('macd.macd'),
      adx: column('adx.adx'),
      plus_di: column('adx.plus_di'),
      minus_di: column('adx.minus_di'),
      start: matchRange?.from ?? null,
      end: matchRange?.to ?? null,
    })
  }, [matching, onMatchSeries, panelId, label, matchTicker, shownTimeframe, shownCandles, shownIndicators, matchRange])
  useEffect(() => () => onMatchSeries?.(panelId, null), [onMatchSeries, panelId])
  const priceBoxes = useMemo(
    () => (matchBoxes?.price.length ? [...(fractalBoxes ?? []), ...matchBoxes.price] : fractalBoxes),
    [fractalBoxes, matchBoxes],
  )
  const adxBoxes = useMemo(
    () => (matchBoxes?.adx.length ? [...patternBoxes, ...matchBoxes.adx] : patternBoxes),
    [patternBoxes, matchBoxes],
  )

  const [saveStatus, setSaveStatus] = useState<'saving' | 'saved' | 'failed' | null>(null)
  const saveStatusTimerRef = useRef<number | undefined>(undefined)

  useEffect(() => () => window.clearTimeout(saveStatusTimerRef.current), [])

  function handleSaveView() {
    if (!loaded || candles.length === 0) return
    // "Save" always saves the real chart, even while exploded bars are showing.
    const real = loaded.data.candles
    const range = (explosion ? explosion.returnRange : rangesRef.current.get(realRangeKey())) ?? {
      from: real[0].time,
      to: real[real.length - 1].time,
    }
    window.clearTimeout(saveStatusTimerRef.current)
    setSaveStatus('saving')
    onSaveView({
      ticker: loaded.data.ticker,
      interval: loaded.query.timeframe,
      from: Math.floor(range.from),
      to: Math.ceil(range.to),
      ticker2: loaded.query.dual?.ticker ?? '',
      join_date: loaded.query.dual?.date ?? '',
    })
      .then(() => setSaveStatus('saved'))
      .catch(() => setSaveStatus('failed'))
      .finally(() => {
        saveStatusTimerRef.current = window.setTimeout(() => setSaveStatus(null), 1500)
      })
  }

  const alreadyAdded =
    !!loaded &&
    savedViews.some(
      (v) =>
        v.interval === loaded.query.timeframe &&
        normalizeTicker(v.ticker) === normalizeTicker(loaded.data.ticker) &&
        normalizeTicker(v.ticker2 ?? '') === normalizeTicker(loaded.query.dual?.ticker ?? '') &&
        (v.join_date ?? '') === (loaded.query.dual?.date ?? ''),
    )

  useEffect(() => {
    if (!selected) return
    const onKey = (e: KeyboardEvent) => {
      const key = e.key.toLowerCase()
      if (!(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey || (key !== 'z' && key !== 'x')) return
      if (isTextEntry(e.target) || document.querySelector('dialog[open]')) return
      e.preventDefault()
      const history = historyRef.current
      const index = history.index + (key === 'z' ? -1 : 1)
      const step = history.steps[index]
      if (!step) return
      const current = history.steps[history.index]
      history.index = index
      setTickerInput(step.ticker)
      setDualOn(!!step.dual)
      setSecondInput(step.dual?.ticker ?? '')
      setJoinDate(step.dual?.date ?? '')
      // Going back over a timeframe change stays on the same dates, as making it did.
      const keepView = step.ticker === current.ticker && step.dual?.ticker === current.dual?.ticker
      setQuery({ ...step, force: false, keepView, fromHistory: true })
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [selected])

  function handleSubmit(e: FormEvent) {
    e.preventDefault()
    // Leave the box, so that Ctrl+Z straight after loading undoes the chart rather than the typing.
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur()
    const ticker = normalizeTicker(tickerInput)
    setTickerInput(ticker)
    const second = normalizeTicker(secondInput)
    setSecondInput(second)
    if (!ticker || (dualOn && (!second || !joinDate))) return
    setQuery({ ticker, timeframe, force, dual: dualOn ? { ticker: second, date: joinDate } : undefined })
  }

  function toggleDual() {
    setDualOn(!dualOn)
    // Switching off goes straight back to the first input on its own.
    if (dualOn && query?.dual) setQuery({ ticker: query.ticker, timeframe, force })
  }

  const last = shownCandles.at(-1)
  const prev = shownCandles.at(-2)
  const lastChange = last && prev ? ((last.close - prev.close) / prev.close) * 100 : null

  return (
    <section
      className={`chart-panel ${theme} ${selected ? 'selected' : ''}`}
      onPointerDownCapture={() => onSelect(panelId)}
      onFocusCapture={() => onSelect(panelId)}
    >
      <form className="chart-toolbar" onSubmit={handleSubmit}>
        <div className="ticker-search">
          <SavedViewPicker views={savedViews} onPick={(view) => onOpenView(view, panelId)} />
          <input
            className="ticker-input"
            placeholder="Ticker or formula, e.g. AAPL or TTD/(AAPL^0.5*MSFT^0.5)"
            value={tickerInput}
            onChange={(e) => setTickerInput(e.target.value)}
            aria-label="Ticker"
          />
        </div>
        {dualOn && (
          <>
            <input
              className="ticker-input"
              placeholder="Second ticker or formula (after the join)"
              value={secondInput}
              onChange={(e) => setSecondInput(e.target.value)}
              aria-label="Second ticker"
              required
            />
            <label className="join-date">
              Join on
              <input type="date" value={joinDate} onChange={(e) => setJoinDate(e.target.value)} required />
            </label>
          </>
        )}
        <button
          type="button"
          className={dualOn ? 'active' : ''}
          aria-pressed={dualOn}
          onClick={toggleDual}
          title="Join two inputs into one chart on a date; the second is rescaled so there is no jump"
        >
          Dual
        </button>
        <div className="timeframes" role="group" aria-label="Timeframe">
          {TIMEFRAME_BUTTONS.map(({ tf, column, row }) => (
                  <button
                    key={tf.value}
                    type="button"
                    className={`${'base' in tf ? 'synthetic' : ''} ${tf.value === timeframe ? 'active' : ''}`}
                    style={{ gridRow: row, gridColumn: column }}
                    aria-pressed={tf.value === timeframe}
                    disabled={!query}
                    title={
                      'base' in tf
                        ? `Synthetic: every ${tf.size} ${INTERVAL_LABELS[tf.base]} bars merged in the browser. Not cached or saved; `
                        : undefined
                    }
                    onClick={() => query && setQuery({ ...query, timeframe: tf.value, force, keepView: true, fromHistory: false })}
                  >
                    {tf.label}
                  </button>
          ))}
        </div>
        <button className="tint-blue" type="submit" disabled={loading}>
          {loading ? 'Loading…' : 'Load'}
        </button>
        <label className="force-toggle" title="Re-download from yfinance instead of using the JSON cache">
          <input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} />
          Force
        </label>
        <button className="tint-green"
          type="button"
          onClick={handleSaveView}
          disabled={candles.length === 0 || saveStatus === 'saving' || alreadyAdded}
          title={
            alreadyAdded
              ? 'This chart and timeframe are already in Saved views. Delete it there to add it again.'
              : `Save this chart's ticker, timeframe and visible window to Saved views. Open it again later in ${label}.`
          }
        >
          {saveStatus === 'saved' ? 'Saved ✓' : saveStatus === 'failed' ? 'Save failed' : 'Save'}
        </button>

        <span className="toolbar-spacer" />

        <button
          type="button"
          className={`tint-yellow ${change ? 'active' : ''}`}
          onClick={startChange}
          disabled={candles.length === 0}
          title="Pick a left and right bar, then drag that span up or down to see the indicators on the new prices. Temporary: nothing is saved."
        >
          Change
        </button>
        {change && (
          <button type="button" onClick={clearChange} title="Undo the change and show the real prices">
            Clear
          </button>
        )}
        <button
          type="button"
          className={shownFractal ? 'active' : ''}
          onClick={handleFractal}
          disabled={candles.length === 0}
          title="Find a pattern in the visible bars that repeats at a larger scale, boxed in yellow. Click again to clear."
        >
          Fractal
        </button>
        <button
          type="button"
          className={fib ? 'active' : ''}
          onClick={() => setFib(fib ? null : { points: [], hover: null })}
          onContextMenu={(e) => {
            e.preventDefault()
            onConfigureFib()
          }}
          disabled={candles.length === 0}
          title="Fib retracement: click the top, then the bottom. Drag it, its edges or corners to adjust; click it and press Delete to remove it. Right-click to set the levels."
        >
          Fib
        </button>
        <button
          type="button"
          className={`tint-red ${patternsOn && canFindShoes ? 'active' : ''}`}
          aria-pressed={patternsOn && canFindShoes}
          disabled={!canFindShoes}
          onClick={() => setPatternsOn((on) => !on)}
          onContextMenu={(e) => {
            e.preventDefault()
            onConfigurePatterns()
          }}
          title={
            canFindShoes
              ? 'Find every ADX shoe pattern in this chart and box it in the ADX pane. Click again to clear. Click a box for its scores. Right-click for the detection settings.'
              : 'Shoes are only looked for on 1D and 1W charts'
          }
        >
          Shoe
        </button>
        <ExplodeControl
          targets={targets}
          into={explodeInto}
          onIntoChange={changeExplodeInto}
          variation={explodeVariation}
          onVariationChange={changeExplodeVariation}
          active={explosion?.scenario ?? null}
          busy={!!explodeBusy && explodeBusy === loaded?.query}
          unavailable={
            !loaded ? 'Load a chart first' : 'Explode is only available on 4H, 1D and 1W'
          }
          onPick={(scenario) => explodeInto && runExplode(scenario, explodeInto, explodeVariation)}
          onBack={backToRealBars}
        />

        <button
          type="button"
          className={`tint-red ${zeroFactor !== null ? 'active' : ''}`}
          onClick={handleZeroBase}
          disabled={candles.length === 0}
          title="Rescale every price so the lowest one now in view becomes 1. Click again for the real prices."
        >
          Zero base
        </button>
        <button
          type="button"
          className={logScale ? 'active' : ''}
          onClick={() => setLogScale((v) => !v)}
          title="Logarithmic price scale"
        >
          Log
        </button>
        <button type="button" onClick={() => setResetKey((k) => k + 1)} title="Fit all data">
          Reset
        </button>
        <button className="tint-orange"
          type="button"
          onClick={() => setOriginKey((k) => k + 1)}
          disabled={candles.length === 0}
          title="Zoom in on the very first candle, centred in the chart"
        >
          Origination
        </button>
        <button
          type="button"
          onClick={onToggleTheme}
          title="Toggle dark mode"
        >
          {theme === 'dark' ? '☀' : '☾'}
        </button>
      </form>

      {loaded && last && (
        <div className="chart-legend">
          <strong>{loaded.data.ticker}</strong>
          {loaded.query.dual && (
            <>
              <span>then</span>
              <strong>{loaded.query.dual.ticker}</strong>
              <span>from {loaded.query.dual.date}</span>
            </>
          )}
          <span>
            {explosion
              ? EXPLODE_LABELS[explosion.into]
              : shownSynthetic
                ? `${shownSynthetic.label} (synthetic)`
                : TIMEFRAMES.find((tf) => tf.value === loaded.data.interval)?.label}
          </span>
          <span>{last.close.toFixed(2)}</span>
          {lastChange !== null && (
            <span className={lastChange >= 0 ? 'up' : 'down'}>
              {lastChange >= 0 ? '+' : ''}
              {lastChange.toFixed(2)}%
            </span>
          )}
          {explosion && (
            <span className="fractal-hint">
              Exploded from {INTERVAL_LABELS[loaded.data.interval]} ·{' '}
              {SCENARIOS.find((x) => x.id === explosion.scenario)?.name} (made-up bars)
            </span>
          )}
          {explodeError && <span className="chart-error-inline">Explode: {explodeError}</span>}
          {changeHint && <span className="change-hint">{changeHint}</span>}
          {zeroFactor !== null && (
            <span className="change-hint">Zero base: 1 = {Number((1 / zeroFactor).toPrecision(6))}</span>
          )}
          {fractalHint && <span className="fractal-hint">{fractalHint}</span>}
          {patternHint && (
            <button
              type="button"
              className="pattern-hint"
              onClick={onConfigurePatterns}
              title="Change the detection settings"
            >
              {patternHint} ⚙
            </button>
          )}
          {fibHint && <span className="change-hint">{fibHint}</span>}
          <span className="chart-source">
            {SOURCE_LABELS[loaded.data.source]}{' '}
            {new Date(loaded.data.fetched_at).toLocaleString()}
          </span>
        </div>
      )}

      {error && <p className="chart-error">{error}</p>}

      <PriceChart
        crosshairSyncId={panelId}
        candles={shownCandles}
        indicators={shownIndicators}
        view={explosion?.view ?? loaded?.view ?? null}
        changeBand={changeBand}
        boxes={priceBoxes}
        adxBoxes={adxBoxes}
        macdBoxes={matchBoxes?.macd}
        onSelectAdxBox={setSelectedPattern}
        indicatorStretch={2}
        fibPoints={fibPoints}
        fibLevels={fibLevels}
        onPickPoint={fibPicking ? pickFibPoint : undefined}
        onHoverPoint={fib?.points.length === 1 ? hoverFibPoint : undefined}
        pickSnap={fib?.points.length === 1 ? 'low' : 'high'}
        onConfigureFib={onConfigureFib}
        onChangeFib={fib?.points.length === 2 ? changeFib : undefined}
        onRemoveFib={removeFib}
        joinTime={loaded?.joinTime ?? null}
        onPickTime={change?.phase === 'left' || change?.phase === 'right' ? pickChangeEdge : undefined}
        onDragPrice={change?.phase === 'drag' ? dragChange : undefined}
        onVisibleRangeChange={onRangeChange}
        theme={theme}
        logScale={logScale}
        resetKey={resetKey}
        originKey={originKey}
        priceFactor={zeroFactor ?? 1}
      >
        {inspected && (
          <PatternInspector
            key={`${inspected.symbol}:${inspected.timeframe}:${inspected.primary_peak}`}
            pattern={inspected}
            canJudge={!madeUp}
            onJudge={judge}
            onClose={() => setSelectedPattern(null)}
          />
        )}
      </PriceChart>
    </section>
  )
}
