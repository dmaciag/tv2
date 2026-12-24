import { readSteps } from './readSteps'
import { request } from './request'

const BASE_URL = '/api/ratio-match'

export interface RatioMatchStock {
  ticker: string
  label: string
}

export interface RatioPreset {
  numerators: string[]
  denominators: string[]
  timeframe: string
}

/** A historical pattern saved in the database. */
export interface SavedPattern extends RatioPreset {
  id: number
}

export interface RatioMatchOptions {
  presets: RatioPreset[]
  historical: RatioMatchStock[]
  numerators: RatioMatchStock[]
  denominators: RatioMatchStock[]
  max_basket: number
}

/** One current ratio against one historical ratio, at the bar sizes with the lowest mean error. */
export interface RatioMatchRow {
  preset: boolean
  mode: 'weekly' | 'daily' | 'five_swing' | 'four_phase' | 'six_zone'
  rejection_error: number | null
  target_start: number | null
  target: string
  target_numerator: string
  target_denominators: string[]
  target_weeks: number
  reference: string
  reference_numerator: string
  reference_denominators: string[]
  reference_weeks: number
  direction: 'BEAR' | 'BULL'
  mirrored: boolean
  /** Weeks per bar. */
  target_tf: number
  reference_tf: number
  /** A saved pattern's bar size, such as 8H or 3D. */
  reference_timeframe: string
  /** E: the mean of the four errors. A distance, not a percentage: lower is closer. */
  mean_error: number
  zone_scores?: number[]
  similarity_pct: number
  price_error: number
  macd_error: number
  level_error: number
  timing_error: number
  price_r: number
  macd_r: number
  price_pass: boolean
  strict_match: boolean
  complete_pairs: number
  end_target_tf: number | null
  end_reference_tf: number | null
  end_mean_error: number | null
  winner_changes: boolean
  /** The historical ratio's turn, Unix seconds. */
  pivot: number
  reversal: number | null
  target_lead: number
  reference_lead: number
}

export interface RatioMatchError {
  name: string
  message: string
}

export interface RatioMatchStep {
  done: number
  total: number
  references: number | null
  skipped: number
  rows: RatioMatchRow[]
  errors: RatioMatchError[]
}

export type EventKey = 'p' | 'i' | 'j' | 'm' | 'c' | 'l'

export interface PairSide {
  timeframe: string | null
  pause?: number | null
  children?: number[][]
  price_children?: number[][]
  swings: number[]
  price_pivots: number[]
  rejection: number | null
  name: string
  weeks: number
  mirrored: boolean
  times: number[]
  closes: number[]
  /** [open, high, low, close] of each bar, of the series drawn. */
  candles: [number, number, number, number][]
  /** What the events are found on: 1/R when mirrored. */
  measured: number[]
  macd: (number | null)[]
  signal: (number | null)[]
  events: Record<EventKey, number | null> | null
  reason: string
}

export interface PairChart {
  direction: 'BEAR' | 'BULL'
  current: PairSide
  historical: PairSide
  pivot: number
}

export const ratioMatchApi = {
  options: () => request<RatioMatchOptions>(`${BASE_URL}/options`),

  patterns: () => request<SavedPattern[]>(`${BASE_URL}/patterns`),

  addPattern: (pattern: RatioPreset) =>
    request<SavedPattern>(`${BASE_URL}/patterns`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(pattern),
    }),

  retimePattern: (id: number, timeframe: string) =>
    request<SavedPattern>(`${BASE_URL}/patterns/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ timeframe }),
    }),

  deletePattern: (id: number) => request<void>(`${BASE_URL}/patterns/${id}`, { method: 'DELETE' }),

  /** Has the API run the match, handing over its steps as they arrive. Resolves once every step has. */
  run: async (
    body: { historical: string[]; numerators: string[]; denominators: string[]; presets?: RatioPreset[]; target_timeframes?: string[] },
    signal: AbortSignal,
    onSteps: (steps: RatioMatchStep[]) => void,
  ) => {
    const res = await fetch(`${BASE_URL}/run`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal,
    })
    await readSteps(res, onSteps)
  },

  pair: (row: RatioMatchRow) =>
    request<PairChart>(`${BASE_URL}/pair`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        mode: row.mode,
        preset: row.preset,
        target_numerator: row.target_numerator,
        target_denominators: row.target_denominators,
        reference_numerator: row.reference_numerator,
        reference_denominators: row.reference_denominators,
        target_tf: row.target_tf,
        reference_tf: row.reference_tf,
        reference_timeframe: row.reference_timeframe || null,
      }),
    }),
}
