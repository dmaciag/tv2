import { useEffect, useMemo, useState } from 'react'
import { indicatorApi } from '../api/indicatorApi'
import type { RecognitionRow } from '../api/shapeRecognitionApi'
import { symbolApi } from '../api/symbolApi'
import type { Candle, IndicatorResult } from '../types/candle'
import { CHART_OPTIONS } from '../types/shoeTimeframes'
import type { Theme } from '../types/theme'
import type { PriceBox } from './boxesPrimitive'
import { Modal } from './Modal'
import { PriceChart, type ChartView } from './PriceChart'
import './ShoeChartModal.css'

const ignoreRange = () => {}
const MARGIN = 0.6 // bars shown on each side of the match, as a share of its length
const CHILD_COLORS = ['#4fc3f7', '#ff8a65', '#ba68c8', '#81c784']

interface Props {
  row: RecognitionRow
  /** The library shape's names for its child shapes. */
  childNames: Record<'price' | 'macd', string[]>
  theme: Theme
  onClose: () => void
}

/** Lowest and highest of the values from `start` to `end`. */
function range(points: { time: number; low: number; high: number }[], start: number, end: number) {
  const inside = points.filter((p) => p.time >= start && p.time <= end)
  if (!inside.length) return null
  return { low: Math.min(...inside.map((p) => p.low)), high: Math.max(...inside.map((p) => p.high)) }
}

function boxes(
  points: { time: number; low: number; high: number }[],
  row: RecognitionRow,
  splits: number[],
  names: string[],
  swings: string[],
): PriceBox[] {
  const whole = range(points, row.start, row.end)
  if (!whole) return []
  const edges = [row.start, ...splits, row.end]
  const children = edges.slice(0, -1).flatMap((from, i) => {
    const to = edges[i + 1]
    const r = range(points, from, to)
    const label = [names[i] ?? `Child ${i + 1}`, swings[i]].filter(Boolean).join(': ')
    return r ? [{ start: from, end: to, ...r, label, color: CHILD_COLORS[i % CHILD_COLORS.length], dashed: true }] : []
  })
  // The header names the whole shape; a label here would sit on the first child's.
  return [{ start: row.start, end: row.end, ...whole, label: '' }, ...children]
}

/** A ratio's price, MACD and ADX on the timeframe it matched, with the shape boxed in yellow and its children inside. */
export function RecognitionChartModal({ row, childNames, theme, onClose }: Props) {
  const option = CHART_OPTIONS.find((o) => o.value === row.timeframe)!
  const [data, setData] = useState<{ candles: Candle[]; indicators: IndicatorResult[] } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [logScale, setLogScale] = useState(true)

  useEffect(() => {
    let stale = false
    symbolApi
      .chart(row.ratio, option.source, false)
      .then(async (chart) => {
        if (!option.merge) return { candles: chart.candles, indicators: chart.indicators }
        const candles = option.merge(chart.candles)
        return { candles, indicators: await indicatorApi.calculate(candles, chart.indicators.map((i) => i.id)) }
      })
      .then((result) => !stale && setData(result))
      .catch((err: Error) => !stale && setError(err.message))
    return () => {
      stale = true
    }
  }, [row.ratio, option])

  const priceBoxes = useMemo(() => {
    if (!data) return []
    const shape = boxes(data.candles, row, row.price_splits, childNames.price, row.price_children.split(' → '))
    return shape
  }, [data, row, childNames])
  const macdBoxes = useMemo(() => {
    const line = data?.indicators.find((i) => i.id === 'macd')?.lines.find((l) => l.key === 'macd')
    const points = (line?.values ?? []).map((p) => ({ time: p.time, low: p.value, high: p.value }))
    return boxes(points, row, row.macd_splits, childNames.macd, row.macd_children.split(' → '))
  }, [data, row, childNames])

  const view = useMemo<ChartView>(() => {
    const chart = { ticker: row.ratio, interval: option.interval }
    const from = row.start
    const margin = (row.end - from) * MARGIN
    return { chart, range: { from: from - margin, to: row.end + margin } }
  }, [row, option])

  return (
    <Modal label={`${row.ratio} ${option.label}`} onClose={onClose}>
      <div className={`chart-panel shoe-chart ${theme}`}>
        <header>
          <strong>{row.ratio}</strong>
          <span>{option.label}</span>
          <span>
            {row.shape_name} · {row.similarity.toFixed(0)}% · shape: price {row.price.toFixed(0)}%, MACD{' '}
            {row.macd.toFixed(0)}% · children: price {row.child_price.toFixed(0)}%, MACD {row.child_macd.toFixed(0)}%
          </span>
          <span>
            {row.level === 'granular' ? 'Granular' : 'Denoised'} · against the shape on {row.shape_timeframe} · rough{' '}
            {row.rough.toFixed(0)}% ·{' '}
            {row.span === 'history' && row.bottom && row.boom
              ? `to the bottom ${new Date(row.bottom * 1000).toLocaleDateString(undefined, { dateStyle: 'medium', timeZone: 'UTC' })}, boom ${new Date(row.boom * 1000).toLocaleDateString(undefined, { dateStyle: 'medium', timeZone: 'UTC' })}`
              : 'the whole chart'}
          </span>
          <button type="button" className={`log ${logScale ? 'active' : ''}`} onClick={() => setLogScale((v) => !v)}>
            Log
          </button>
        </header>
        {error && (
          <p className="chart-error" role="alert">
            {error}
          </p>
        )}
        {!data ? (
          !error && <p className="shoe-chart-loading">Loading…</p>
        ) : (
          <PriceChart
            candles={data.candles}
            indicators={data.indicators}
            view={view}
            onVisibleRangeChange={ignoreRange}
            theme={theme}
            logScale={logScale}
            resetKey={0}
            indicatorStretch={2}
            boxes={priceBoxes}
            macdBoxes={macdBoxes}
          />
        )}
      </div>
    </Modal>
  )
}
