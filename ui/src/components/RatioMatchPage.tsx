import { DEFAULT_SIMILARITY, passesSimilarity } from './ratioMatchFilter'
import { useEffect, useMemo, useRef, useState } from 'react'
import {
  AllCommunityModule,
  ModuleRegistry,
  type ColDef,
  type ICellRendererParams,
  type ValueFormatterParams,
} from 'ag-grid-community'
import { AgGridReact } from 'ag-grid-react'
import {
  ratioMatchApi,
  type RatioMatchError,
  type RatioMatchOptions,
  type RatioMatchRow,
  type RatioMatchStep,
  type RatioMatchStock,
  type SavedPattern,
} from '../api/ratioMatchApi'
import type { Theme } from '../types/theme'
import { RatioPairModal } from './RatioPairModal'
import { SavedPatterns, patternId } from './SavedPatterns'
import { COMPACT_COLUMN, compactGridTheme, openFilterOnHeaderDoubleClick } from './gridCompact'
import './ShapeRecognitionPage.css'
import './RatioMatchPage.css'

ModuleRegistry.registerModules([AllCommunityModule])

const DEFAULT_COLUMN: ColDef = { sortable: true, filter: true, resizable: true, ...COMPACT_COLUMN }
const NO_ROWS: RatioMatchRow[] = []
const CURRENT_TIMEFRAMES = ['1W', '2W', '3W', '4W', '5W', '6W', '7W', '8W']

const formatDay = (seconds: number) =>
  new Date(seconds * 1000).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC' })
const error4 = (p: { value?: number | null }) => (p.value == null ? '' : p.value.toFixed(4))
const r3 = (p: { value?: number | null }) => (p.value == null ? '' : p.value.toFixed(3))
const weeks = (p: { value?: number | null }) => (p.value == null ? '' : `${p.value}W`)

/** Ratios of one ticker over one or two others (that it is not), for each ticker given. */
const baskets = (others: number) => others + (others * (others - 1)) / 2

interface Run {
  running: boolean
  done: number
  total: number
  found: number
  references: number | null
  skipped: number
  errors: RatioMatchError[]
  failure: string | null
}

const NOT_RUN: Run = { running: false, done: 0, total: 0, found: 0, references: null, skipped: 0, errors: [], failure: null }

function toggle(set: Set<string>, ticker: string) {
  const next = new Set(set)
  if (next.has(ticker)) next.delete(ticker)
  else next.add(ticker)
  return next
}

interface PickerProps {
  label: string
  stocks: RatioMatchStock[]
  picked: Set<string>
  disabled: boolean
  onChange: (picked: Set<string>) => void
}

type Tone = 'orange' | 'blue' | 'green' | 'red'

interface PickerProps {
  label: string
  tone: Tone
  stocks: RatioMatchStock[]
  picked: Set<string>
  disabled: boolean
  onChange: (picked: Set<string>) => void
}

/** Rectangular toggle buttons with a Select all, in the colour of their group. */
function Picker({ label, tone, stocks, picked, disabled, onChange }: PickerProps) {
  const all = stocks.length > 0 && stocks.every((s) => picked.has(s.ticker))
  return (
    <div className={`recognition-stocks ratio-group ratio-${tone}`} role="group" aria-label={label}>
      <span className="recognition-label">{label}</span>
      <div className="ratio-boxes">
        <button
          type="button"
          className="ratio-box"
          aria-pressed={all}
          disabled={disabled || !stocks.length}
          onClick={() => onChange(all ? new Set() : new Set(stocks.map((s) => s.ticker)))}
        >
          Select all
        </button>
        {stocks.map((s) => (
          <button
            key={s.ticker}
            type="button"
            className="ratio-box"
            aria-pressed={picked.has(s.ticker)}
            disabled={disabled}
            onClick={() => onChange(toggle(picked, s.ticker))}
          >
            {s.label}
          </button>
        ))}
      </div>
    </div>
  )
}

