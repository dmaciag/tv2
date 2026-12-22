import type { Candle } from '../types/candle'
import type { Pattern, PatternConfig, PatternLabel, PatternSettings, ShoeDirection } from '../types/pattern'
import { request } from './request'

const BASE_URL = '/api/patterns'

export const patternApi = {
  scan: (symbol: string, timeframe: string, candles: Candle[], direction: ShoeDirection = 'forward') =>
    request<{ patterns: Pattern[] }>(`${BASE_URL}/scan`, {
      method: 'POST',
      body: JSON.stringify({ symbol, timeframe, candles, direction }),
    }),
  getSettings: () => request<PatternSettings>(`${BASE_URL}/config`),
  saveSettings: (config: PatternConfig) =>
    request<PatternSettings>(`${BASE_URL}/config`, { method: 'PUT', body: JSON.stringify(config) }),
  judge: (pattern: Pattern, label: PatternLabel) =>
    request<{ id: number; label: PatternLabel }>(`${BASE_URL}/examples`, {
      method: 'POST',
      body: JSON.stringify({ label, pattern }),
    }),
  forget: (exampleId: number) => request<void>(`${BASE_URL}/examples/${exampleId}`, { method: 'DELETE' }),
}
