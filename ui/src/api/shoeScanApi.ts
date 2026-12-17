import type { ShoeTimeframe } from '../types/pattern'
import { HttpError, request } from './request'

const BASE_URL = '/api/shoe-scan'

/** A long run sends many small steps; the page is updated with them together, this often. */
const UPDATE_MS = 250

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
    if (!res.ok || !res.body) throw new HttpError(res.status, `Request failed (${res.status})`)
    const reader = res.body.pipeThrough(new TextDecoderStream()).getReader()
    let rest = ''
    let last: ShoeScanStep | undefined
    let waiting: ShoeScanStep[] = []
    let updated = 0
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      const lines = (rest + value).split('\n')
      rest = lines.pop()!
      if (!lines.length) continue
      const steps = lines.map((line) => JSON.parse(line) as ShoeScanStep)
      last = steps[steps.length - 1]
      waiting.push(...steps)
      if (Date.now() - updated < UPDATE_MS) continue
      onSteps(waiting)
      waiting = []
      updated = Date.now()
    }
    if (waiting.length) onSteps(waiting)
    // The status was sent before the work began, so a failure part way shows only as missing steps.
    if (!last || last.done < last.total) throw new Error('The scan stopped before it finished')
  },
}
