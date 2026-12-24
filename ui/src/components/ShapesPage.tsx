import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  AllCommunityModule,
  ModuleRegistry,
  type ColDef,
  type ICellRendererParams,
  type IRowNode,
} from 'ag-grid-community'
import { AgGridReact } from 'ag-grid-react'
import {
  SHAPE_TIMEFRAMES,
  shapeScanApi,
  timeframeLabel,
  type ShapeOptions,
  type ShapeRow,
  type ShapeRunSummary,
  type ShapeScanStep,
  type ShapeTimeframe,
} from '../api/shapeScanApi'
import { tickersIn } from '../types/shoeSearch'
import type { Theme } from '../types/theme'
import { Modal } from './Modal'
import { ShapeChartModal } from './ShapeChartModal'
import { COMPACT_COLUMN, compactGridTheme, openFilterOnHeaderDoubleClick } from './gridCompact'
import './ShapesPage.css'

ModuleRegistry.registerModules([AllCommunityModule])

const PICKED_KEY = 'shapes.tickers'
const NO_ROWS: ShapeRow[] = []
const DEFAULT_COLUMN: ColDef = {
  sortable: true,
  filter: true,
  resizable: true,
  wrapHeaderText: true,
  ...COMPACT_COLUMN,
  autoHeaderHeight: true,
}
const LEAST = [
  { value: 85, label: 'Strong, 85 and up' },
  { value: 70, label: 'Good, 70 and up' },
  { value: 55, label: 'Fair, 55 and up' },
  { value: 0, label: 'Every match' },
]

interface Run {
  running: boolean
  done: number
  total: number
  found: number
  low: number
  errors: ShapeScanStep['errors']
  failure: string | null
  started: number
  seconds: number
  tickers: string[]
  /** The saved run on screen, or null for one just made. */
  savedAs: ShapeRunSummary | null
}

const NOT_RUN: Run = {
  running: false, done: 0, total: 0, found: 0, low: 0, errors: [], failure: null, started: 0, seconds: 0, tickers: [], savedAs: null,
} // prettier-ignore

function storedPicks(): string[] {
  try {
    const stored: unknown = JSON.parse(localStorage.getItem(PICKED_KEY) ?? '[]')
    return Array.isArray(stored) ? stored.filter((t): t is string => typeof t === 'string') : []
  } catch {
    return []
  }
}

/** One ticker over every basket of one to `basket` of the others. */
function ratioCount(tickers: number, basket: number) {
  let count = 0
  let baskets = 1
  for (let size = 1; size <= basket; size++) {
    baskets = (baskets * Math.max(tickers - size, 0)) / size
    count += tickers * baskets
  }
  return count
}

function duration(seconds: number) {
  const whole = Math.round(seconds)
  return whole < 60 ? `${whole}s` : `${Math.floor(whole / 60)}m ${whole % 60}s`
}

const formatDay = (seconds: number) =>
  new Date(seconds * 1000).toLocaleDateString(undefined, { dateStyle: 'medium', timeZone: 'UTC' })

const percent = (p: { value?: number | null }) => (p.value == null ? '' : `${p.value.toFixed(0)}%`)

/** Similarity drawn as bright red, and as bright green. Anything between is a blend, through orange and yellow. */
const MISMATCH = 20
const SOLID = 85

function matchColor(likeness: number) {
  const share = Math.min(Math.max((likeness - MISMATCH) / (SOLID - MISMATCH), 0), 1)
  return `hsl(${Math.round(share * 130)} 90% 45%)`
}

const matchWords = (likeness: number) =>
  likeness >= 75 ? 'Solid match' : likeness >= 55 ? 'Good match' : likeness >= 40 ? 'Partial match' : 'Mismatch'

