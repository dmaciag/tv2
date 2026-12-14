import type { Candle } from './candle'

// The chart positions things by bar index, which means something else on every timeframe. These turn a
// fractional index into a moment and back, so a window's edges can be carried from one set of bars to another.
// Bar `i` covers indices i - 0.5 to i + 0.5, and the time from its own stamp to the next bar's.

/** Typical bar length at one end of the series, for the empty space beyond it. */
function barSeconds(candles: Candle[], end: 'first' | 'last') {
  const count = Math.min(candles.length - 1, 20)
  if (count < 1) return 86_400
  const from = end === 'first' ? 0 : candles.length - 1 - count
  return (candles[from + count].time - candles[from].time) / count
}

export function timeAtIndex(candles: Candle[], index: number): number {
  const last = candles.length - 1
  const u = index + 0.5
  if (u < 0) return candles[0].time + u * barSeconds(candles, 'first')
  const i = Math.floor(u)
  if (i >= last) return candles[last].time + (u - last) * barSeconds(candles, 'last')
  return candles[i].time + (u - i) * (candles[i + 1].time - candles[i].time)
}

export function indexAtTime(candles: Candle[], time: number): number {
  const last = candles.length - 1
  if (time < candles[0].time) return (time - candles[0].time) / barSeconds(candles, 'first') - 0.5
  if (time >= candles[last].time) return last + (time - candles[last].time) / barSeconds(candles, 'last') - 0.5
  let lo = 0
  let hi = last
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1
    if (candles[mid].time <= time) lo = mid
    else hi = mid
  }
  return lo + (time - candles[lo].time) / (candles[hi].time - candles[lo].time) - 0.5
}
