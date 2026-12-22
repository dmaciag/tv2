import type { ShoeRow } from '../api/shoeScanApi'
import { SHOE_TIMEFRAME_LABELS } from './pattern'

/** The tickers in a formula, without powers, brackets or operators. Ones being typed may be incomplete. */
export const tickersIn = (formula: string) =>
  formula
    .toUpperCase()
    .replace(/\^\s*[\d.]*/g, ' ')
    .split(/[^A-Z0-9.=-]+/)
    .filter(Boolean)

const allIn = (wanted: string[], tickers: string[]) => wanted.every((w) => tickers.some((t) => t.startsWith(w)))

/**
 * Whether a row has every ticker searched for, in any order. Before a slash they must be above the line and
 * after it below; without one they may be on either side. "1D" or "1W" limits the timeframe.
 */
export function shoeSearch(text: string): ((row: ShoeRow) => boolean) | null {
  const timeframes: string[] = []
  const rest = text.replace(/(^|\s)([123][dw])(?=\s|$)/gi, (_, space: string, timeframe: string) => {
    timeframes.push(timeframe.toUpperCase())
    return space
  })
  const slash = rest.indexOf('/')
  const above = tickersIn(slash < 0 ? rest : rest.slice(0, slash))
  const below = slash < 0 ? [] : tickersIn(rest.slice(slash + 1))
  if (!timeframes.length && !above.length && !below.length) return null

  return (row) => {
    if (timeframes.length && !timeframes.includes(SHOE_TIMEFRAME_LABELS[row.timeframe])) return false
    const [top, bottom] = row.ratio.split('/').map(tickersIn)
    return slash < 0 ? allIn(above, [...top, ...bottom]) : allIn(above, top) && allIn(below, bottom)
  }
}
