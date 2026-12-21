import type { Candle, IndicatorResult } from '../types/candle'
import { readSteps } from './readSteps'
import { request } from './request'

const BASE_URL = '/api/shape-scan'

export const SHAPE_TIMEFRAMES = [
  { value: '1d', label: '1D' },
  { value: '2d', label: '2D' },
  { value: '3d', label: '3D' },
  { value: '1wk', label: '1W' },
  { value: '2wk', label: '2W' },
] as const

export type ShapeTimeframe = (typeof SHAPE_TIMEFRAMES)[number]['value']

/** What an opened chart can be put on. */
export const CHART_TIMEFRAMES = [
  ...[1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((n) => ({ value: `${n}d`, label: `${n}D` })),
  ...[1, 2, 3, 4].map((n) => ({ value: `${n}wk`, label: `${n}W` })),
]

export const timeframeLabel = (value: string) => CHART_TIMEFRAMES.find((t) => t.value === value)?.label ?? value

/** The possible reversal one ratio shows on one timeframe. Times are Unix seconds, and scores 0 to 100. */
export interface ShapeRow {
  ratio: string
  timeframe: ShapeTimeframe
  /** Confirmed: +DI crossed above -DI and stayed there. Forming: it is close, but has yet to. */
  status: 'confirmed' | 'forming'
  /** How good a bottom it looks. Not a chance of going up. */
  rating: number
  word: string
  score: number
  price_score: number
  macd_score: number
  adx_score: number
  /** To the closest labeled screenshot, the like_ one. */
  likeness: number
  /** Whether the closest labeled chart is alike at all, and not only the least unlike. Missing in older saved runs. */
  similar?: boolean
  price_likeness: number
  macd_likeness: number
  adx_likeness: number
  /** What sets each panel apart from the screenshot's. Empty in runs saved before there were any. */
  price_why: string
  macd_why: string
  adx_why: string
  like_title: string
  like_timeframe: string
  like_image: string
  price_shape: string
  macd_shape: string
  adx_shape: string
  start: number
  top: number
  low: number
  end: number
  bars: number
  bars_ago: number
  change_since: number
}

export interface ShapeScanStep {
  done: number
  total: number
  low_count: number
  rows: ShapeRow[]
  errors: { name: string; message: string }[]
}

export interface ShapeStock {
  ticker: string
  label: string
  name: string
  unavailable: string | null
}

export interface ShapeOptions {
  stocks: ShapeStock[]
  max_tickers: number
  max_basket: number
  timeframe_count: number
  /** How often price was higher `after` bars on from past patterns, and from any bar, in percent. */
  record: { after: number; ratings: { word: string; count: number; up: number; usual: number }[] } | null
}

export interface ShapeRunSummary {
  id: number
  name: string
  tickers: string[]
  searched: number
  found: number
  best: number
  saved_at: number
}

export interface ShapeBox {
  panel: 'price' | 'macd' | 'adx'
  /** "1" is the yellow box of its panel, and the rest are its children. */
  name: string
  start: number
  end: number
  low: number
  high: number
  shape: string
}

export interface ShapeLeg {
  piece: string
  number: number
  start: number
  end: number
  from_value: number
  to_value: number
  fit: number
}

/** The yellow boxes from the top on, squeezed to one size, as they are when two charts are compared. */
export interface ShapeOutline {
  price: number[]
  macd: number[]
  adx: number[]
  /** How far -DI is above +DI. */
  lead: number[]
}

/** One of two charts beside each other. Without a pattern to draw it has no boxes, and `note` says why. */
export interface ShapeSide {
  title: string
  timeframe: string
  /** The screenshot itself, with the boxes drawn by hand. */
  labeled: boolean
  note: string
  start: number | null
  end: number | null
  /** From top to end: how much detail the pattern is drawn in. */
  bars: number | null
  /** How well it keeps the rules, or null where they can't be applied. */
  score: number | null
  candles: Candle[]
  indicators: IndicatorResult[]
  boxes: ShapeBox[]
  legs: ShapeLeg[]
  outline: ShapeOutline | null
}

export interface ShapePanel {
  panel: ShapeBox['panel']
  score: number | null
  likeness: number | null
  why: string
}

export interface ShapeComparison {
  left: ShapeSide
  right: ShapeSide
  status: ShapeRow['status'] | null
  rating: number | null
  word: string | null
  likeness: number | null
  similar: boolean
  /** The timeframe that gives the left chart about as many bars as the right one. */
  same_detail: string | null
  panels: ShapePanel[]
}

export const shapeScanApi = {
  options: () => request<ShapeOptions>(`${BASE_URL}/options`),

  run: async (tickers: string[], minRating: number, signal: AbortSignal, onSteps: (steps: ShapeScanStep[]) => void) => {
    const res = await fetch(`${BASE_URL}/run`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ tickers, min_rating: minRating }),
      signal,
    })
    await readSteps(res, onSteps)
  },

  /** `right` is null for the labeled screenshot itself. */
  compare: (row: ShapeRow, left: string, right: string | null) =>
    request<ShapeComparison>(
      `${BASE_URL}/compare?${new URLSearchParams({
        ratio: row.ratio,
        timeframe: row.timeframe,
        top: String(row.top),
        end: String(row.end),
        image: row.like_image,
        left,
        ...(right && { right }),
      })}`,
    ),
  exampleUrl: (image: string) => `${BASE_URL}/examples/${encodeURIComponent(image)}`,

  saved: () => request<ShapeRunSummary[]>(`${BASE_URL}/saved`),
  openSaved: (id: number) => request<ShapeRunSummary & { rows: ShapeRow[] }>(`${BASE_URL}/saved/${id}`),
  /** Both give back every saved run. */
  save: (run: { name: string; tickers: string[]; searched: number; rows: ShapeRow[] }) =>
    request<ShapeRunSummary[]>(`${BASE_URL}/saved`, { method: 'POST', body: JSON.stringify(run) }),
  removeSaved: (id: number) => request<ShapeRunSummary[]>(`${BASE_URL}/saved/${id}`, { method: 'DELETE' }),
}
