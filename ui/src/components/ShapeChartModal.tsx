import { useEffect, useMemo, useState } from 'react'
import {
  CHART_TIMEFRAMES,
  shapeScanApi,
  timeframeLabel,
  type ShapeBox,
  type ShapeComparison,
  type ShapeRow,
  type ShapeSide,
} from '../api/shapeScanApi'
import type { Theme } from '../types/theme'
import type { PaneArrow, PriceBox } from './boxesPrimitive'
import { Modal } from './Modal'
import { PriceChart, type ChartView } from './PriceChart'
import './ShapeChartModal.css'

const ignoreRange = () => {}

/** Bars shown on each side of the yellow box, as a share of its length. */
const MARGIN = 0.1

const CHILD_COLORS = ['#ff5fd2', '#22b8cf', '#a78bfa', '#84cc16', '#fb923c']
const CLIMB_COLOR = '#60a5fa'
type PanelId = ShapeBox['panel']

const formatDay = (seconds: number) =>
  new Date(seconds * 1000).toLocaleDateString(undefined, { dateStyle: 'medium', timeZone: 'UTC' })

/** The part of a shape's name before its details. */
const short = (shape: string) => shape.split(',')[0]

/** The same color for the first child, the second and so on, so that the two charts can be matched up by eye. */
function colored(boxes: ShapeBox[], panel: PanelId): (ShapeBox & { color?: string })[] {
  let child = 0
  return boxes
    .filter((b) => b.panel === panel)
    .sort((a, b) => Number(b.name === '1') - Number(a.name === '1') || a.start - b.start)
    .map((b) => {
      if (b.name === '1') return b
      return { ...b, color: b.name === 'climb' ? CLIMB_COLOR : CHILD_COLORS[child++ % CHILD_COLORS.length] }
    })
}

const toPriceBoxes = (boxes: ReturnType<typeof colored>): PriceBox[] =>
  boxes.map((b) => ({
    start: b.start,
    end: b.end,
    low: b.low,
    high: b.high,
    label: b.name === '1' ? '' : b.name === short(b.shape) ? b.name : `${b.name}: ${short(b.shape)}`,
    color: b.color,
    dashed: b.name !== '1',
  }))

/** What is drawn on both charts: the numbered MACD arrows, the boxes inside the yellow ones, and the yellow ones. */
interface Shown {
  arrows: boolean
  children: boolean
  yellow: boolean
}

const SHOWN: Shown = { arrows: false, children: true, yellow: true }

const TOGGLES: { key: keyof Shown; label: string; title: string }[] = [
  { key: 'arrows', label: 'Arrows', title: 'The numbered MACD arrows' },
  { key: 'children', label: 'Child boxes', title: 'The boxes inside the yellow ones' },
  { key: 'yellow', label: 'Yellow boxes', title: 'The yellow box of each panel' },
]

interface LabeledProps {
  name: string
  chart: ShapeSide
  theme: Theme
  logScale: boolean
  shown: Shown
}

/** Price, MACD and ADX with their yellow boxes, the children in them and the numbered legs of MACD. */
function LabeledChart({ name, chart, theme, logScale, shown }: LabeledProps) {
  const { drawn, arrows, view } = useMemo(() => {
    const macd = colored(chart.boxes, 'macd')
    const arrows: PaneArrow[] = chart.legs.map((leg) => ({
      start: leg.start,
      end: leg.end,
      from: leg.from_value,
      to: leg.to_value,
      label: String(leg.number),
      color: macd.find((b) => b.name === leg.piece)?.color ?? CHILD_COLORS[0],
    }))
    const times = chart.candles.map((c) => c.time)
    const yellow = chart.boxes.filter((b) => b.name === '1')
    const first = yellow.length ? times.indexOf(Math.min(...yellow.map((b) => b.start))) : 0
    const last = yellow.length ? times.indexOf(Math.max(...yellow.map((b) => b.end))) : times.length - 1
    const margin = Math.ceil((last - first) * MARGIN)
    const view: ChartView = {
      chart: { ticker: name, interval: '1d' },
      range: { from: times[Math.max(first - margin, 0)], to: times[Math.min(last + margin, times.length - 1)] },
    }
    // Colored before any are left out, so a child keeps its color whatever else is shown.
    const wanted = (boxes: ReturnType<typeof colored>) =>
      toPriceBoxes(boxes.filter((b) => (b.name === '1' ? shown.yellow : shown.children)))
    const drawn = {
      price: wanted(colored(chart.boxes, 'price')),
      macd: wanted(macd),
      adx: wanted(colored(chart.boxes, 'adx')),
    }
    return { drawn, arrows: shown.arrows ? arrows : [], view }
  }, [chart, name, shown])

  return (
    <PriceChart
      candles={chart.candles}
      indicators={chart.indicators}
      view={view}
      onVisibleRangeChange={ignoreRange}
      theme={theme}
      logScale={logScale}
      resetKey={0}
      indicatorStretch={2}
      boxes={drawn.price}
      macdBoxes={drawn.macd}
      macdArrows={arrows}
      adxBoxes={drawn.adx}
    />
  )
}

const percent = (value: number | null) => (value == null ? '–' : `${value.toFixed(0)}%`)

interface TimeframesProps {
  name: string
  options: { value: string | null; label: string }[]
  value: string | null
  onChange: (value: string | null) => void
}

