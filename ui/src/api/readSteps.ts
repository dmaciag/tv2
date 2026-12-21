import { HttpError } from './request'

/** A long run sends many small steps; the page is updated with them together, this often. */
const UPDATE_MS = 250

/** Reads a scan's steps, one JSON object per line, as they arrive. Resolves once every step has. */
export async function readSteps<T extends { done: number; total: number }>(
  res: Response,
  onSteps: (steps: T[]) => void,
) {
  if (!res.ok || !res.body) throw new HttpError(res.status, `Request failed (${res.status})`)
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader()
  let rest = ''
  let last: T | undefined
  let waiting: T[] = []
  let updated = 0
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    const lines = (rest + value).split('\n')
    rest = lines.pop()!
    if (!lines.length) continue
    const steps = lines.map((line) => JSON.parse(line) as T)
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
}
