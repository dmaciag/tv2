import { useEffect, useState } from 'react'
import { ratioMatchApi, type PairChart, type PairSide, type RatioMatchRow } from '../api/ratioMatchApi'
import { Modal } from './Modal'
import './RatioPairModal.css'

// The three windows of the spec: 1 first decline, 2 bounce and deeper decline, 3 recovery into the price low.
const WINDOWS = [
  { from: 'p', to: 'i', color: '#b392f0', label: 'First decline' },
  { from: 'i', to: 'm', color: '#ff6b81', label: 'Bounce and deeper decline' },
  { from: 'm', to: 'l', color: '#4fd1b5', label: 'Recovery into the price low' },
] as const
const ZONES = ['Opening', 'Ascent', 'Decline', 'Rebound', 'Hold', 'Selloff']
const ZONE_COLORS = ['#bf99ff', '#55cee2', '#ff818f', '#52dbbc', '#ffcb61', '#ff465c']
const PHASES = ['Rise', 'Momentum loss', 'Bounce and range', 'Final decline']
const PHASE_COLORS = ['#4fe2ae', '#ffae72', '#e7d268', '#ff6579']
const MACD_COLOR = '#58a6ff'
const SIGNAL_COLOR = '#f5a623'

const W = 560
const PRICE_H = 210
const MACD_H = 190
const GAP = 14
const PAD = { left: 8, right: 56, top: 8, bottom: 22 }

const day = (seconds: number) =>
  new Date(seconds * 1000).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC' })
const month = (seconds: number) =>
  new Date(seconds * 1000).toLocaleDateString(undefined, { year: '2-digit', month: 'short', timeZone: 'UTC' })
const fmt = (v: number) => (Math.abs(v) >= 100 ? v.toFixed(0) : Math.abs(v) >= 1 ? v.toFixed(2) : v.toPrecision(3))

function line(values: (number | null)[], x: (i: number) => number, y: (v: number) => number) {
  let d = ''
  let pen = false
  values.forEach((v, i) => {
    if (v == null || !Number.isFinite(v)) {
      pen = false
      return
    }
    d += `${pen ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`
    pen = true
  })
  return d
}

const UP = '#26a69a'
const DOWN = '#ef5350'

/** One candle per bar: a wick from low to high, a body from open to close, green if it closed up. */
function Candles({ candles, x, y, spacing }: {
  candles: [number, number, number, number][]
  x: (i: number) => number
  y: (v: number) => number
  spacing: number
}) {
  const body = Math.max(1, Math.min(12, spacing * 0.7))
  return (
    <g className="pair-candles">
      {candles.map(([open, high, low, close], i) => {
        const color = close >= open ? UP : DOWN
        const top = y(Math.max(open, close))
        const bottom = y(Math.min(open, close))
        return (
          <g key={i} stroke={color} fill={color}>
            <line x1={x(i)} x2={x(i)} y1={y(high)} y2={y(low)} strokeWidth={1} />
            <rect x={x(i) - body / 2} y={top} width={body} height={Math.max(1, bottom - top)} strokeWidth={0} />
          </g>
        )
      })}
    </g>
  )
}

