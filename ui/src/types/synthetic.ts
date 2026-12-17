import type { Candle, Timeframe } from './candle'

const SECONDS_PER_DAY = 86_400

function barDay(time: number) {
  return Math.round(time / SECONDS_PER_DAY)
}

function barMonth(time: number) {
  const date = new Date(barDay(time) * SECONDS_PER_DAY * 1000)
  return date.getUTCFullYear() * 12 + date.getUTCMonth()
}

/** One key per candle; neighbours with the same key are merged. Each group holds `size` bars of `base`. */
function groupKeys(candles: Candle[], base: Timeframe, size: number): (number | string)[] {
  switch (base) {
    case '1h':
    case '4h': {
      let day = ''
      let slot = 0
      return candles.map((c) => {
        const d = new Date(c.time * 1000).toISOString().slice(0, 10)
        slot = d === day ? slot + 1 : 0
        day = d
        return `${d}:${Math.floor(slot / size)}`
      })
    }
    case '1d':
      return candles.map((_, i) => Math.floor(i / size))
    case '1wk':
      return candles.map((c) => Math.floor((barDay(c.time) + 3) / (7 * size)))
    case '1mo':
      return candles.map((c) => Math.floor(barMonth(c.time) / size))
    case '3mo':
      return candles.map((c) => Math.floor(barMonth(c.time) / (3 * size)))
  }
}

export function mergeCandles(candles: Candle[], base: Timeframe, size: number): Candle[] {
  const keys = groupKeys(candles, base, size)
  const merged: Candle[] = []
  candles.forEach((c, i) => {
    const bar = merged[merged.length - 1]
    if (i > 0 && keys[i] === keys[i - 1]) {
      bar.high = Math.max(bar.high, c.high)
      bar.low = Math.min(bar.low, c.low)
      bar.close = c.close
      bar.adj_close = c.adj_close
      bar.volume += c.volume
    } else {
      merged.push({ ...c })
    }
  })
  return merged
}

/** Daily bars as weekly ones dated on their Monday, as the API does when it looks for shoes. */
export function mergeWeeks(candles: Candle[]): Candle[] {
  return mergeCandles(candles, '1wk', 1).map((c) => {
    const day = barDay(c.time)
    return { ...c, time: (day - ((day + 3) % 7)) * SECONDS_PER_DAY }
  })
}
