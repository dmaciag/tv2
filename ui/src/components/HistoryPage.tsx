import { useEffect, useMemo, useRef, useState } from 'react'
import {
  CandlestickSeries,
  ColorType,
  createChart,
  CrosshairMode,
  LineSeries,
  PriceScaleMode,
  type IChartApi,
  type UTCTimestamp,
} from 'lightweight-charts'
import { ipoApi, type Ipo } from '../api/ipoApi'
import type { Theme } from '../types/theme'
import { IpoPrimitive } from './ipoPrimitive'
import { HISTORY_TIMEFRAMES, scaleRows, type HistoryTimeframe, type Row } from './historyBars'
import { useChartLines, type Tool } from './useChartLines'
import './HistoryPage.css'

/** TradingView weekly exports, indicator columns included. Replace a file to update its chart. */
const VIEWS = {
  ratio: {
    label: 'Ratio',
    title: 'SPX / Gold',
    note: 'S&P 500 priced in ounces of gold',
    url: '/history/spx-gold-1w.csv',
  },
  gold: { label: 'Gold', title: 'Gold', note: 'US dollars per ounce', url: '/history/gold-1w.csv' },
  spx: { label: 'S&P 500', title: 'S&P 500', note: 'Index points', url: '/history/spx-1w.csv' },
}

type View = keyof typeof VIEWS

const UP = '#26a69a'
const DOWN = '#ef5350'
const BLUE = '#2962ff'
const ORANGE = '#ff6d00'

const themes = {
  dark: { background: '#131722', text: '#d1d4dc', grid: '#2a2e39', border: '#363a45', adx: '#ffffff' },
  light: { background: '#ffffff', text: '#191919', grid: '#f0f3fa', border: '#d6dcde', adx: '#191919' },
}

/** The first year each button shows; null is everything there is. */
const RANGES = [null, 1920, 1970, 1980, 2000] as const

const NO_ROWS: Row[] = []

const TOOLS: { tool: Tool; icon: string; label: string }[] = [
  { tool: 'cursor', icon: '↖', label: 'Select and scroll' },
  { tool: 'horizontal', icon: '─', label: 'Horizontal line' },
  { tool: 'vertical', icon: '│', label: 'Vertical line' },
]

function parseCsv(text: string): Row[] {
  const [header, ...lines] = text.trim().split(/\r?\n/)
  const names = header.split(',')
  return lines.map((line) => Object.fromEntries(line.split(',').map((value, i) => [names[i], value])))
}

/** One column as a line; bars the export left empty are left out. */
function column(rows: Row[], name: string) {
  return rows.flatMap((r) => (r[name] ? [{ time: Number(r.time) as UTCTimestamp, value: Number(r[name]) }] : []))
}

function showSince(chart: IChartApi, rows: Row[], year: number | null) {
  if (year === null) return chart.timeScale().fitContent()
  const from = Date.UTC(year, 0, 1) / 1000
  const first = rows.findIndex((r) => Number(r.time) >= from)
  if (first >= 0) chart.timeScale().setVisibleLogicalRange({ from: first, to: rows.length + 2 })
}