/** A cell of color alone: how much that panel looks like the same panel of the most similar chart. */
const matchColumn = (panel: 'price' | 'macd' | 'adx', name: string): ColDef<ShapeRow> => ({
  field: `${panel}_likeness`,
  headerName: name,
  headerTooltip: `How much ${name} matches the most similar chart: bright green is a solid match, bright red a complete mismatch`,
  width: 95,
  filter: false,
  cellClass: 'shape-match',
  cellStyle: (p) => (p.value == null ? null : { backgroundColor: matchColor(p.value) }),
  cellRenderer: (p: ICellRendererParams<ShapeRow>) =>
    p.value == null ? null : <span role="img" aria-label={matchWords(p.value)} />,
  tooltipValueGetter: (p) =>
    p.value == null
      ? ''
      : [`${matchWords(p.value)} ${p.value.toFixed(0)}%`, p.data?.[`${panel}_why`]].filter(Boolean).join(': '),
})

const COLUMNS: ColDef<ShapeRow>[] = [
  { field: 'ratio', headerName: 'Ratio', flex: 2.2, minWidth: 210 },
  {
    field: 'timeframe',
    headerName: 'Timeframe',
    width: 130,
    valueFormatter: (p) => timeframeLabel(p.value ?? ''),
    comparator: (a, b) =>
      SHAPE_TIMEFRAMES.findIndex((t) => t.value === a) - SHAPE_TIMEFRAMES.findIndex((t) => t.value === b),
  },
  {
    field: 'rating',
    headerName: 'Bottom rating',
    headerTooltip: 'How good a bottom it looks: 40% match, 40% similarity, 20% the right shapes. Not a chance of going up.',
    sort: 'desc',
    width: 150,
    cellRenderer: (p: ICellRendererParams<ShapeRow>) =>
      p.data && (
        <>
          <strong>{p.data.rating.toFixed(0)}%</strong> {p.data.word}
        </>
      ),
  },
  {
    field: 'score',
    headerName: 'Rules',
    headerTooltip: 'How well price, MACD and ADX/DI keep the reversal rules',
    width: 100,
    valueFormatter: percent,
  },
  {
    colId: 'like',
    headerName: 'Most similar to',
    flex: 1.5,
    minWidth: 180,
    headerTooltip: 'The labeled chart it looks most like. "None similar" when even that one is no likeness at all.',
    valueGetter: (p) =>
      p.data &&
      (p.data.similar === false
        ? `None similar (closest ${p.data.like_title} ${p.data.like_timeframe})`
        : `${p.data.like_title} ${p.data.like_timeframe}`),
  },
  {
    field: 'likeness',
    headerName: 'Similarity',
    headerTooltip:
      '100% is the same shape as that labeled chart: the lines, and every child box laid out alike and of the same shape. MACD and ADX/DI count double what price does. The best match of a random ratio gets about 16%; under 20% is none similar.',
    width: 115,
    valueFormatter: percent,
  },
  { field: 'status', headerName: 'Status', width: 115 },
  matchColumn('price', 'Price'),
  matchColumn('macd', 'MACD'),
  matchColumn('adx', 'ADX/DI'),
  { field: 'end', headerName: 'Pattern end', width: 130, filter: false, valueFormatter: (p) => (p.value ? formatDay(p.value) : '') },
  { field: 'bars_ago', headerName: 'Bars ago', width: 105 },
]

interface Props {
  theme: Theme
}

