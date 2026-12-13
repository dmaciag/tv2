import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { chartStateApi, type ChartRef, type TimeRange } from '../api/chartStateApi'
import { fractalApi, type FractalMatch } from '../api/fractalApi'
import { indicatorApi } from '../api/indicatorApi'
import type { SavedViewInput } from '../api/savedViewApi'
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
  type IndicatorResult,
  type Timeframe,
  type Variation,
} from '../types/candle'
import { explodeDown, explodeTargets, SCENARIOS, type ScenarioId } from '../types/explode'
import { shiftCandles } from '../types/priceShift'
import { mergeCandles } from '../types/synthetic'
import { scaleCandles, zeroBaseFactor } from '../types/zeroBase'
import { ExplodeControl } from './ExplodeControl'
import { PriceChart, type ChartTheme, type ChartView } from './PriceChart'
import './ChartPanel.css'

const darkQuery = window.matchMedia('(prefers-color-scheme: dark)')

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
}

const chartKey = (chart: ChartRef) => `${chart.ticker}:${chart.interval}`
const syntheticKey = (ticker: string, timeframe: ChartTimeframe) => `${ticker}:${timeframe}`

// The real timeframes along the bottom row, the calculated ones stacked above them.
const TIMEFRAME_ROWS = 3
const TIMEFRAME_COLUMNS = TIMEFRAMES.map((tf) => ({
  real: tf,
  synthetic: SYNTHETIC_TIMEFRAMES.filter((s) => s.column === tf.value),
}))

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
  savedViews: SavedViewInput[]
}