export function HistoryPage({ theme }: { theme: Theme }) {
  const container = useRef<HTMLDivElement>(null)
  const chartRef = useRef<IChartApi | null>(null)
  const markers = useRef<IpoPrimitive | null>(null)
  const [view, setView] = useState<View>('ratio')
  const [loaded, setLoaded] = useState<Partial<Record<View, Row[]>>>({})
  const [timeframe, setTimeframe] = useState<HistoryTimeframe>('1W')
  const weekly = loaded[view] ?? NO_ROWS
  const rows = useMemo(() => scaleRows(weekly, timeframe), [weekly, timeframe])
  const [ipos, setIpos] = useState<(Ipo & { image: HTMLImageElement })[]>([])
  const [showIpos, setShowIpos] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [since, setSince] = useState<number | null>(null)
  const [log, setLog] = useState(true) // the ratio has moved forty-fold, which a linear scale flattens

  const missing = !loaded[view]
  useEffect(() => {
    if (!missing) return
    fetch(VIEWS[view].url)
      .then((res) => {
        if (!res.ok) throw new Error(`${res.status} ${res.statusText}`)
        return res.text()
      })
      .then((text) => setLoaded((all) => ({ ...all, [view]: parseCsv(text) })))
      .catch((err: Error) => setError(`Could not load the history data: ${err.message}`))
  }, [view, missing])

  useEffect(() => {
    ipoApi
      .get()
      .then((list) =>
        setIpos(
          list.map((ipo) => {
            const image = new Image()
            image.onload = () => markers.current?.refresh()
            image.src = `/history/logos/${ipo.logo}`
            return { ...ipo, image }
          }),
        ),
      )
      .catch((err: Error) => setError(`Could not load the IPOs: ${err.message}`))
  }, [])

  useEffect(() => {
    if (!container.current || rows.length === 0) return
    const chart = createChart(container.current, {
      autoSize: true,
      crosshair: { mode: CrosshairMode.Normal },
      // The default smallest bar is too wide to fit every week since 1883 on screen.
      timeScale: { minBarSpacing: 0.05 },
    })
    chartRef.current = chart

    const ratio = chart.addSeries(CandlestickSeries, {
      upColor: UP,
      downColor: DOWN,
      borderVisible: false,
      wickUpColor: UP,
      wickDownColor: DOWN,
    })
    ratio.setData(
      rows.map((r) => ({
        time: Number(r.time) as UTCTimestamp,
        open: Number(r.open),
        high: Number(r.high),
        low: Number(r.low),
        close: Number(r.close),
      })),
    )
    const line = (name: string, color: string, pane: number) => {
      const series = chart.addSeries(
        LineSeries,
        { color, lineWidth: 1, title: name, priceLineVisible: false },
        pane,
      )
      series.setData(column(rows, name))
      return series
    }
    markers.current = new IpoPrimitive()
    ratio.attachPrimitive(markers.current)
    // Headroom above the highest price for the IPO icons.
    ratio.priceScale().applyOptions({ scaleMargins: { top: 0.22, bottom: 0.05 } })
    line('EMA', ORANGE, 0)
    line('MACD', BLUE, 1)
    line('Signal', ORANGE, 1)
    line('DI+', UP, 2)
    line('DI-', DOWN, 2)
    line('ADX', themes.dark.adx, 2)
    chart.panes()[0].setStretchFactor(3)

    return () => {
      chartRef.current = null
      markers.current = null
      chart.remove()
    }
  }, [rows])

  const drawing = useChartLines(container, chartRef, rows, view)

  useEffect(() => {
    const chart = chartRef.current
    if (!chart) return
    const colors = themes[theme]
    chart.applyOptions({
      layout: { background: { type: ColorType.Solid, color: colors.background }, textColor: colors.text },
      grid: { vertLines: { color: colors.grid }, horzLines: { color: colors.grid } },
      timeScale: { borderColor: colors.border },
      rightPriceScale: { borderColor: colors.border },
    })
    const adx = chart.panes()[2]?.getSeries().at(-1)
    adx?.applyOptions({ color: colors.adx })
  }, [rows, theme])

  useEffect(() => {
    const times = rows.map((r) => Number(r.time))
    const marks = (showIpos ? ipos : []).flatMap((ipo) => {
      const at = Date.parse(ipo.date) / 1000
      // The last bar starting on or before the date is the week it fell in.
      const after = times.findIndex((t) => t > at)
      const index = (after === -1 ? times.length : after) - 1
      return index < 0 ? [] : [{ index, price: Number(rows[index].high), logo: ipo.image }]
    })
    const tops = rows.map((r) => Math.max(Number(r.high), Number(r.EMA || 0)))
    markers.current?.set(marks, tops, themes[theme].text)
  }, [rows, ipos, showIpos, theme])

  useEffect(() => {
    chartRef.current?.priceScale('right', 0).applyOptions({
      mode: log ? PriceScaleMode.Logarithmic : PriceScaleMode.Normal,
    })
  }, [rows, log])

  useEffect(() => {
    if (chartRef.current) showSince(chartRef.current, rows, since)
  }, [rows, since])

  return (
    <div className="history-page">
      <header>
        <h2>{VIEWS[view].title}</h2>
        <span className="history-note">
          {VIEWS[view].note}, {HISTORY_TIMEFRAMES.find((t) => t.label === timeframe)!.name}
        </span>
        <div className="history-views" role="group" aria-label="Series">
          {(Object.keys(VIEWS) as View[]).map((key) => (
            <button key={key} type="button" aria-pressed={view === key} onClick={() => { setError(null); setView(key) }}>
              {VIEWS[key].label}
            </button>
          ))}
        </div>
        <div className="history-views" role="group" aria-label="Timeframe">
          {HISTORY_TIMEFRAMES.map(({ label }) => (
            <button key={label} type="button" aria-pressed={timeframe === label} onClick={() => setTimeframe(label)}>
              {label}
            </button>
          ))}
        </div>
        <div className="history-buttons">
          {RANGES.map((year) => (
            <button
              key={year ?? 'all'}
              type="button"
              aria-pressed={since === year}
              onClick={() => {
                setSince(year)
                // Clicking the pressed button again still returns to its range after a scroll.
                if (chartRef.current) showSince(chartRef.current, rows, year)
              }}
            >
              {year === null ? 'All' : `${year}+`}
            </button>
          ))}
          <button type="button" aria-pressed={log} onClick={() => setLog((on) => !on)}>
            Log
          </button>
          <button type="button" aria-pressed={showIpos} onClick={() => setShowIpos((on) => !on)}>
            IPOs
          </button>
        </div>
      </header>
      {error && <p className="history-error">{error}</p>}
      <div className="history-body">
        <div className="history-tools" role="toolbar" aria-label="Drawing tools" aria-orientation="vertical">
          {TOOLS.map(({ tool, icon, label }) => (
            <button
              key={tool}
              type="button"
              title={label}
              aria-label={label}
              aria-pressed={drawing.tool === tool}
              onClick={() => drawing.setTool(tool)}
            >
              {icon}
            </button>
          ))}
          <button
            type="button"
            title="Delete the selected line (Delete key)"
            aria-label="Delete the selected line"
            disabled={!drawing.hasSelection}
            onClick={drawing.remove}
          >
            🗑
          </button>
        </div>
        <div ref={container} className={`history-chart ${drawing.tool === 'cursor' ? '' : 'drawing'}`} />
      </div>
    </div>
  )
}
