import type { ShoeTimeframe } from '../types/pattern'
import { readSteps } from './readSteps'
import { request } from './request'

const BASE_URL = '/api/shoe-scan'

/** One ratio on one timeframe. Times are Unix seconds. */
export interface ShoeRow {
  ratio: string
  timeframe: ShoeTimeframe
  has_shoe: boolean
  shoe_count: number
  latest_start: number
  latest_end: number
  latest_status: 'completed' | 'developing'
  latest_score: number
}

/** A row the user kept, as it was when saved. */
export interface SavedShoeRow extends ShoeRow {
  id: number
  saved_at: number
}

/** A ticker or ratio that had to be left out. */
export interface ShoeScanError {
  name: string
  message: string
}

export interface ShoeScanStep {
  done: number
  total: number
  /** Ratios so far, by timeframe, without a shoe. They are not sent as rows. */
  no_shoe_count: number
  rows: ShoeRow[]
  errors: ShoeScanError[]
}

export const shoeScanApi = {
  tickers: () => request<{ tickers: string[]; ratio_count: number; timeframe_count: number }>(`${BASE_URL}/tickers`),

  saved: () => request<SavedShoeRow[]>(`${BASE_URL}/saved`),

  /** Both give back everything saved. */
  save: (rows: ShoeRow[]) =>
    request<SavedShoeRow[]>(`${BASE_URL}/saved`, { method: 'POST', body: JSON.stringify({ rows }) }),
  removeSaved: (ids: number[]) =>
    request<SavedShoeRow[]>(`${BASE_URL}/saved/remove`, { method: 'POST', body: JSON.stringify({ ids }) }),

  /** Has the API run the scan, handing over its steps as they arrive. Resolves once every step has. */
  run: async (force: boolean, signal: AbortSignal, onSteps: (steps: ShoeScanStep[]) => void) => {
    const res = await fetch(`${BASE_URL}/run?${new URLSearchParams({ force: String(force) })}`, {
      method: 'POST',
      signal,
    })
    await readSteps(res, onSteps)
  },
}
