import { request } from './request'

const BASE_URL = '/api/chart-matching'

/** One open chart, all lines on the chart's bar times. Only the bars from start to end are matched. */
export interface MatchChart {
  id: string
  label: string
  times: number[]
  close: number[]
  high: number[]
  low: number[]
  macd: (number | null)[]
  adx: (number | null)[]
  plus_di: (number | null)[]
  minus_di: (number | null)[]
  start: number | null
  end: number | null
}

export interface MatchBox {
  start: number
  end: number
  low: number
  high: number
  label: string
  color: string
  dashed: boolean
}

export interface ChartBoxes {
  price: MatchBox[]
  macd: MatchBox[]
  adx: MatchBox[]
}

export interface MatchGroup {
  letter: string
  color: string
  kind: 'price' | 'macd' | 'adx' | 'di'
  legs: string[]
  similarity: number
  members: { chart: string; start: number; end: number; children: number[]; child_names: string[] }[]
  missing: string[]
  closest: string
  weakest: string
  explanation: string
}

export interface MatchResult {
  groups: MatchGroup[]
  charts: Record<string, ChartBoxes>
}

export const chartMatchingApi = {
  match: (charts: MatchChart[], signal?: AbortSignal) =>
    request<MatchResult>(BASE_URL, { method: 'POST', body: JSON.stringify({ charts }), signal }),
}
