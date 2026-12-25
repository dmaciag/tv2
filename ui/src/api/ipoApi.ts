import { request } from './request'

export interface Ipo {
  ticker: string
  company: string
  date: string
  precision: 'day' | 'month' | 'year'
  logo: string
}

export const ipoApi = {
  get: () => request<Ipo[]>('/api/ipos'),
}