function SideChart({ side }: { side: PairSide }) {
  const n = side.measured.length
  const e = side.events
  const six = side.swings.length === 7
  const four = side.swings.length === 5 && side.price_pivots.length === 2
  const inner = W - PAD.left - PAD.right
  const x = (i: number) => PAD.left + (n > 1 ? (i / (n - 1)) * inner : 0)

  // Log price on top, of the series the events are found on.
  const logs = side.measured.map(Math.log)
  const candles = side.candles?.length === n ? side.candles : null
  const lo = Math.min(...logs, ...(candles ?? []).map((c) => Math.log(c[2])))
  const hi = Math.max(...logs, ...(candles ?? []).map((c) => Math.log(c[1])))
  const priceTop = PAD.top
  const yPrice = (v: number) => priceTop + (1 - (Math.log(v) - lo) / (hi - lo || 1)) * (PRICE_H - 8) + 4
  const priceTicks = [0, 0.5, 1].map((f) => Math.exp(lo + f * (hi - lo)))

  // MACD below, with its signal and the zero line.
  const macdTop = PAD.top + PRICE_H + GAP
  const finite = [...side.macd, ...side.signal].filter((v): v is number => v != null)
  const mLo = Math.min(0, ...finite)
  const mHi = Math.max(0, ...finite)
  const yMacd = (v: number) => macdTop + (1 - (v - mLo) / (mHi - mLo || 1)) * (MACD_H - 8) + 4
  const height = macdTop + MACD_H + PAD.bottom
  const at = (k: 'p' | 'i' | 'j' | 'm' | 'c' | 'l') => (e ? e[k] : null)
  const ticks = n > 1 ? [0, Math.round((n - 1) / 3), Math.round((2 * (n - 1)) / 3), n - 1] : [0]

  const m = side.macd
  const p = at('p')
  const i = at('i')
  const j = at('j')
  const mm = at('m')
  const rebound = p != null && i != null && j != null ? (m[j]! - m[i]!) / (m[p]! - m[i]!) : null
  const deeper = p != null && i != null && mm != null ? (m[i]! - m[mm]!) / (m[p]! - m[i]!) : null

  return (
    <figure className="pair-side">
      <figcaption>
        <strong>{side.name}</strong>
        <span className="pair-tf">{side.timeframe ?? `${side.weeks}W`}</span>
        <span>
          {n} bars · {day(side.times[0])} – {day(side.times[n - 1])}
          {side.mirrored && ' · shown as 1/R'}
        </span>
      </figcaption>
      <svg viewBox={`0 0 ${W} ${height}`} role="img" aria-label={`${side.name} ${side.timeframe ?? side.weeks + 'W'} price and MACD`}>
        {side.swings.slice(1).map((end, k) => {
          const start = side.swings[k]
          const color = six ? ZONE_COLORS[k] : four ? PHASE_COLORS[k] : k % 2 === 0 ? '#ff7584' : '#52dbbc'
          return <g key={k}>
            {(four || six) && <rect x={x(start)} y={priceTop} width={x(end)-x(start)} height={PRICE_H} fill={color} opacity={0.11} />}
            <rect x={x(start)} y={macdTop} width={x(end)-x(start)} height={MACD_H} fill={color} opacity={0.11} />
            <text x={(x(start)+x(end))/2} y={macdTop+14} fill={color} textAnchor="middle">{six ? k-1 : k+1}</text>
          </g>
        })}
        {e &&
          WINDOWS.map((w, k) => {
            const a = e[w.from]
            const b = e[w.to]
            if (a == null || b == null) return null
            return (
              <g key={w.label}>
                {[priceTop, macdTop].map((top, panel) => (
                  <rect
                    key={panel}
                    x={x(a)}
                    y={top}
                    width={Math.max(1, x(b) - x(a))}
                    height={panel ? MACD_H : PRICE_H}
                    fill={w.color}
                    opacity={0.13}
                  />
                ))}
                <line x1={x(a)} x2={x(a)} y1={priceTop} y2={macdTop + MACD_H} stroke={w.color} strokeDasharray="4 3" />
                <text x={(x(a) + x(b)) / 2} y={macdTop + 14} fill={w.color} textAnchor="middle" className="pair-window">
                  {k + 1}
                </text>
              </g>
            )
          })}
        <rect x={PAD.left} y={priceTop} width={inner} height={PRICE_H} className="pair-frame" />
        <rect x={PAD.left} y={macdTop} width={inner} height={MACD_H} className="pair-frame" />

        {candles ? (
          <Candles candles={candles} x={x} y={yPrice} spacing={n > 1 ? inner / (n - 1) : inner} />
        ) : (
          <path d={line(side.measured, x, yPrice)} className="pair-price" />
        )}
        {side.price_pivots.length === 6 && [0, side.price_pivots[0], side.price_pivots[1], side.price_pivots[4]].map((start, k) => {
          const end = side.price_pivots[[0,1,4,5][k]]
          if (end <= start) return null
          const values = logs.slice(start, end+1)
          const mid = (end-start)/2
          const mean = values.reduce((a, b) => a+b, 0) / values.length
          const slope = values.reduce((a, b, i) => a+(i-mid)*(b-mean), 0) /
            values.reduce((a, _, i) => a+(i-mid)**2, 0)
          return <line key={k} x1={x(start)} x2={x(end)} y1={yPrice(Math.exp(mean-mid*slope))}
            y2={yPrice(Math.exp(mean+mid*slope))} stroke={['#52dbbc','#ff7584','#ffb556','#ff7584'][k]} strokeWidth={2.5} />
        })}
        {priceTicks.map((v) => (
          <text key={v} x={W - PAD.right + 4} y={yPrice(v) + 4} className="pair-axis">
            {fmt(v)}
          </text>
        ))}
        {at('l') != null && <circle cx={x(at('l')!)} cy={yPrice(side.measured[at('l')!])} r={4.5} className="pair-low" />}

        <line x1={PAD.left} x2={PAD.left + inner} y1={yMacd(0)} y2={yMacd(0)} className="pair-zero" />
        <path d={line(side.signal, x, yMacd)} stroke={SIGNAL_COLOR} className="pair-macd" />
        <path d={line(side.macd, x, yMacd)} stroke={MACD_COLOR} className="pair-macd" />
        {six && <>
          <line x1={x(side.swings[2])} x2={x(side.swings[3])}
            y1={yPrice(side.measured[side.swings[2]])} y2={yPrice(side.measured[side.swings[3]])}
            stroke="#ffadbd" strokeDasharray="4 3" />
          {side.price_children?.map((points, k) => <g key={k}>
            <polyline points={points.map(t => [x(t), yPrice(side.measured[t])].join(',')).join(' ')}
              fill="none" stroke={ZONE_COLORS[k]} strokeWidth={1.5} />
            {points.slice(1).map((t, j) => <circle key={t} cx={x(t)} cy={yPrice(side.measured[t])} r={2.5} fill={ZONE_COLORS[k]}>
              <title>Price {k-1}.{j+1} · {day(side.times[t])}</title>
            </circle>)}
          </g>)}
          {side.children?.map((points, k) => <g key={k}>
            {points.slice(1).map((t,j) => <circle key={t} cx={x(t)} cy={yMacd(m[t]!)} r={2.5} fill={ZONE_COLORS[k+2]}>
              <title>MACD {k+1}.{j+1} · {day(side.times[t])}</title>
            </circle>)}
          </g>)}
          {side.pause != null && <circle cx={x(side.pause)} cy={yMacd(m[side.pause]!)} r={5} fill="none" stroke={MACD_COLOR}>
            <title>Zone 1 interruption · {day(side.times[side.pause])}</title>
          </circle>}
        </>}
        {four && side.price_pivots.map(t => <circle key={t} cx={x(t)} cy={yMacd(m[t]!)} r={4} fill={MACD_COLOR}>
          <title>MACD trough · {day(side.times[t])}</title>
        </circle>)}
        {side.rejection != null && (
          <circle cx={x(side.rejection)} cy={yMacd(m[side.rejection]!)} r={7} fill="none" stroke="#ff2436" strokeWidth={3}>
            <title>Swing 5 rejection · {day(side.times[side.rejection])}</title>
          </circle>
        )}
        {[mLo, 0, mHi].map((v) => (
          <text key={v} x={W - PAD.right + 4} y={yMacd(v) + 4} className="pair-axis">
            {fmt(v)}
          </text>
        ))}
        {(['p', 'i', 'm'] as const).map((k, idx) => {
          const v = at(k)
          return v == null ? null : <circle key={k} cx={x(v)} cy={yMacd(m[v]!)} r={4.5} fill={WINDOWS[idx].color} className="pair-dot" />
        })}
        {j != null && (
          <path
            d={`M${x(j)},${yMacd(m[j]!) - 6} l5,9 h-10 z`}
            className="pair-marker"
          >
            <title>Bounce {day(side.times[j])}</title>
          </path>
        )}
        {at('c') != null && (
          <path
            d={`M${x(at('c')!)},${yMacd(m[at('c')!]!) - 6} l6,6 l-6,6 l-6,-6 z`}
            className="pair-marker"
          >
            <title>Cross {day(side.times[at('c')!])}</title>
          </path>
        )}

        {ticks.map((t) => (
          <text key={t} x={x(t)} y={height - 6} textAnchor={t === 0 ? 'start' : t === n - 1 ? 'end' : 'middle'} className="pair-axis">
            {month(side.times[t])}
          </text>
        ))}
      </svg>
      {four ? (
        <p>MACD troughs · {side.price_pivots.map(i => day(side.times[i])).join(' and ')}</p>
      ) : side.rejection != null ? (
        <p>Rejection {day(side.times[side.rejection])} · confirmed {day(side.times[side.rejection + 1])}</p>
      ) : e ? (
        <dl className="pair-facts">
          <div>
            <dt>▲ Bounce</dt>
            <dd>{j != null ? day(side.times[j]) : '–'}</dd>
          </div>
          <div>
            <dt>◆ Cross</dt>
            <dd>{at('c') != null ? day(side.times[at('c')!]) : 'none'}</dd>
          </div>
          <div>
            <dt>Rebound</dt>
            <dd>{rebound != null ? `${(rebound * 100).toFixed(1)}% of the first drop` : '–'}</dd>
          </div>
          <div>
            <dt>Second low</dt>
            <dd>{deeper != null ? `${(deeper * 100).toFixed(1)}% deeper` : '–'}</dd>
          </div>
          <div>
            <dt>MACD low → price low</dt>
            <dd>{mm != null && at('l') != null ? `${at('l')! - mm} bars` : '–'}</dd>
          </div>
        </dl>
      ) : (
        <p className="pair-reason">No MACD sequence: {side.reason}</p>
      )}
    </figure>
  )
}