export function ChartPanel({ panelId, label, defaultChart, openRequest, onSaveView, savedViews }: Props) {
  const [tickerInput, setTickerInput] = useState('')
  const [force, setForce] = useState(false)
  const [query, setQuery] = useState<Query | null>(null)
  const [loaded, setLoaded] = useState<{ query: Query; data: ChartData; view: ChartView } | null>(
    null,
  )
  const [failed, setFailed] = useState<{ query: Query; message: string } | null>(null)

  const [theme, setTheme] = useState<ChartTheme>(darkQuery.matches ? 'dark' : 'light')
  const [logScale, setLogScale] = useState(true)
  const [resetKey, setResetKey] = useState(0)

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

  useEffect(() => {
    chartStateApi
      .getPanel(panelId)
      .catch(() => null)
      .then((saved) => {
        const chart = saved ?? defaultChart
        setTickerInput(chart.ticker)
        setQuery({ ticker: chart.ticker, timeframe: chart.interval, force: false })
      })
  }, [panelId, defaultChart])

  useEffect(() => {
    if (!openRequest) return
    const { ticker, interval, from, to } = openRequest.view
    const key = isSynthetic(interval)
      ? syntheticKey(ticker, interval)
      : chartKey({ ticker, interval })
    rangesRef.current.set(key, { from, to })
    setTickerInput(ticker)
    setQuery({ ticker, timeframe: interval, force: false })
  }, [openRequest])

  useEffect(() => {
    if (!query) return
    let stale = false
    explodeRequestRef.current++ // drop an explosion still on its way
    const { timeframe: shownTimeframe } = query
    const synthetic = isSynthetic(shownTimeframe)
    const base = isSynthetic(shownTimeframe) ? SYNTHETIC_BY_VALUE[shownTimeframe].base : shownTimeframe
    const chart: ChartRef = { ticker: query.ticker, interval: base }
    const knownRange =
      rangesRef.current.get(syntheticKey(query.ticker, query.timeframe)) ??
      rangesRef.current.get(chartKey(chart))
    const loadData = symbolApi.chart(query.ticker, base, query.force).then(async (data) => {
      if (!synthetic) return data
      const candles = mergeCandles(data.candles, base, SYNTHETIC_BY_VALUE[shownTimeframe].size)
      const ids = data.indicators.map((i) => i.id)
      return { ...data, candles, indicators: await indicatorApi.calculate(candles, ids) }
    })
    Promise.all([
      loadData,
      knownRange ?? chartStateApi.getView(chart.ticker, chart.interval).catch(() => null),
    ])
      .then(([data, range]) => {
        if (stale) return
        const shown: ChartRef = { ticker: data.ticker, interval: data.interval }
        setLoaded({ query, data, view: { chart: shown, range } })
        setChange(null)
        setZeroFactor(null)
        setEditedIndicators(null)
        setExplosion(null)
        setExplodeBusy(null)
        setExplodeError(null)
        if (!synthetic) chartStateApi.setPanel(panelId, shown).catch(() => {})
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

  const shownSynthetic =
    loaded && isSynthetic(loaded.query.timeframe) ? SYNTHETIC_BY_VALUE[loaded.query.timeframe] : null
  const baseInterval = loaded?.view.chart.interval
  const targets = loaded ? explodeTargets(loaded.query.timeframe) : []
  const explodeInto = targets.find((t) => t === explodeIntoChoice) ?? targets[0]

  /** Where the visible window of the real (not exploded) chart is remembered. */
  function realRangeKey() {
    if (!loaded) return ''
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
    : shownSynthetic
      ? (chart: ChartRef, range: TimeRange) =>
          rangesRef.current.set(syntheticKey(chart.ticker, shownSynthetic.value), range)
      : handleVisibleRangeChange

  const [saveStatus, setSaveStatus] = useState<'saving' | 'saved' | 'failed' | null>(null)
  const saveStatusTimerRef = useRef<number | undefined>(undefined)

  useEffect(() => () => window.clearTimeout(saveStatusTimerRef.current), [])

  function handleSaveView() {
    if (!loaded || candles.length === 0) return
    // "Add" always saves the real chart, even while exploded bars are showing.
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
      (v) => v.interval === loaded.query.timeframe && normalizeTicker(v.ticker) === normalizeTicker(loaded.data.ticker),
    )

  function handleSubmit(e: FormEvent) {
    e.preventDefault()
    const ticker = normalizeTicker(tickerInput)
    setTickerInput(ticker)
    if (ticker) setQuery({ ticker, timeframe, force })
  }

  const last = shownCandles.at(-1)
  const prev = shownCandles.at(-2)
  const lastChange = last && prev ? ((last.close - prev.close) / prev.close) * 100 : null

  return (
    <section className={`chart-panel ${theme}`}>
      <form className="chart-toolbar" onSubmit={handleSubmit}>
        <input
          className="ticker-input"
          placeholder="Ticker or formula, e.g. AAPL or TTD/(AAPL^0.5*MSFT^0.5)"
          value={tickerInput}
          onChange={(e) => setTickerInput(e.target.value)}
          aria-label="Ticker"
        />
        <div className="timeframes" role="group" aria-label="Timeframe">
          {TIMEFRAME_COLUMNS.flatMap(({ real, synthetic }, column) =>
            [...synthetic, real].map(
              (tf) =>
                tf && (
                  <button
                    key={tf.value}
                    type="button"
                    className={`${'base' in tf ? 'synthetic' : ''} ${tf.value === timeframe ? 'active' : ''}`}
                    style={{ gridRow: TIMEFRAME_ROWS - ('base' in tf ? tf.row : 0), gridColumn: column + 1 }}
                    aria-pressed={tf.value === timeframe}
                    disabled={!query}
                    title={
                      'base' in tf
                        ? `Synthetic: every ${tf.size} ${INTERVAL_LABELS[tf.base]} bars merged in the browser. Not cached or saved; `
                        : undefined
                    }
                    onClick={() => query && setQuery({ ...query, timeframe: tf.value, force })}
                  >
                    {tf.label}
                  </button>
                ),
            ),
          )}
        </div>
        <button type="submit" disabled={loading}>
          {loading ? 'Loading…' : 'Load'}
        </button>
        <label className="force-toggle" title="Re-download from yfinance instead of using the JSON cache">
          <input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} />
          Force
        </label>
        <button
          type="button"
          onClick={handleSaveView}
          disabled={candles.length === 0 || saveStatus === 'saving' || alreadyAdded}
          title={
            alreadyAdded
              ? 'This ticker and timeframe are already in Saved views. Delete it there to add it again.'
              : `Save this chart's ticker, timeframe and visible window to Saved views. Open it again later in ${label}.`
          }
        >
          {saveStatus === 'saved' ? 'Saved ✓' : saveStatus === 'failed' ? 'Save failed' : 'Add'}
        </button>

        <span className="toolbar-spacer" />

        <button
          type="button"
          className={change ? 'active' : ''}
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
          className={zeroFactor !== null ? 'active' : ''}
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
        <button
          type="button"
          onClick={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
          title="Toggle dark mode"
        >
          {theme === 'dark' ? '☀' : '☾'}
        </button>
      </form>

      {loaded && last && (
        <div className="chart-legend">
          <strong>{loaded.data.ticker}</strong>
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
        boxes={fractalBoxes}
        indicatorStretch={2}
        onPickTime={change?.phase === 'left' || change?.phase === 'right' ? pickChangeEdge : undefined}
        onDragPrice={change?.phase === 'drag' ? dragChange : undefined}
        onVisibleRangeChange={handleRangeChange}
        theme={theme}
        logScale={logScale}
        resetKey={resetKey}
        priceFactor={zeroFactor ?? 1}
      />
    </section>
  )
}
