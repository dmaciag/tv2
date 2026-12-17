import { useEffect, useMemo, useState } from 'react'
import { indicatorApi } from '../api/indicatorApi'
import { symbolApi } from '../api/symbolApi'
import { INTERVAL_LABELS, TIMEFRAMES, type Candle, type IndicatorResult, type Timeframe } from '../types/candle'
import { isShoeTimeframe, type ShoeTimeframe } from '../types/pattern'
import { mergeWeeks } from '../types/synthetic'
import type { Theme } from '../types/theme'
import { Modal } from './Modal'
import { PatternInspector } from './PatternInspector'
import { PriceChart, type ChartView } from './PriceChart'
import { usePatterns } from './usePatterns'
import './ShoeChartModal.css'

const NO_CANDLES: Candle[] = []
const ignoreRange = () => {}

/** Bars shown on each side of a shoe, as a share of its length. */
const MARGIN = 0.6

const formatMonth = (seconds: number) =>
  new Date(seconds * 1000).toLocaleDateString(undefined, { year: 'numeric', month: 'short', timeZone: 'UTC' })

interface Loaded {
  timeframe: Timeframe
  candles: Candle[]
  indicators: IndicatorResult[]
}

async function load(ratio: string, timeframe: Timeframe): Promise<Loaded> {
  // Weeks are merged from the daily bars, as in the scan, so its shoes are found here too.
  const weekly = timeframe === '1wk'
  const chart = await symbolApi.chart(ratio, weekly ? '1d' : timeframe, false)
  if (!weekly) return { timeframe, candles: chart.candles, indicators: chart.indicators }
  const candles = mergeWeeks(chart.candles)
  const ids = chart.indicators.map((i) => i.id)
  return { timeframe, candles, indicators: await indicatorApi.calculate(candles, ids) }
}

interface Props {
  ratio: string
  /** The one it opens on. */
  initialTimeframe: ShoeTimeframe
  theme: Theme
  patternSettingsVersion: number
  onClose: () => void
}

/** A ratio's price, MACD and ADX as on the Charts page, with its shoes boxed. */
export function ShoeChartModal({ ratio, initialTimeframe, theme, patternSettingsVersion, onClose }: Props) {
  const [timeframe, setTimeframe] = useState<Timeframe>(initialTimeframe)
  const [loaded, setLoaded] = useState<Loaded | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [logScale, setLogScale] = useState(true)
  const [selected, setSelected] = useState<string | null>(null)
  // The dates the chart has moved to; the latest shoe until another, or another timeframe, is picked.
  const [focused, setFocused] = useState<{ start: number; end: number } | null>(null)

  useEffect(() => {
    let stale = false
    load(ratio, timeframe)
      .then((result) => !stale && setLoaded(result))
      .catch((err: Error) => !stale && setError(err.message))
    return () => {
      stale = true
    }
  }, [ratio, timeframe])

  // Never the bars of the timeframe just left.
  const data = loaded?.timeframe === timeframe ? loaded : null
  const candles = data?.candles ?? NO_CANDLES
  const {
    patterns,
    error: scanError,
    scanning,
    judge,
  } = usePatterns(candles, ratio, timeframe, true, patternSettingsVersion)

  const boxes = useMemo(
    () =>
      patterns.map((p) => {
        const id = String(p.primary_peak)
        return {
          id,
          start: p.start,
          end: p.end,
          low: p.low,
          high: p.high,
          label: p.scores.overall.toFixed(0),
          tone: id === selected ? ('selected' as const) : p.label === 'rejected' ? ('dim' as const) : undefined,
        }
      }),
    [patterns, selected],
  )

  const { start, end } = focused ?? patterns.at(-1) ?? {}

  /** Stays on the dates in view where the new timeframe has them. */
  function changeTimeframe(next: Timeframe) {
    if (start !== undefined && end !== undefined) setFocused({ start, end })
    setSelected(null)
    setError(null)
    setTimeframe(next)
  }

  const view = useMemo<ChartView>(() => {
    const chart = { ticker: ratio, interval: timeframe }
    if (start === undefined || end === undefined || !candles.length) return { chart, range: null }
    const margin = (end - start) * MARGIN
    const first = candles[0].time
    const last = candles[candles.length - 1].time
    const from = Math.max(start - margin, first)
    const to = Math.min(end + margin, last)
    // Hourly bars, for one, may not go back that far: then the chart shows its latest bars.
    return { chart, range: from < to ? { from, to } : null }
  }, [ratio, timeframe, candles, start, end])

  const inspected = patterns.find((p) => String(p.primary_peak) === selected)

  return (
    <Modal label={`${ratio} ${INTERVAL_LABELS[timeframe]}`} onClose={onClose}>
      <div className={`chart-panel shoe-chart ${theme}`}>
        <header>
          <strong>{ratio}</strong>
          <div className="shoe-timeframes" role="group" aria-label="Timeframe">
            {TIMEFRAMES.map((tf) => (
              <button
                key={tf.value}
                type="button"
                className={tf.value === timeframe ? 'active' : ''}
                aria-pressed={tf.value === timeframe}
                onClick={() => changeTimeframe(tf.value)}
              >
                {tf.label}
              </button>
            ))}
          </div>
          {!isShoeTimeframe(timeframe) && <span>Shoes are only looked for on 1D and 1W</span>}
          {data && isShoeTimeframe(timeframe) && !scanning && !scanError && patterns.length === 0 && <span>No shoe found</span>}
          {patterns.map((p) => (
            <button
              key={p.primary_peak}
              type="button"
              className={p.start === start && p.end === end ? 'active' : ''}
              aria-pressed={p.start === start && p.end === end}
              title="Move the chart to this shoe"
              onClick={() => setFocused({ start: p.start, end: p.end })}
            >
              {formatMonth(p.start)} · {p.scores.overall.toFixed(0)}
            </button>
          ))}
          <button type="button" className={`log ${logScale ? 'active' : ''}`} onClick={() => setLogScale((v) => !v)}>
            Log
          </button>
        </header>
        {(error ?? scanError) && (
          <p className="chart-error" role="alert">
            {error ?? scanError}
          </p>
        )}
        {!data || scanning ? (
          !error && <p className="shoe-chart-loading">Loading…</p>
        ) : (
          <PriceChart
            candles={candles}
            indicators={data.indicators}
            view={view}
            onVisibleRangeChange={ignoreRange}
            theme={theme}
            logScale={logScale}
            resetKey={0}
            indicatorStretch={2}
            adxBoxes={boxes}
            onSelectAdxBox={setSelected}
          >
            {inspected && (
              <PatternInspector
                key={inspected.primary_peak}
                pattern={inspected}
                canJudge
                onJudge={judge}
                onClose={() => setSelected(null)}
              />
            )}
          </PriceChart>
        )}
      </div>
    </Modal>
  )
}
