/** The only timeframes shoes are looked for on: bars of 1 to 3 days or weeks. */
export type ShoeTimeframe = '1d' | '2d' | '3d' | '1wk' | '2wk' | '3wk'

export const SHOE_TIMEFRAME_LABELS: Record<ShoeTimeframe, string> = {
  '1d': '1D',
  '2d': '2D',
  '3d': '3D',
  '1wk': '1W',
  '2wk': '2W',
  '3wk': '3W',
}
export const SHOE_TIMEFRAMES = Object.keys(SHOE_TIMEFRAME_LABELS) as ShoeTimeframe[]
export const DEFAULT_SHOE_TIMEFRAMES: ShoeTimeframe[] = ['1d', '1wk']

/** A reverse shoe is a forward one flipped across the vertical axis. */
export type ShoeDirection = 'forward' | 'reverse'
export const SHOE_DIRECTIONS: ShoeDirection[] = ['forward', 'reverse']

export const isShoeTimeframe = (timeframe: string): timeframe is ShoeTimeframe => timeframe in SHOE_TIMEFRAME_LABELS

export type PatternLabel = 'accepted' | 'rejected'

export interface PatternScores {
  overall: number
  climb: number
  top: number
  hold: number
  plateau: number
  smoothness: number
  di: number
  taper: number
  reference: number
}

/** An ADX "shoe". Times are Unix seconds. */
export interface Pattern {
  symbol: string
  timeframe: string
  direction?: ShoeDirection
  start: number
  end: number
  low: number
  high: number
  status: 'completed' | 'developing'
  detected_at: number
  completed_at: number | null
  scores: PatternScores
  primary_peak: number
  top_start: number
  top_end: number
  plateau_start: number
  plateau_end: number
  plateau_height: number
  plateau_duration: number
  plateau_to_top: number
  area_ratio: number
  crossovers: { time: number; kind: 'plus_above_minus' | 'minus_above_plus' }[]
  late_crossover: number | null
  secondary_peak: { time: number; value: number; rise: number } | null
  events: Record<string, number | null>
  features: Record<string, number>
  reasons: string[]
  lines: { time: number[]; adx: number[]; plus_di: number[]; minus_di: number[] }
  example_id: number | null
  label: PatternLabel | null
}

export type PatternConfig = Record<string, Record<string, number | boolean>>

export interface PatternSettingField {
  group: string
  key: string
  description: string
  type: 'number' | 'integer' | 'boolean'
  default: number | boolean
  minimum: number | null
  maximum: number | null
}

export interface PatternSettings {
  values: PatternConfig
  fields: PatternSettingField[]
}
