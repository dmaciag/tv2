import { request } from './request'

const BASE_URL = '/api/fib-levels'

export interface FibLevel {
  level: number
  color: string
}

export const fibApi = {
  get: () => request<{ levels: FibLevel[] }>(BASE_URL),
  save: (levels: FibLevel[]) =>
    request<{ levels: FibLevel[] }>(BASE_URL, { method: 'PUT', body: JSON.stringify({ levels }) }),
  /** An empty list is how the server is told to go back to its defaults. */
  reset: () => request<{ levels: FibLevel[] }>(BASE_URL, { method: 'PUT', body: JSON.stringify({ levels: [] }) }),
}