interface Props {
  row: RatioMatchRow
  onClose: () => void
}

/** One grid row: the historical ratio on the left, the current one on the right. */
export function RatioPairModal({ row, onClose }: Props) {
  const [chart, setChart] = useState<PairChart | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let stale = false
    ratioMatchApi
      .pair(row)
      .then((c) => !stale && setChart(c))
      .catch((err: Error) => !stale && setError(err.message))
    return () => {
      stale = true
    }
  }, [row])

  return (
    <Modal label={`${row.target} against ${row.reference}`} onClose={onClose}>
      <div className="ratio-pair">
        <header>
          <div className="pair-scores">
            <span>
              E <strong>{row.mean_error.toFixed(4)}</strong>
            </span>
            <span>price {row.price_error.toFixed(4)}</span>
            <span>MACD {row.macd_error.toFixed(4)}</span>
            <span>level {row.level_error.toFixed(4)}</span>
            <span>timing {row.timing_error.toFixed(4)}</span>
            <span>price r {row.price_r.toFixed(3)}</span>
            <span>MACD r {row.macd_r.toFixed(3)}</span>
            {row.mode === 'six_zone' ? <span className="pair-pass">Six-zone match · {row.similarity_pct.toFixed(1)}%</span> : row.mode === 'four_phase' ? <span className="pair-pass">Four-phase match · {row.similarity_pct.toFixed(1)}%</span> : row.mode === 'five_swing' ? <span className="pair-pass">Five-swing match · rejection error {row.rejection_error?.toFixed(4)}</span> : <span className={row.strict_match ? 'pair-pass' : 'pair-fail'}>{row.strict_match ? 'MATCH' : 'NO_MATCH'}</span>}
          </div>
          <div className="pair-legend">
            {row.mode === 'six_zone' ? ZONES.map((label,k) => (
              <span key={label} style={{color: ZONE_COLORS[k]}}>{k-1} {label} {row.zone_scores?.[k]?.toFixed(1)}%</span>
            )) : row.mode === 'four_phase' ? PHASES.map((label, k) => (
              <span key={label} style={{color: PHASE_COLORS[k]}}>{k+1} {label}</span>
            )) : row.mode === 'five_swing' ? <span>1–5 MACD swings · red circle marks the failed recovery</span> : WINDOWS.map((w, k) => (
              <span key={w.label} style={{ color: w.color }}>
                {k + 1} {w.label}
              </span>
            ))}
            <span style={{ color: MACD_COLOR }}>MACD (12, 26)</span>
            <span style={{ color: SIGNAL_COLOR }}>Signal (9)</span>
          </div>
        </header>
        {error && (
          <p className="recognition-error" role="alert">
            {error}
          </p>
        )}
        {!chart && !error && <p>Loading…</p>}
        {chart && (
          <div className="pair-sides">
            <div>
              <h4>Historical · {chart.direction} through its turn, {day(chart.pivot)}</h4>
              <SideChart side={chart.historical} />
            </div>
            <div>
              <h4>Current · {row.mode === 'five_swing' ? 'through the latest completed week' : 'the whole history'}</h4>
              <SideChart side={chart.current} />
            </div>
          </div>
        )}
      </div>
    </Modal>
  )
}