function Timeframes({ name, options, value, onChange }: TimeframesProps) {
  return (
    <div className="shape-timeframes" role="group" aria-label={`Timeframe of ${name}`}>
      {options.map((o) => (
        <button
          key={o.label}
          type="button"
          className={o.value === null ? 'labeled' : undefined}
          title={o.value === null ? 'Your labeled screenshot' : undefined}
          aria-pressed={o.value === value}
          onClick={() => onChange(o.value)}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}

interface SideProps {
  side: ShapeSide
  theme: Theme
  logScale: boolean
  shown: Shown
}

function Side({ side, theme, logScale, shown }: SideProps) {
  return (
    <>
      {side.note && <p className={side.candles.length ? 'shape-note' : 'shape-chart-message'}>{side.note}</p>}
      {side.candles.length > 0 && (
        <LabeledChart
          key={`${side.timeframe} ${side.labeled}`}
          name={`${side.title} ${side.timeframe}`}
          chart={side}
          theme={theme}
          logScale={logScale}
          shown={shown}
        />
      )}
    </>
  )
}

interface Props {
  row: ShapeRow
  theme: Theme
  onClose: () => void
}

/**
 * A found reversal beside the labeled chart it is most similar to, both labeled, filling the screen. Either can
 * be put on another timeframe: its shapes are then found again, and every percent is that of the two charts shown.
 */
export function ShapeChartModal({ row, theme, onClose }: Props) {
  const [left, setLeft] = useState<string>(row.timeframe)
  const [right, setRight] = useState<string | null>(null)
  const [both, setBoth] = useState<ShapeComparison | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [logScale, setLogScale] = useState(true)
  const [shown, setShown] = useState<Shown>(SHOWN)

  useEffect(() => {
    let stale = false
    setLoading(true)
    setError('')
    shapeScanApi
      .compare(row, left, right)
      .then((result) => !stale && setBoth(result))
      .catch((err: Error) => !stale && setError(err.message))
      .finally(() => !stale && setLoading(false))
    return () => {
      stale = true
    }
  }, [row, left, right])

  const rightOptions = useMemo(() => {
    const labeled = { value: null, label: row.like_timeframe }
    const same = CHART_TIMEFRAMES.some((t) => t.label === labeled.label)
    return same
      ? CHART_TIMEFRAMES.map((t) => (t.label === labeled.label ? labeled : t))
      : [labeled, ...CHART_TIMEFRAMES]
  }, [row])

  const { rating, word, likeness, status } = both ?? row
  const score = both ? both.left.score : row.score
  const mine = both?.left
  const theirs = both?.right
  const message = <p className="shape-chart-message">{error ? '' : 'Loading…'}</p>

  return (
    <Modal label={`${row.ratio} beside ${row.like_title}`} onClose={onClose}>
      <div className={`chart-panel shape-chart ${theme} ${loading ? 'loading' : ''}`} aria-busy={loading}>
        <header>
          <span>
            <b>{percent(rating)}</b> {word ? `${word} bottom` : 'No rating'}
          </span>
          <span title="The reversal rules, not the likeness: a long steady fall that has only just turned, MACD back toward zero and above its signal, and an ADX hump with red ahead before green crosses it">
            Rules <b>{percent(score)}</b>
          </span>
          <span>
            Similarity <b>{percent(likeness)}</b>
          </span>
          <span>
            {status === 'confirmed'
              ? 'Confirmed: green crossed above red and stayed there'
              : status === 'forming'
                ? 'Forming: green has not yet crossed above red and stayed there'
                : mine?.note}
          </span>
          {mine?.bars && theirs?.bars && (
            <span title="Bars from top to end. With many more than the other chart, the same shape is full of noise and similarity is lower.">
              Detail <b>{mine.bars}</b> vs <b>{theirs.bars}</b> bars
            </span>
          )}
          {both?.same_detail && both.same_detail !== left && (
            <button type="button" className="log" onClick={() => setLeft(both.same_detail!)}>
              Match detail: left on {timeframeLabel(both.same_detail)}
            </button>
          )}
          {error && <span role="alert">{error}</span>}
          <span className="shape-toggles end" role="group" aria-label="Drawn on both charts">
            {TOGGLES.map((t) => (
              <button
                key={t.key}
                type="button"
                className={`log ${shown[t.key] ? 'active' : ''}`}
                title={t.title}
                aria-pressed={shown[t.key]}
                onClick={() => setShown((v) => ({ ...v, [t.key]: !v[t.key] }))}
              >
                {t.label}
              </button>
            ))}
          </span>
          <button type="button" className={`log ${logScale ? 'active' : ''}`} onClick={() => setLogScale((v) => !v)}>
            Log
          </button>
        </header>
        <div className="shape-pair">
          <section>
            <h3>
              {row.ratio} {mine?.timeframe ?? timeframeLabel(row.timeframe)}
              {mine?.start != null && mine.end != null && (
                <span>
                  {formatDay(mine.start)} – {formatDay(mine.end)}
                </span>
              )}
            </h3>
            <Timeframes name={row.ratio} options={CHART_TIMEFRAMES} value={left} onChange={(v) => v && setLeft(v)} />
            {mine ? <Side side={mine} theme={theme} logScale={logScale} shown={shown} /> : message}
          </section>
          <section>
            <h3>
              {both && !both.similar ? 'Closest, but not similar:' : 'Most similar:'} {row.like_title}{' '}
              {theirs?.timeframe ?? row.like_timeframe}
              {theirs?.start != null && theirs.end != null && (
                <span>
                  {formatDay(theirs.start)} – {formatDay(theirs.end)}
                </span>
              )}
              {theirs?.score != null && <span>Rules {percent(theirs.score)}</span>}
              <a href={shapeScanApi.exampleUrl(row.like_image)} target="_blank" rel="noreferrer">
                Open your labeled screenshot
              </a>
            </h3>
            <Timeframes name={row.like_title} options={rightOptions} value={right} onChange={setRight} />
            {theirs ? <Side side={theirs} theme={theme} logScale={logScale} shown={shown} /> : message}
          </section>
        </div>
      </div>
    </Modal>
  )
}