export function ShapesPage({ theme }: Props) {
  const [options, setOptions] = useState<ShapeOptions | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [picked, setPicked] = useState<string[]>(storedPicks)
  const [least, setLeast] = useState(70)
  const [run, setRun] = useState<Run>(NOT_RUN)
  const [open, setOpen] = useState<ShapeRow | null>(null)
  const [saved, setSaved] = useState<ShapeRunSummary[]>([])
  const [showSaved, setShowSaved] = useState(false)
  const [busy, setBusy] = useState(false)
  const [timeframes, setTimeframes] = useState<ShapeTimeframe[]>([])
  const [searchText, setSearchText] = useState('')
  const abortRef = useRef<AbortController | null>(null)
  // Rows are added to the grid directly: there can be too many to hand it the whole list on every update.
  const gridRef = useRef<AgGridReact<ShapeRow>>(null)
  const rowsRef = useRef<ShapeRow[]>([])

  useEffect(() => {
    shapeScanApi.options().then(setOptions, (err: Error) => setError(`Could not load the stocks: ${err.message}`))
    shapeScanApi.saved().then(setSaved, (err: Error) => setError(`Could not load the saved runs: ${err.message}`))
    return () => abortRef.current?.abort()
  }, [])

  useEffect(() => localStorage.setItem(PICKED_KEY, JSON.stringify(picked)), [picked])

  const available = useMemo(() => (options?.stocks ?? []).filter((s) => !s.unavailable).map((s) => s.ticker), [options])
  const chosen = useMemo(() => available.filter((t) => picked.includes(t)), [available, picked])
  const ratios = ratioCount(chosen.length, options?.max_basket ?? 2)

  const matches = useMemo(() => {
    const words = searchText.toUpperCase().split(/[\s,]+/).filter(Boolean)
    if (!words.length && !timeframes.length) return null
    return (row: ShapeRow) => {
      if (timeframes.length && !timeframes.includes(row.timeframe)) return false
      const names = tickersIn(row.ratio.replace('/', ' '))
      return words.every((w) => names.some((n) => n.startsWith(w)))
    }
  }, [searchText, timeframes])
  const isFiltering = useCallback(() => matches !== null, [matches])
  const passes = useCallback((node: IRowNode<ShapeRow>) => !matches || !node.data || matches(node.data), [matches])
  useEffect(() => gridRef.current?.api?.onFilterChanged(), [matches])

  const gridTheme = useMemo(() => compactGridTheme(theme), [theme])

  function show(rows: ShapeRow[]) {
    rowsRef.current = rows
    gridRef.current?.api.setGridOption('rowData', rows)
  }

  function addSteps(steps: ShapeScanStep[]) {
    const rows = steps.flatMap((s) => s.rows)
    const errors = steps.flatMap((s) => s.errors)
    const { done, total, low_count } = steps[steps.length - 1]
    if (rows.length) {
      rowsRef.current = rowsRef.current.concat(rows)
      gridRef.current?.api.applyTransaction({ add: rows })
    }
    setRun((r) => ({
      ...r,
      done,
      total,
      low: low_count,
      found: r.found + rows.length,
      seconds: (Date.now() - r.started) / 1000,
      errors: errors.length ? [...r.errors, ...errors] : r.errors,
    }))
  }

  function start() {
    const abort = new AbortController()
    abortRef.current = abort
    setError(null)
    show([])
    setRun(() => ({ ...NOT_RUN, running: true, started: Date.now(), tickers: chosen }))
    shapeScanApi
      .run(chosen, least, abort.signal, addSteps)
      .then(() => setRun((r) => ({ ...r, running: false })))
      .catch((err: Error) =>
        setRun((r) => ({ ...r, running: false, failure: abort.signal.aborted ? 'Stopped' : err.message })),
      )
  }

  function change(request: Promise<unknown>, failed: string) {
    setBusy(true)
    setError(null)
    request.catch((err: Error) => setError(`${failed}: ${err.message}`)).finally(() => setBusy(false))
  }

  const save = () =>
    change(
      shapeScanApi
        .save({ name: '', tickers: run.tickers, searched: run.done, rows: rowsRef.current })
        .then((runs) => {
          setSaved(runs)
          setRun((r) => ({ ...r, savedAs: runs[0] }))
        }),
      'Not saved',
    )

  const openSaved = (id: number) =>
    change(
      shapeScanApi.openSaved(id).then(({ rows, ...summary }) => {
        show(rows)
        setRun({
          ...NOT_RUN,
          done: summary.searched,
          total: summary.searched,
          found: rows.length,
          tickers: summary.tickers,
          savedAs: summary,
        })
        setShowSaved(false)
      }),
      'Could not open that run',
    )

  const removeSaved = (id: number) =>
    change(
      shapeScanApi.removeSaved(id).then((runs) => {
        setSaved(runs)
        setRun((r) => (r.savedAs?.id === id ? { ...r, savedAs: null } : r))
      }),
      'Not deleted',
    )

  const toggle = <T,>(list: T[], item: T) => (list.includes(item) ? list.filter((x) => x !== item) : [...list, item])

  // Rounded down, so it says 100 only once everything is done.
  const share = run.total ? Math.floor((run.done / run.total) * 1000) / 10 : 0
  const speed = run.seconds > 0 ? run.done / run.seconds : 0
  const tooMany = !!options && chosen.length > options.max_tickers
  const record = options?.record

  return (
    <section className="shapes-page">
      <header>
        <button type="button" className="shape-button" onClick={() => setShowSaved(true)}>
          Show saved runs ({saved.length})
        </button>
      </header>

      <div className="shape-stocks" role="group" aria-label="Stocks to run">
        <button type="button" className="all" disabled={run.running} onClick={() => setPicked(available)}>
          All
        </button>
        <button type="button" className="all" disabled={run.running || !chosen.length} onClick={() => setPicked([])}>
          None
        </button>
        {options?.stocks.map((s) => (
          <button
            key={s.ticker}
            type="button"
            disabled={!!s.unavailable || run.running}
            className={!s.unavailable && picked.includes(s.ticker) ? 'active' : s.unavailable ? 'unavailable' : ''}
            aria-pressed={!s.unavailable && picked.includes(s.ticker)}
            title={s.unavailable ? `${s.name}: ${s.unavailable}` : s.name}
            onClick={() => setPicked((p) => toggle(p, s.ticker))}
          >
            {s.label}
          </button>
        ))}
      </div>

      <div className="shape-actions">
        <button
          type="button"
          className="shape-run"
          onClick={run.running ? () => abortRef.current?.abort() : start}
          disabled={!run.running && (chosen.length < 2 || tooMany)}
        >
          {run.running ? 'Stop' : 'Run'}
        </button>
        <label>
          Keep
          <select value={least} disabled={run.running} onChange={(e) => setLeast(Number(e.target.value))}>
            {LEAST.map((l) => (
              <option key={l.value} value={l.value}>
                {l.label}
              </option>
            ))}
          </select>
        </label>
        <span>
          {chosen.length < 2
            ? 'Pick at least 2 stocks'
            : `${chosen.length} stocks · ${ratios.toLocaleString()} ratios × ${options?.timeframe_count} timeframes`}
        </span>
        <button
          type="button"
          className="shape-button save"
          disabled={busy || run.running || run.found === 0 || run.savedAs !== null}
          onClick={save}
        >
          {run.savedAs ? 'Saved' : 'Save this run'}
        </button>
      </div>

      {run.total > 0 && !run.savedAs && (
        <div className="shape-progress">
          <div
            className="shape-progress-track"
            role="progressbar"
            aria-label="Run progress"
            aria-valuenow={share}
            aria-valuemin={0}
            aria-valuemax={100}
          >
            <div style={{ width: `${share}%` }} />
          </div>
          <strong>{share.toFixed(1)}%</strong>
          <span>
            {run.done.toLocaleString()} of {run.total.toLocaleString()} · {Math.round(speed).toLocaleString()} a second ·{' '}
            {duration(run.seconds)}
            {run.running && speed > 0 && `, about ${duration((run.total - run.done) / speed)} left`}
          </span>
        </div>
      )}

      {error && (
        <p className="shape-error" role="alert">
          {error}
        </p>
      )}
      {run.failure && (
        <p className="shape-error" role="alert">
          {run.failure}
        </p>
      )}
      {run.errors.length > 0 && (
        <details className="shape-error">
          <summary>{run.errors.length.toLocaleString()} with a problem</summary>
          {run.errors.slice(0, 200).map((e) => (
            <div key={e.name}>
              {e.name}: {e.message}
            </div>
          ))}
        </details>
      )}

      <div className="shape-filters">
        <input
          type="search"
          placeholder="Filter by ticker, e.g. ttd app"
          aria-label="Filter by ticker"
          value={searchText}
          onChange={(e) => setSearchText(e.target.value)}
        />
        {SHAPE_TIMEFRAMES.map((t) => (
          <button
            key={t.value}
            type="button"
            className={timeframes.includes(t.value) ? 'active' : ''}
            aria-pressed={timeframes.includes(t.value)}
            title={`Show only ${t.label}`}
            onClick={() => setTimeframes((list) => toggle(list, t.value))}
          >
            {t.label}
          </button>
        ))}
        {run.total > 0 && (
          <span>
            {run.savedAs && `Saved ${new Date(run.savedAs.saved_at * 1000).toLocaleString()} · `}
            {run.found.toLocaleString()} possible reversals
            {run.low > 0 && ` · ${run.low.toLocaleString()} rated lower, left out`}
          </span>
        )}
        <span className="hint">Double-click a row to see it drawn</span>
      </div>

      <div className="shape-grid">
        <AgGridReact<ShapeRow>
          ref={gridRef}
          theme={gridTheme}
          onGridReady={openFilterOnHeaderDoubleClick}
          rowData={NO_ROWS}
          columnDefs={COLUMNS}
          defaultColDef={DEFAULT_COLUMN}
          getRowId={(p) => `${p.data.ratio}:${p.data.timeframe}`}
          isExternalFilterPresent={isFiltering}
          doesExternalFilterPass={passes}
          onRowDoubleClicked={(e) => e.data && setOpen(e.data)}
          onCellKeyDown={(e) => {
            if (e.event instanceof KeyboardEvent && e.event.key === 'Enter' && e.data) setOpen(e.data)
          }}
          tooltipShowDelay={300}
          overlayNoRowsTemplate="Pick stocks above and press Run to look for possible reversals."
        />
      </div>

      {record && (
        <p className="shape-record">
          The rating says how much a chart looks like your labeled ones, not how likely it is to go up. In a check of past
          patterns, price was higher {record.after} bars later after{' '}
          {record.ratings.map((r) => `${r.up}% of ${r.word} ones`).join(', ')}. From any bar of those charts it was{' '}
          {Math.min(...record.ratings.map((r) => r.usual))} to {Math.max(...record.ratings.map((r) => r.usual))}%.
        </p>
      )}

      {showSaved && (
        <Modal label="Saved runs" onClose={() => setShowSaved(false)}>
          <div className="shape-saved">
            <h2>Saved runs</h2>
            {error && (
              <p className="shape-error" role="alert">
                {error}
              </p>
            )}
            {saved.length === 0 && <p>Nothing saved yet. Press Save this run after a run.</p>}
            <ul>
              {saved.map((s) => (
                <li key={s.id}>
                  <button type="button" className="open" disabled={busy || run.running} onClick={() => openSaved(s.id)}>
                    <strong>{new Date(s.saved_at * 1000).toLocaleString()}</strong>
                    <span>
                      {s.found.toLocaleString()} reversals, best {s.best.toFixed(0)}% · {s.tickers.length} stocks:{' '}
                      {s.tickers.join(', ')}
                    </span>
                  </button>
                  <button
                    type="button"
                    className="shape-button"
                    disabled={busy}
                    aria-label={`Delete the run saved ${new Date(s.saved_at * 1000).toLocaleString()}`}
                    onClick={() => window.confirm('Delete this saved run?') && removeSaved(s.id)}
                  >
                    Delete
                  </button>
                </li>
              ))}
            </ul>
            {run.running && <p>Wait for the run to end, or stop it, to open a saved one.</p>}
          </div>
        </Modal>
      )}

      {open && <ShapeChartModal row={open} theme={theme} onClose={() => setOpen(null)} />}
    </section>
  )
}
