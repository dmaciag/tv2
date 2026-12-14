import type { ChartTimeframe } from '../types/candle'
import { request } from './request'

export interface SavedViewInput {
  ticker: string
  interval: ChartTimeframe
  from: number
  to: number
  /** Dual chart: the second input and the yyyy-mm-dd join date; empty or absent otherwise. */
  ticker2?: string
  join_date?: string
}

export interface SavedView extends SavedViewInput {
  id: number
  position: number
  updated_at: string
}

const BASE_URL = '/api/saved-views'

export const savedViewApi = {
  list: () => request<SavedView[]>(BASE_URL),
  save: (view: SavedViewInput) =>
    request<SavedView>(BASE_URL, { method: 'PUT', body: JSON.stringify(view) }),
  reorder: (ids: number[]) =>
    request<SavedView[]>(`${BASE_URL}/order`, { method: 'PUT', body: JSON.stringify({ ids }) }),
  /** Which saved view each panel opens with, by panel id. */
  defaults: () => request<Record<string, number>>(`${BASE_URL}/defaults`),
  setDefault: (panel: string, viewId: number | null) =>
    request<Record<string, number>>(`${BASE_URL}/defaults/${panel}`, {
      method: 'PUT',
      body: JSON.stringify({ view_id: viewId }),
    }),
  remove: (id: number) => request<void>(`${BASE_URL}/${id}`, { method: 'DELETE' }),
}
