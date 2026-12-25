/** One bar of a TradingView export: column name to the text in that column, empty where there is no value. */
export type Row = Record<string, string>

export const HISTORY_TIMEFRAMES = [
  { label: '1W', name: 'weekly', weeks: 1 },
  { label: '2W', name: '2-week bars', weeks: 2 },
  { label: '3W', name: '3-week bars', weeks: 3 },
  { label: '4W', name: '4-week bars', weeks: 4 },
  { label: '1M', name: 'monthly', months: 1 },
  { label: '4M', name: '4-month bars', months: 4 },
  { label: '8M', name: '8-month bars', months: 8 },
] as const

export type HistoryTimeframe = (typeof HISTORY_TIMEFRAMES)[number]['label']

type Values = (number | null)[]

/** Which longer bar a week belongs to. Counted on the calendar, as early years have far fewer than 52 bars. */
function period(time: number, timeframe: (typeof HISTORY_TIMEFRAMES)[number]) {
  const monday = time + 86400 // FX weeks open on Sunday evening; a day later is in the week they trade
  if ('months' in timeframe) {
    const date = new Date(monday * 1000)
    return Math.floor((date.getUTCFullYear() * 12 + date.getUTCMonth()) / timeframe.months)
  }
  // 1 January 1970 was a Thursday, so three days on makes weeks start on Monday.
  return Math.floor(Math.floor((monday / 86400 + 3) / 7) / timeframe.weeks)
}

/** An average seeded with the plain mean of its first `length` values, as TradingView's are. */
function seeded(values: Values, length: number, alpha: number): Values {
  const out: Values = values.map(() => null)
  const first = values.findIndex((v) => v !== null)
  if (first < 0 || values.length - first < length) return out
  let average = 0
  for (let i = first; i < first + length; i++) average += values[i]! / length
  out[first + length - 1] = average
  for (let i = first + length; i < values.length; i++) {
    average += alpha * ((values[i] ?? average) - average)
    out[i] = average
  }
  return out
}

const ema = (values: Values, length: number) => seeded(values, length, 2 / (length + 1))
const rma = (values: Values, length: number) => seeded(values, length, 1 / length)

const combine = (a: Values, b: Values, f: (x: number, y: number) => number | null): Values =>
  a.map((x, i) => (x === null || b[i] === null ? null : f(x, b[i]!)))

/** MACD 12/26/9 and ADX/DMI 14/14, the same as api/app/indicators. */
export function indicators(high: number[], low: number[], close: number[]) {
  const macd = combine(ema(close, 12), ema(close, 26), (fast, slow) => fast - slow)

  const moves = high.map((h, i) => (i === 0 ? null : { up: h - high[i - 1], down: low[i - 1] - low[i] }))
  const plus = moves.map((m) => m && (m.up > m.down && m.up > 0 ? m.up : 0))
  const minus = moves.map((m) => m && (m.down > m.up && m.down > 0 ? m.down : 0))
  const range = high.map((h, i) =>
    i === 0 ? null : Math.max(h - low[i], Math.abs(h - close[i - 1]), Math.abs(low[i] - close[i - 1])),
  )
  const smoothed = rma(range, 14)
  const share = (move: number, total: number) => (total ? (100 * move) / total : null)
  const plusDi = combine(rma(plus, 14), smoothed, share)
  const minusDi = combine(rma(minus, 14), smoothed, share)
  const dx = combine(plusDi, minusDi, (p, m) => (100 * Math.abs(p - m)) / (p + m || 1))
  const adx = dx.map((_, i) => {
    const window = dx.slice(Math.max(0, i - 13), i + 1)
    return window.length === 14 && window.every((v) => v !== null)
      ? window.reduce((sum: number, v) => sum + v!, 0) / 14
      : null
  })

  return { MACD: macd, Signal: ema(macd, 9), 'DI+': plusDi, 'DI-': minusDi, ADX: adx }
}

/**
 * Weekly rows merged into longer bars, with MACD and ADX worked out again for them. EMA is the export's
 * 200-day average, which is the same on any timeframe, so each bar takes the value of its last week.
 */
export function scaleRows(weekly: Row[], label: HistoryTimeframe): Row[] {
  const timeframe = HISTORY_TIMEFRAMES.find((t) => t.label === label)!
  if (label === '1W') return weekly

  const groups: Row[][] = []
  let current: number | null = null
  for (const row of weekly) {
    const key = period(Number(row.time), timeframe)
    if (key !== current) groups.push([])
    current = key
    groups[groups.length - 1].push(row)
  }

  const high = groups.map((g) => Math.max(...g.map((r) => Number(r.high))))
  const low = groups.map((g) => Math.min(...g.map((r) => Number(r.low))))
  const close = groups.map((g) => Number(g[g.length - 1].close))
  const lines = Object.entries(indicators(high, low, close))

  return groups.map((g, i) => ({
    time: g[0].time,
    open: g[0].open,
    high: String(high[i]),
    low: String(low[i]),
    close: String(close[i]),
    EMA: g[g.length - 1].EMA,
    ...Object.fromEntries(lines.map(([name, values]) => [name, String(values[i] ?? '')])),
  }))
}
