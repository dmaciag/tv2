import type { Candle, Timeframe } from './candle'
import { mergeCandles, mergeWeeks } from './synthetic'

/** A timeframe of the shoe chart: bars of `source`, merged in the browser unless `merge` is left out. */
export interface ChartOption {
  value: string
  label: string
  source: '1h' | '4h' | '1d'
  /** The nearest real timeframe, which decides how dates are written. */
  interval: Timeframe
  merge?: (candles: Candle[]) => Candle[]
}

const hours = (size: number): ChartOption => ({
  value: `${size}h`,
  label: `${size}H`,
  source: '1h',
  interval: '1h',
  merge: size === 1 ? undefined : (candles) => mergeCandles(candles, '1h', size),
})

const days = (size: number): ChartOption => ({
  value: `${size}d`,
  label: `${size}D`,
  source: '1d',
  interval: '1d',
  merge: size === 1 ? undefined : (candles) => mergeCandles(candles, '1d', size),
})

const weeks = (size: number): ChartOption => ({
  value: `${size}wk`,
  label: `${size}W`,
  source: '1d',
  interval: '1wk',
  merge: (candles) => (size === 1 ? mergeWeeks(candles) : mergeCandles(mergeWeeks(candles), '1wk', size)),
})

const months = (size: number): ChartOption => ({
  value: `${size}mo`,
  label: `${size}M`,
  source: '1d',
  interval: '1mo',
  merge: (candles) => mergeCandles(candles, '1mo', size),
})

export const CHART_OPTIONS: ChartOption[] = [
  ...[1, 2, 3].map(hours),
  { value: '4h', label: '4H', source: '4h', interval: '4h' },
  ...[1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map(days),
  ...[1, 2, 3, 4, 5].map(weeks),
  ...[1, 2, 3].map(months),
]
