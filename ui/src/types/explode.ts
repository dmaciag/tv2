import { explodeApi } from '../api/explodeApi'
import {
  EXPLODE_TARGETS,
  type Candle,
  type ChartTimeframe,
  type ExplodeTarget,
  type IndicatorResult,
  type Timeframe,
  type Variation,
} from './candle'

/** The four ways the API can build the lower-timeframe bars (ids match the API). */
export const SCENARIOS = [
  { id: 'momentum_chasing', name: 'Momentum chasing', hint: 'Each bar leans the way the lower-timeframe MACD histogram points' },
  { id: 'trend_riding', name: 'Trend riding', hint: 'Each bar leans the way the lower-timeframe MACD line points' },
  { id: 'momentum_fading', name: 'Momentum fading', hint: 'Each bar leans against the lower-timeframe MACD histogram' },
  { id: 'contrarian', name: 'Contrarian', hint: 'Each bar leans opposite to the lower-timeframe MACD line' },
] as const

export type ScenarioId = (typeof SCENARIOS)[number]['id']

/** The timeframes a chart can be exploded into; empty when it can't be. */
export function explodeTargets(timeframe: ChartTimeframe): readonly ExplodeTarget[] {
  return timeframe in EXPLODE_TARGETS ? EXPLODE_TARGETS[timeframe as keyof typeof EXPLODE_TARGETS] : []
}

interface Request {
  symbol: string
  interval: Timeframe
  candles: Candle[]
  from: number
  to: number
  into: ExplodeTarget
  scenario: ScenarioId
  variation: Variation
}

/** Explode the bars between `from` and `to` straight down to `into`. */
export async function explodeDown(request: Request): Promise<{ candles: Candle[]; indicators: IndicatorResult[] }> {
  const result = await explodeApi.explodeCandles({
    symbol: request.symbol,
    interval: request.interval,
    into: request.into,
    candles: request.candles,
    from_time: Math.floor(request.from),
    to_time: Math.ceil(request.to),
    scenarios: [request.scenario],
    variation: request.variation,
  })
  const { candles, indicators } = result.scenarios[0]
  return { candles, indicators }
}
