import type { SavedViewInput } from '../api/savedViewApi'
import {
  INTERVAL_LABELS,
  INTRADAY_TIMEFRAMES,
  isSynthetic,
  SYNTHETIC_BY_VALUE,
  type ChartTimeframe,
} from '../types/candle'

export function timeframeLabel(tf: ChartTimeframe) {
  return isSynthetic(tf) ? `${SYNTHETIC_BY_VALUE[tf].label} -s` : INTERVAL_LABELS[tf]
}

export function hasClock(tf: ChartTimeframe) {
  return INTRADAY_TIMEFRAMES.has(isSynthetic(tf) ? SYNTHETIC_BY_VALUE[tf].base : tf)
}

export function formatTime(seconds: number, withClock: boolean) {
  return new Date(seconds * 1000).toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    ...(withClock && { hour: '2-digit', minute: '2-digit' }),
    timeZone: 'UTC',
  })
}

/** One line for a list: timeframe, ticker (both of a dual chart) and window. */
export function savedViewLabel(view: SavedViewInput) {
  const clock = hasClock(view.interval)
  const ticker = view.ticker2 ? `${view.ticker} → ${view.ticker2}` : view.ticker
  return `${timeframeLabel(view.interval)} · ${ticker} · ${formatTime(view.from, clock)} – ${formatTime(view.to, clock)}`
}

/** Whether either ticker of the view contains what was typed, ignoring case. */
export function matchesTicker(view: SavedViewInput, text: string) {
  const wanted = text.trim().toUpperCase()
  return [view.ticker, view.ticker2 ?? ''].some((ticker) => ticker.toUpperCase().includes(wanted))
}
