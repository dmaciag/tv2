import type { Candle } from './candle'

const DAY = 86_400
/** Recent bars that say how the series is spaced: which weekdays trade, and at what times of day. */
const SAMPLE = 200

const weekday = (time: number) => new Date(time * 1000).getUTCDay()

/**
 * Times for the empty space after the last bar, so the time axis and crosshair have dates there. They
 * follow the recent bars' weekdays and hours; holidays are not known, so those dates are counted too.
 */
export function futureTimes(candles: Candle[], count: number): number[] {
  if (candles.length < 2) return []
  const recent = candles.slice(-SAMPLE).map((c) => c.time)
  const last = recent[recent.length - 1]
  const gaps = recent.slice(1).map((t, i) => t - recent[i]).sort((a, b) => a - b)
  const step = gaps[gaps.length >> 1]
  const times: number[] = []

  if (step >= 28 * DAY) {
    const months = Math.max(1, Math.round(step / (30.44 * DAY)))
    const from = new Date(last * 1000)
    for (let i = 1; i <= count; i++) {
      const next = new Date(from)
      next.setUTCMonth(from.getUTCMonth() + i * months)
      times.push(next.getTime() / 1000)
    }
    return times
  }

  const days = new Set(recent.map(weekday))
  if (step < DAY) {
    const clocks = [...new Set(recent.map((t) => t % DAY))].sort((a, b) => a - b)
    for (let day = last - (last % DAY); times.length < count; day += DAY) {
      if (!days.has(weekday(day))) continue
      for (const clock of clocks) {
        if (day + clock > last && times.length < count) times.push(day + clock)
      }
    }
    return times
  }

  // Daily bars skip the days that never trade; 2D, weekly and the like keep an even spacing.
  const daily = step < 2 * DAY
  for (let time = last + step; times.length < count; time += step) {
    if (!daily || days.has(weekday(time))) times.push(time)
  }
  return times
}
