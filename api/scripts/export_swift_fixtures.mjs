// Golden test data for the Swift port of the UI transforms. Run from api/ after the Python script:
//   node scripts/export_swift_fixtures.mjs
// Node strips the TypeScript types itself (Node 22.18+ / 23.6+).
import { readFileSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { shiftCandles } from '../../ui/src/types/priceShift.ts'
import { mergeCandles } from '../../ui/src/types/synthetic.ts'

const api = join(dirname(fileURLToPath(import.meta.url)), '..')
const out = join(api, '..', 'mobile', 'TV2Core', 'Tests', 'TV2CoreTests', 'Fixtures')
const bars = (ticker, interval, last) =>
  JSON.parse(readFileSync(join(api, 'json_data', ticker, `${interval}.json`), 'utf8')).candles.slice(-last)

function write(name, data) {
  writeFileSync(join(out, `${name}.json`), JSON.stringify(data))
  console.log(name)
}

for (const [name, ticker, base, size] of [
  ['2d', 'TTD', '1d', 2],
  ['3wk', 'MSFT', '1wk', 3],
  ['2mo', 'TTD', '1mo', 2],
  ['6h', 'TTD', '1h', 6],
  ['8h', 'TTD', '4h', 2],
  ['6mo', 'TTD', '3mo', 2],
]) {
  const candles = bars(ticker, base, 300)
  write(`synthetic_${name}`, { base, size, candles, merged: mergeCandles(candles, base, size) })
}

const candles = bars('MSFT', '1wk', 200)
const cases = [
  { from: candles[40].time, to: candles[120].time, factor: 1.35, seed: 123456789 },
  { from: candles[10].time, to: candles[14].time, factor: 0.6, seed: 4294967295 },
]
write('price_shift', { candles, cases: cases.map((shift) => ({ ...shift, result: shiftCandles(candles, shift) })) })
