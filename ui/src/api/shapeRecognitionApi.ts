import { readSteps } from './readSteps'
import { request } from './request'

const BASE_URL = '/api/shape-recognition'

export interface RecognitionOptions {
  stocks: { ticker: string; label: string; name: string }[]
  shapes: { id: string; name: string; children: Record<'price' | 'macd', string[]> }[]
  timeframes: string[]
  max_basket: number
}

/** The stretch of one ratio on one timeframe most like a library shape. Times are Unix seconds; scores percents. */
export interface RecognitionRow {
  ratio: string
  timeframe: string
  /** Denoised: the example's higher timeframe. Granular: its lower one. */
  level: 'denoised' | 'granular'
  shape: string
  shape_name: string
  shape_timeframe: string
  /** Price × MACD × rough likeness. */
  similarity: number
  price: number
  macd: number
  rough: number
  child_price: number
  child_macd: number
  price_name: string
  macd_name: string
  price_children: string
  macd_children: string
  names_alike: number
  names_total: number
  macd_names_match: boolean
  start: number
  end: number
  price_splits: number[]
  macd_splits: number[]
  bars: number
  bars_ago: number
  /** "history": the first bar to the bottom before the boom. "whole": the whole chart, to today. */
  span: 'history' | 'whole'
  bottom: number | null
  boom: number | null
}

/** Whether one of a shape's own examples is found again under the global rules. */
export interface SelfCheck {
  shape: string
  ratio: string
  timeframe: string
  found: boolean
  overlap: number
  similarity: number | null
  message: string
}

export interface RecognitionError {
  name: string
  message: string
}

export interface RecognitionStep {
  done: number
  total: number
  below_count: number
  rows: RecognitionRow[]
  errors: RecognitionError[]
}

export const shapeRecognitionApi = {
  options: () => request<RecognitionOptions>(`${BASE_URL}/options`),
  selfCheck: () => request<SelfCheck[]>(`${BASE_URL}/self-check`),

  /** Has the API run the search, handing over its steps as they arrive. Resolves once every step has. */
  run: async (
    body: {
      numerators: string[]
      denominators: string[]
      timeframes: string[]
      shapes: string[]
      min_similarity: number
      historical: boolean
    },
    signal: AbortSignal,
    onSteps: (steps: RecognitionStep[]) => void,
  ) => {
    const res = await fetch(`${BASE_URL}/run`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal,
    })
    await readSteps(res, onSteps)
  },
}
