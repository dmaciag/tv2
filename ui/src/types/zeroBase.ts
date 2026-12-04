import type { Candle } from './candle'

/** Multiply every price by `factor` (volume is left alone). */
export function scaleCandles(candles: Candle[], factor: number): Candle[] {
  return candles.map((c) => ({
    ...c,
    open: c.open * factor,
    high: c.high * factor,
    low: c.low * factor,
    close: c.close * factor,
    adj_close: c.adj_close * factor,
  }))
}

/** The factor that turns the lowest low of these bars into 1; null if there is no positive low to base on. */
export function zeroBaseFactor(candles: Candle[]): number | null {
  const lowest = candles.reduce((min, c) => Math.min(min, c.low), Infinity)
  return Number.isFinite(lowest) && lowest > 0 ? 1 / lowest : null
}
