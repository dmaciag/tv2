import type { Candle } from './candle'
import { scaleCandles } from './zeroBase'

const SECONDS_PER_DAY = 86_400

function lastIndexBefore(candles: Candle[], time: number) {
  let i = candles.length - 1
  while (i >= 0 && candles[i].time >= time) i--
  return i
}

/**
 * The left series up to and including the join date, then the right series after it, rescaled so both
 * close at the same price on the join bar and there is no jump.
 */
export function joinSeries(
  left: Candle[],
  right: Candle[],
  date: string, // yyyy-mm-dd
  names: { left: string; right: string },
): { candles: Candle[]; joinTime: number } {
  const dayEnd = Date.parse(`${date}T00:00:00Z`) / 1000 + SECONDS_PER_DAY
  const l = lastIndexBefore(left, dayEnd)
  if (l < 0) throw new Error(`${names.left} has no bars on or before ${date}`)
  const joinTime = left[l].time
  // The right series is matched on the same bar, or the last one before it (weekend, holiday).
  const r = lastIndexBefore(right, joinTime + 1)
  if (r < 0) throw new Error(`${names.right} has no bars on or before ${date}`)
  const factor = left[l].close / right[r].close
  if (!Number.isFinite(factor) || factor <= 0) throw new Error(`Can't match the two prices on ${date}`)
  const after = right.filter((c) => c.time > joinTime)
  if (!after.length) throw new Error(`${names.right} has no bars after ${date}`)
  return { candles: [...left.slice(0, l + 1), ...scaleCandles(after, factor)], joinTime }
}