interface Props {
  theme: Theme
}

/**
 * Left, the historical tickers: every ratio of one of them over one or two of the others is a reference, if it formed
 * a direction and then reversed it. Right, the current ratios: each numerator over one or two denominators. Each
 * current ratio is checked against weekly references and qualifying session reversals.
 */
export function RatioMatchPage({ theme }: Props) {
  const [options, setOptions] = useState<RatioMatchOptions | null>(null)
  const [optionsError, setOptionsError] = useState<string | null>(null)
  const [usePreset, setUsePreset] = useState(false)
  const [patterns, setPatterns] = useState<SavedPattern[]>([])
  const [chosen, setChosen] = useState<Set<string>>(new Set()) // none, to start
  // The current side's bar sizes. They have nothing to do with the historical side's.
  const [sizes, setSizes] = useState(new Set(CURRENT_TIMEFRAMES))
  const [historical, setHistorical] = useState<Set<string>>(new Set()) // none, to start
  const [numerators, setNumerators] = useState<Set<string>>(new Set())
  const [denominators, setDenominators] = useState<Set<string>>(new Set())
  const [minimum, setMinimum] = useState(String(DEFAULT_SIMILARITY))
  const cutoff = useRef<number>(DEFAULT_SIMILARITY)
  const [visible, setVisible] = useState(0)
  const [run, setRun] = useState<Run>(NOT_RUN)
  const [open, setOpen] = useState<RatioMatchRow | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  // Rows are added to the grid directly: there can be too many to hand it the whole list on every update.
  const gridRef = useRef<AgGridReact<RatioMatchRow>>(null)

  useEffect(() => {
    ratioMatchApi
      .options()
      .then((o) => {
        setOptions(o)
        setDenominators(new Set(o.denominators.map((s) => s.ticker))) // all of them, to start
      })
      .catch((err: Error) => setOptionsError(err.message))
    ratioMatchApi
      .patterns()
      .then(setPatterns)
      .catch((err: Error) => setOptionsError(`Could not load the saved patterns: ${err.message}`))
    return () => abortRef.current?.abort()
  }, [])

  const referenceCount = usePreset ? chosen.size : historical.size >= 2 ? historical.size * baskets(historical.size - 1) : 0
  const currentCount = [...numerators].reduce(
    (sum, n) => sum + baskets(denominators.size - (denominators.has(n) ? 1 : 0)),
    0,
  )

  function addSteps(steps: RatioMatchStep[]) {
    // Dedicated formation rows already passed their own gates. strict_match covers the three-window comparisons.
    const rows = steps.flatMap((s) => s.rows).filter(row => row.mode === 'five_swing' || row.mode === 'four_phase' || row.mode === 'six_zone' || row.strict_match === true)
    const errors = steps.flatMap((s) => s.errors)
    const last = steps[steps.length - 1]
    const references = steps.map((s) => s.references).filter((r) => r != null).at(-1)
    if (rows.length) gridRef.current?.api.applyTransaction({ add: rows })
    setRun((r) => ({
      ...r,
      done: last.done,
      total: last.total,
      skipped: last.skipped,
      references: references ?? r.references,
      found: r.found + rows.length,
      errors: errors.length ? [...r.errors, ...errors] : r.errors,
    }))
  }

  function start() {
    const abort = new AbortController()
    abortRef.current = abort
    setRun({ ...NOT_RUN, running: true })
    gridRef.current?.api.setGridOption('rowData', [])
    ratioMatchApi
      .run({
        historical: usePreset ? [] : [...historical],
        numerators: [...numerators],
        denominators: [...denominators],
        target_timeframes: CURRENT_TIMEFRAMES.filter((tf) => sizes.has(tf)),
        ...(usePreset ? { presets: patterns.filter((p) => chosen.has(patternId(p))) } : {}),
      }, abort.signal, addSteps)
      .then(() => setRun((r) => ({ ...r, running: false })))
      .catch((err: Error) =>
        setRun((r) => ({ ...r, running: false, failure: abort.signal.aborted ? 'Stopped' : err.message })),
      )
  }

  const columnDefs = useMemo<ColDef<RatioMatchRow>[]>(
    () => [
      {
        headerName: 'Historical',
        children: [
          { field: 'reference', headerName: 'Ratio', minWidth: 190, flex: 1.6, pinned: 'left' },
          { field: 'reference_tf', headerName: 'TF', width: 70, valueFormatter: (p: ValueFormatterParams<RatioMatchRow, number>) => p.data?.mode === 'five_swing' ? (p.data.reference_timeframe || '8H') : p.data?.mode === 'six_zone' ? `${p.value}D` : p.data?.mode === 'four_phase' ? '3D' : p.data?.mode === 'daily' ? `${p.value}D` : weeks(p) },
        ],
      },
      {
        headerName: 'Current',
        children: [
          { field: 'target', headerName: 'Ratio', minWidth: 210, flex: 1.8, pinned: 'left' },
          { field: 'target_tf', headerName: 'TF', width: 70, valueFormatter: weeks },
        ],
      },
      {
        field: 'similarity_pct',
        headerName: 'Similarity',
        width: 124,
        cellDataType: 'number',
        filter: 'agNumberColumnFilter',
        sort: 'desc',
        valueFormatter: (p) => p.value == null ? '—' : `${p.value.toFixed(1)}%`,
        headerTooltip: '100 × (1 − mean error), limited to 0–100%. A shape score within each formation, not a probability.',
      },
      {
        colId: 'formation', headerName: 'Formation', width: 190,
        valueGetter: (p) => p.data?.mode === 'five_swing' ? 'Five-swing match' : p.data?.mode === 'six_zone' ? 'Six-zone match' : p.data?.mode === 'four_phase' ? 'Four-phase match' : p.data?.mode === 'daily' ? 'Three-window match' : 'Weekly match',
        headerTooltip: 'Five-swing matches compare 8H session history to weekly bars with a sharp final rejection.',
      },
      { field: 'rejection_error', headerName: 'Swing 5', width: 104, valueFormatter: error4 },
      { field: 'direction', headerName: 'Direction', width: 100, headerTooltip: 'Of the current ratio’s dominant leg' },
      {
        field: 'mean_error',
        headerName: 'E',
        width: 95,
        valueFormatter: error4,
        headerTooltip: 'Mean error within each formation type. Compare like formations only.',
      },
      {
        headerName: 'Errors',
        children: [
          { field: 'price_error', headerName: 'Price', width: 90, valueFormatter: error4 },
          { field: 'macd_error', headerName: 'MACD', width: 90, valueFormatter: error4 },
          { field: 'level_error', headerName: 'Level', width: 90, valueFormatter: error4 },
          { field: 'timing_error', headerName: 'Timing', width: 90, valueFormatter: error4 },
        ],
      },
      { field: 'price_r', headerName: 'Price r', width: 90, valueFormatter: r3 },
      { field: 'macd_r', headerName: 'MACD r', width: 90, valueFormatter: r3 },
      {
        field: 'price_pass',
        headerName: 'Price gate',
        width: 105,
        cellDataType: 'boolean',
        valueGetter: p => p.data?.mode === 'weekly' || p.data?.mode === 'daily' ? p.data.price_pass : null,
        headerTooltip: 'Legacy thresholds only. Formation eligibility is shown under Formation.',
      },
      {
        colId: 'strict_match',
        headerName: 'Strict',
        width: 115,
        cellDataType: 'text',
        valueGetter: (p) => (p.data ? (p.data.mode !== 'weekly' && p.data.mode !== 'daily' ? '—' : p.data.strict_match ? 'MATCH' : 'NO_MATCH') : ''),
        headerTooltip: 'Some pair of bar sizes passes the price gate with complete MACD sequences on both sides',
      },
      {
        field: 'complete_pairs',
        headerName: 'Complete',
        width: 100,
        valueFormatter: (p) => (p.data?.mode !== 'weekly' || p.value == null ? '' : `${p.value} of 64`),
        headerTooltip: 'Pairs of bar sizes with complete MACD sequences and crossovers on both sides',
      },
      {
        field: 'end_mean_error',
        headerName: 'End aligned',
        width: 150,
        headerTooltip: 'The winner when bars are grouped back from the last week instead',
        valueFormatter: (p) =>
          !p.data || p.data.end_mean_error == null
            ? ''
            : `${p.data.end_target_tf}W / ${p.data.end_reference_tf}W · ${p.data.end_mean_error.toFixed(4)}`,
      },
      { field: 'winner_changes', headerName: 'Winner changes', width: 130, cellDataType: 'boolean' },
      {
        field: 'pivot',
        headerName: 'Historical turn',
        width: 140,
        valueFormatter: (p) => (p.value == null ? '' : formatDay(p.value)),
      },
      {
        field: 'reversal',
        headerName: 'Then',
        width: 100,
        headerTooltip: 'The historical ratio’s last close against its turn',
        valueFormatter: (p) => (p.value == null ? '' : `${p.value >= 1 ? p.value.toFixed(0) : p.value.toPrecision(2)}×`),
      },
      {
        headerName: 'MACD low → price low',
        colId: 'lead',
        width: 170,
        valueGetter: (p) => (p.data ? `${p.data.reference_lead} / ${p.data.target_lead} bars` : ''),
        headerTooltip: 'Historical / current',
      },
      {
        headerName: '',
        colId: 'open',
        sortable: false,
        filter: false,
        resizable: false,
        width: 90,
        pinned: 'right',
        cellRenderer: (p: ICellRendererParams<RatioMatchRow>) =>
          p.data && (
            <button type="button" className="shape-button" onClick={() => setOpen(p.data!)}>
              Open
            </button>
          ),
      },
    ],
    [],
  )

  const gridTheme = useMemo(() => compactGridTheme(theme), [theme])
  const progress = run.total ? Math.floor((run.done / run.total) * 1000) / 10 : 0
  const ready = (usePreset ? chosen.size > 0 : historical.size >= 2) && sizes.size > 0 && currentCount > 0

  return (
    <div className="shape-recognition ratio-match">
      <div className="ratio-filters">
        <section className="ratio-historical ratio-orange" aria-label="Historical">
          <span className="recognition-label">Historical</span>
          <button type="button" className="ratio-box" aria-pressed={usePreset}
            disabled={run.running}
            onClick={() => setUsePreset(!usePreset)}>
            Use preset patterns
          </button>
          {usePreset ? (
            <SavedPatterns
              patterns={patterns}
              chosen={chosen}
              disabled={run.running}
              onPatterns={setPatterns}
              onChosen={setChosen}
            />
          ) : <>
          <div className="ratio-boxes">
            {options?.historical.map((s) => (
              <button
                key={s.ticker}
                type="button"
                className="ratio-box"
                aria-pressed={historical.has(s.ticker)}
                disabled={run.running}
                onClick={() => setHistorical((h) => toggle(h, s.ticker))}
              >
                {s.label}
              </button>
            ))}
          </div>
          <span className="ratio-hint">
            {historical.size < 2
              ? 'Pick at least two'
              : `${referenceCount} historical ratios: each over one or two of the others`}
          </span>
          </>}
        </section>
        <section className="ratio-current" aria-label="Current">
          <Picker tone="blue" label="Current timeframes" stocks={CURRENT_TIMEFRAMES.map((ticker) => ({ ticker, label: ticker }))}
            picked={sizes} disabled={run.running} onChange={setSizes} />
          <Picker
            tone="green"
            label="Numerators"
            stocks={options?.numerators ?? []}
            picked={numerators}
            disabled={run.running}
            onChange={setNumerators}
          />
          <Picker
            tone="red"
            label="Denominators"
            stocks={options?.denominators ?? []}
            picked={denominators}
            disabled={run.running}
            onChange={setDenominators}
          />
        </section>
      </div>

      <div className="recognition-actions">
        <button
          type="button"
          className="recognition-run"
          onClick={run.running ? () => abortRef.current?.abort() : start}
          disabled={!run.running && !ready}
        >
          {run.running ? 'Stop' : 'Run'}
        </button>
        <label>
          Minimum similarity (%) {' '}
          <input type="number" min={0} max={100} step="any" value={minimum}
            style={{ width: '5rem' }}
            onChange={(event) => {
              const { value, valueAsNumber } = event.currentTarget
              if (value === '') {
                setMinimum('')
                return
              }
              if (!Number.isFinite(valueAsNumber)) return
              cutoff.current = Math.min(100, Math.max(0, valueAsNumber))
              setMinimum(String(cutoff.current))
              gridRef.current?.api.onFilterChanged()
            }}
            onBlur={() => setMinimum(String(cutoff.current))}
          />
        </label>
        <span className="recognition-for">
          Search: {referenceCount} historical × {currentCount.toLocaleString()} current ratios · {usePreset ? 'saved patterns' : 'weekly, 1–4D, 2–3D six-zone, 3D four-phase and 8H five-swing references'} vs current {CURRENT_TIMEFRAMES.filter((tf) => sizes.has(tf)).join(', ') || 'none'}
        </span>
        {run.total > 0 && (
          <span>
            {run.references != null && `${run.references} historical references · `}
            {visible.toLocaleString()} shown of {run.found.toLocaleString()} found · {run.skipped.toLocaleString()} current ratios without a comparison
          </span>
        )}
      </div>

      {run.running && (
        <div className="recognition-progress">
          <div
            className="recognition-progress-track"
            role="progressbar"
            aria-label="Run progress"
            aria-valuenow={progress}
            aria-valuemin={0}
            aria-valuemax={100}
          >
            <div style={{ width: `${progress}%` }} />
          </div>
          <strong>{progress.toFixed(1)}%</strong>
          <span>
            {run.done.toLocaleString()} of {run.total.toLocaleString()}
          </span>
        </div>
      )}
      {optionsError && (
        <p className="recognition-error" role="alert">
          Could not load the stocks: {optionsError}
        </p>
      )}
      {run.failure && (
        <p className="recognition-error" role="alert">
          {run.failure}
        </p>
      )}
      {!run.running && run.total > 0 && !run.found && !run.failure && (
        <p role="status">No matches. {run.errors.length ? 'Expand scan notes for details.' : 'No selected formation passed all checks.'}</p>
      )}
      {run.errors.length > 0 && (
        <details className="recognition-error">
          <summary>{run.errors.length.toLocaleString()} scan notes and skipped combinations</summary>
          {run.errors.slice(0, 200).map((e, k) => (
            <div key={k}>
              {e.name}: {e.message}
            </div>
          ))}
        </details>
      )}

      <div className="recognition-grid">
        <AgGridReact<RatioMatchRow>
          ref={gridRef}
          isExternalFilterPresent={() => true}
          doesExternalFilterPass={({ data }) => passesSimilarity(data?.similarity_pct, cutoff.current)}
          onModelUpdated={({ api }) => setVisible(api.getDisplayedRowCount())}
          theme={gridTheme}
          onGridReady={openFilterOnHeaderDoubleClick}
          rowData={NO_ROWS}
          columnDefs={columnDefs}
          getRowId={(p) => `${p.data.mode}|${p.data.target}|${p.data.reference}|${p.data.target_tf}|${p.data.reference_tf}|${p.data.reference_timeframe}`}
          defaultColDef={DEFAULT_COLUMN}
          onRowDoubleClicked={(e) => e.data && setOpen(e.data)}
          overlayNoRowsTemplate="No matching formations to display."
        />
      </div>

      {open && <RatioPairModal row={open} onClose={() => setOpen(null)} />}
    </div>
  )
}
