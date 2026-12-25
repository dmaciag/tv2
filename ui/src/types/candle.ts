export interface Candle {
  time: number
  open: number
  high: number
  low: number
  close: number
  adj_close: number
  volume: number
}

export const TIMEFRAMES = [
  { label: '1H', value: '1h' },
  { label: '4H', value: '4h' },
  { label: '1D', value: '1d' },
  { label: '1W', value: '1wk' },
  { label: '1M', value: '1mo' },
  { label: '3M', value: '3mo' },
] as const

export const INTRADAY_TIMEFRAMES: ReadonlySet<string> = new Set(['15m', '30m', '1h', '2h', '3h', '4h', '6h', '12h'])

export type Timeframe = (typeof TIMEFRAMES)[number]['value']

/**
 * Timeframes calculated in the browser: `size` bars of `base` merged into one. `column` is the real timeframe
 * the button sits above, and `row` how far above it (6H is built from 1H bars but sits above 4H). `next` puts it
 * in the first or second extra column after that one, with `row` counted from the bottom row (0).
 */
export const SYNTHETIC_TIMEFRAMES = [
  { label: '2H', value: '2h', base: '1h', size: 2, column: '1h', row: 1 },
  { label: '3H', value: '3h', base: '1h', size: 3, column: '1h', row: 2 },
  { label: '6H', value: '6h', base: '1h', size: 6, column: '4h', row: 2 },
  { label: '8H', value: '8h', base: '4h', size: 2, column: '4h', row: 1 },
  { label: '2D', value: '2d', base: '1d', size: 2, column: '1d', row: 1 },
  { label: '3D', value: '3d', base: '1d', size: 3, column: '1d', row: 2 },
  { label: '4D', value: '4d', base: '1d', size: 4, column: '1d', row: 0, next: 1 },
  { label: '5D', value: '5d', base: '1d', size: 5, column: '1d', row: 1, next: 1 },
  { label: '6D', value: '6d', base: '1d', size: 6, column: '1d', row: 2, next: 1 },
  { label: '7D', value: '7d', base: '1d', size: 7, column: '1d', row: 0, next: 2 },
  { label: '8D', value: '8d', base: '1d', size: 8, column: '1d', row: 1, next: 2 },
  { label: '9D', value: '9d', base: '1d', size: 9, column: '1d', row: 2, next: 2 },
  { label: '2W', value: '2wk', base: '1wk', size: 2, column: '1wk', row: 1 },
  { label: '3W', value: '3wk', base: '1wk', size: 3, column: '1wk', row: 2 },
  { label: '4W', value: '4wk', base: '1wk', size: 4, column: '1wk', row: 0, next: 1 },
  { label: '5W', value: '5wk', base: '1wk', size: 5, column: '1wk', row: 1, next: 1 },
  { label: '6W', value: '6wk', base: '1wk', size: 6, column: '1wk', row: 2, next: 1 },
  { label: '2M', value: '2mo', base: '1mo', size: 2, column: '1mo', row: 1 },
  { label: '6M', value: '6mo', base: '3mo', size: 2, column: '3mo', row: 1 },
] as const satisfies readonly {
  label: string
  value: string
  base: Timeframe
  size: number
  column: Timeframe
  row: 0 | 1 | 2
  next?: 1 | 2
}[]

export type SyntheticTimeframe = (typeof SYNTHETIC_TIMEFRAMES)[number]['value']

export type ChartTimeframe = Timeframe | SyntheticTimeframe

export const SYNTHETIC_BY_VALUE = Object.fromEntries(
  SYNTHETIC_TIMEFRAMES.map((tf) => [tf.value, tf]),
) as Record<SyntheticTimeframe, (typeof SYNTHETIC_TIMEFRAMES)[number]>

export function isSynthetic(tf: ChartTimeframe): tf is SyntheticTimeframe {
  return tf in SYNTHETIC_BY_VALUE
}

export const INTERVAL_LABELS = Object.fromEntries(
  TIMEFRAMES.map((tf) => [tf.value, tf.label]),
) as Record<Timeframe, string>

/** What each timeframe can be exploded into, largest first. Timeframes not listed can't be exploded. */
export const EXPLODE_TARGETS = {
  '4h': ['2h', '1h', '30m'],
  '1d': ['12h', '6h', '4h', '3h', '2h', '1h', '30m', '15m'],
  '1wk': ['3d', '2d', '1d'],
} as const

export type ExplodeTarget = (typeof EXPLODE_TARGETS)[keyof typeof EXPLODE_TARGETS][number]

export const EXPLODE_LABELS: Record<ExplodeTarget, string> = {
  '15m': '15m',
  '30m': '30m',
  '1h': '1H',
  '2h': '2H',
  '3h': '3H',
  '4h': '4H',
  '6h': '6H',
  '12h': '12H',
  '1d': '1D',
  '2d': '2D',
  '3d': '3D',
}

export interface IndicatorLine {
  key: string
  label: string
  values: { time: number; value: number }[]
}

export interface IndicatorResult {
  id: string
  name: string
  params: Record<string, number>
  lines: IndicatorLine[]
}

export interface ChartData {
  ticker: string
  interval: Timeframe
  source: 'cache' | 'yfinance' | 'computed'
  fetched_at: string
  candles: Candle[]
  indicators: IndicatorResult[]
}

export interface ExplodeScenario {
  id: string
  name: string
  description: string
  candles: Candle[]
  indicators: IndicatorResult[]
  max_ohlc_error: number
}

export const VARIATIONS = [
  {
    value: 'realistic',
    label: 'Realistic',
    hint: 'Candles paced like real bars; the lower-timeframe MACDs stay fairly close',
  },
  {
    value: 'strong',
    label: 'Strong',
    hint: 'MACDs about 3x further apart; extremes come early and price holds one side, so candles step',
  },
  {
    value: 'maximum',
    label: 'Maximum',
    hint: 'MACDs as far apart as the bars allow; the first lower bar sets the whole range (clearly synthetic)',
  },
] as const

export type Variation = (typeof VARIATIONS)[number]['value']

export interface ExplodeResult {
  ticker: string
  interval: Timeframe
  sub_interval: ExplodeTarget
  market: 'stock' | 'crypto' | 'fx'
  from_time: number
  to_time: number
  parent_bars: number
  variation: Variation
  scenarios: ExplodeScenario[]
}
