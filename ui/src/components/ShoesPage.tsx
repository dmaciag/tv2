import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  AllCommunityModule,
  ModuleRegistry,
  type ColDef,
  type ICellRendererParams,
  type IRowNode,
  type RowSelectionOptions,
} from 'ag-grid-community'
import { AgGridReact } from 'ag-grid-react'
import { shoeScanApi, type SavedShoeRow, type ShoeRow, type ShoeScanError, type ShoeScanStep } from '../api/shoeScanApi'
import {
  DEFAULT_SHOE_TIMEFRAMES,
  SHOE_DIRECTIONS,
  SHOE_TIMEFRAMES,
  SHOE_TIMEFRAME_LABELS,
  type ShoeDirection,
  type ShoeTimeframe,
} from '../types/pattern'
import { shoeSearch, tickersIn } from '../types/shoeSearch'
import type { Theme } from '../types/theme'
import { ShoeChartModal } from './ShoeChartModal'
import { ShoeIcon } from './ShoeIcon'
import { COMPACT_COLUMN, compactGridTheme, openFilterOnHeaderDoubleClick } from './gridCompact'
import './ShoesPage.css'

ModuleRegistry.registerModules([AllCommunityModule])

const formatDay = (seconds: number) =>
  new Date(seconds * 1000).toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    timeZone: 'UTC',
  })

interface Run {
  running: boolean
  done: number
  total: number
  found: number
  withoutShoe: number
  errors: ShoeScanError[]
  failure: string | null
}

const NO_ROWS: ShoeRow[] = []

const NOT_RUN: Run = { running: false, done: 0, total: 0, found: 0, withoutShoe: 0, errors: [], failure: null }

type Tab = 'run' | 'saved'

// The box in the header selects every row that passes the filters, not only those in view.
const SELECTION: RowSelectionOptions = { mode: 'multiRow', selectAll: 'filtered' }

const DEFAULT_COLUMN: ColDef = { sortable: true, filter: true, resizable: true, ...COMPACT_COLUMN }

interface Props {
  theme: Theme
  patternSettingsVersion: number
}

export function ShoesPage({ theme, patternSettingsVersion }: Props) {
  const [tickers, setTickers] = useState<Awaited<ReturnType<typeof shoeScanApi.tickers>> | null>(null)
  const [tickerError, setTickerError] = useState<string | null>(null)
  const [force, setForce] = useState(false)
  const [run, setRun] = useState<Run>(NOT_RUN)
  const [open, setOpen] = useState<ShoeRow | null>(null)
  const [tab, setTab] = useState<Tab>('run')
  const [saved, setSaved] = useState<SavedShoeRow[]>([])
  const [savedError, setSavedError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [selected, setSelected] = useState<{ run: ShoeRow[]; saved: SavedShoeRow[] }>({ run: [], saved: [] })
  const abortRef = useRef<AbortController | null>(null)
  // Rows are added to the grid directly: there can be too many to hand it the whole list on every update.
  const gridRef = useRef<AgGridReact<ShoeRow>>(null)
  const savedGridRef = useRef<AgGridReact<SavedShoeRow>>(null)

  const [searchText, setSearchText] = useState('')
  const [picked, setPicked] = useState<string[]>([])
  const [timeframes, setTimeframes] = useState<ShoeTimeframe[]>(DEFAULT_SHOE_TIMEFRAMES)
  const [directions, setDirections] = useState<ShoeDirection[]>(SHOE_DIRECTIONS)
  // Saved rows may have tickers that are no longer scanned.
  const pickable = useMemo(
    () => [...new Set([...(tickers?.tickers ?? []), ...saved.flatMap((row) => tickersIn(row.ratio))])].sort(),
    [tickers, saved],
  )
  const matches = useMemo(() => {
    const found = shoeSearch(searchText)
    if (!picked.length) return found
    return (row: ShoeRow) => {
      const inRow = tickersIn(row.ratio.replace('/', ' '))
      return picked.every((t) => inRow.includes(t)) && (!found || found(row))
    }
  }, [searchText, picked])
  const isSearching = useCallback(() => matches !== null, [matches])
  const passesSearch = useCallback((node: IRowNode<ShoeRow>) => !matches || !node.data || matches(node.data), [matches])

  useEffect(() => {
    gridRef.current?.api?.onFilterChanged()
    savedGridRef.current?.api?.onFilterChanged()
  }, [matches])

  const loadTickers = useCallback(
    () =>
      shoeScanApi
        .tickers()
        .then((result) => {
          setTickers(result)
          setTickerError(null)
        })
        .catch((err: Error) => setTickerError(err.message)),
    [],
  )

  useEffect(() => {
    loadTickers()
    shoeScanApi
      .saved()
      .then(setSaved)
      .catch((err: Error) => setSavedError(`Could not load the saved shoes: ${err.message}`))
    return () => abortRef.current?.abort()
  }, [loadTickers])

  // What a run would cover: just the picked tickers, or all of them if none are picked.
  const [scope, setScope] = useState<{ tickers: string[]; ratio_count: number; timeframe_count: number } | null>(null)
  useEffect(() => {
    let current = true
    shoeScanApi
      .tickers(picked)
      .then((result) => current && setScope(result))
      .catch(() => current && setScope(null))
    return () => {
      current = false
    }
  }, [picked])

  function addSteps(steps: ShoeScanStep[]) {
    const rows = steps.flatMap((s) => s.rows)
    const errors = steps.flatMap((s) => s.errors)
    const { done, total, no_shoe_count } = steps[steps.length - 1]
    if (rows.length) gridRef.current?.api.applyTransaction({ add: rows })
    setRun((r) => ({
      ...r,
      done,
      total,
      withoutShoe: no_shoe_count,
      found: r.found + rows.length,
      errors: errors.length ? [...r.errors, ...errors] : r.errors,
    }))
  }

  function start() {
    const abort = new AbortController()
    abortRef.current = abort
    setRun({ ...NOT_RUN, running: true })
    gridRef.current?.api.setGridOption('rowData', [])
    setSelected((s) => ({ ...s, run: [] }))
    shoeScanApi
      .run(force, picked, directions, timeframes, abort.signal, addSteps)
      .then(() => setRun((r) => ({ ...r, running: false })))
      .catch((err: Error) =>
        setRun((r) => ({ ...r, running: false, failure: abort.signal.aborted ? 'Stopped' : err.message })),
      )
  }

  /** Save or remove rows; either way the API answers with everything now saved. */
  function change(request: Promise<SavedShoeRow[]>, failed: string, done?: () => void) {
    setSaving(true)
    setSavedError(null)
    request
      .then((rows) => {
        setSaved(rows)
        done?.()
      })
      .catch((err: Error) => setSavedError(`${failed}: ${err.message}`))
      .finally(() => setSaving(false))
  }

  const columnDefs = useMemo<ColDef<ShoeRow>[]>(
    () => [
      { field: 'ratio', headerName: 'Ratio', flex: 3.5, minWidth: 240 },
      {
        field: 'timeframe',
        headerName: 'Timeframe',
        flex: 0.9,
        minWidth: 110,
        valueFormatter: (p) => (p.value ? SHOE_TIMEFRAME_LABELS[p.value as ShoeTimeframe] : ''),
      },
      {
        field: 'direction',
        headerName: 'Direction',
        flex: 0.9,
        minWidth: 110,
        valueFormatter: (p) => (p.value === 'reverse' ? 'Reverse' : 'Forward'),
      },
      { field: 'has_shoe', headerName: 'Has shoe', flex: 0.9, minWidth: 110, cellDataType: 'boolean' },
      { field: 'shoe_count', headerName: 'Shoes', flex: 0.7, minWidth: 90 },
      {
        headerName: 'Latest shoe',
        field: 'latest_end',
        flex: 1.8,
        minWidth: 210,
        filter: false,
        valueFormatter: (p) => (p.data ? `${formatDay(p.data.latest_start)} – ${formatDay(p.data.latest_end)}` : ''),
      },
      { field: 'latest_status', headerName: 'Status', flex: 1, minWidth: 110 },
      {
        field: 'latest_score',
        headerName: 'Score',
        flex: 0.7,
        minWidth: 90,
        valueFormatter: (p) => (p.value == null ? '' : p.value.toFixed(0)),
      },
      {
        headerName: '',
        colId: 'open',
        sortable: false,
        filter: false,
        resizable: false,
        width: 100,
        cellRenderer: (p: ICellRendererParams<ShoeRow>) =>
          p.data && (
            <button
              type="button"
              className="shoe-open"
              aria-label={`Open ${p.data.ratio} ${p.data.timeframe} ${p.data.direction}`}
              onClick={() => setOpen(p.data!)}
            >
              Open
            </button>
          ),
      },
    ],
    [],
  )

  const savedColumnDefs = useMemo<ColDef<SavedShoeRow>[]>(() => {
    const columns = columnDefs as ColDef<SavedShoeRow>[]
    const savedOn: ColDef<SavedShoeRow> = {
      field: 'saved_at',
      headerName: 'Saved',
      flex: 1,
      minWidth: 120,
      filter: false,
      valueFormatter: (p) => (p.value == null ? '' : new Date(p.value * 1000).toLocaleDateString(undefined, { dateStyle: 'medium' })),
    }
    return [...columns.slice(0, -1), savedOn, columns[columns.length - 1]]
  }, [columnDefs])

  const gridTheme = useMemo(
    () => compactGridTheme(theme),
    [theme],
  )

  // Rounded down, so it says 100 only once everything is done.
  const percent = run.total ? Math.floor((run.done / run.total) * 1000) / 10 : 0

  return (
    <section className="shoes-page">
      <header>
        <div className="shoe-tabs" role="tablist" aria-label="Shoes">
          {(['run', 'saved'] as const).map((t) => (
            <button
              key={t}
              type="button"
              role="tab"
              aria-selected={tab === t}
              className={tab === t ? 'active' : ''}
              onClick={() => setTab(t)}
            >
              {t === 'run' ? 'Run' : `Saved (${saved.length.toLocaleString()})`}
            </button>
          ))}
        </div>
        <input
          type="search"
          className="shoe-search"
          placeholder="Search tickers, e.g. ttd/app rklb 1w"
          aria-label="Search shoes"
          title="Tickers in any order. Put a slash between those above and below the line; add 1D or 1W for one timeframe."
          value={searchText}
          onChange={(e) => setSearchText(e.target.value)}
        />
      </header>

      <div className="shoe-picks" role="group" aria-label="Show only ratios with these tickers">
        {pickable.map((t) => (
          <button
            key={t}
            type="button"
            className={picked.includes(t) ? 'active' : ''}
            aria-pressed={picked.includes(t)}
            title={`Scan only the ratios of the picked tickers, and show only those with ${t}. Pick two or more; none picks them all.`}
            onClick={() => setPicked((p) => (p.includes(t) ? p.filter((other) => other !== t) : [...p, t]))}
          >
            {t}
          </button>
        ))}
        {picked.length > 0 && (
          <button type="button" className="clear" onClick={() => setPicked([])}>
            Clear
          </button>
        )}
      </div>

      {savedError && (
        <p className="shoe-error" role="alert">
          {savedError}
        </p>
      )}

      <div className={`shoe-tab ${tab === 'run' ? '' : 'hidden'}`}>
        <div className="shoe-actions">
          <button
            type="button"
            className="shoe-run"
            onClick={run.running ? () => abortRef.current?.abort() : start}
            disabled={!run.running && ((tickers?.tickers.length ?? 0) < 2 || picked.length === 1 || directions.length === 0 || timeframes.length === 0)}
            title={
              picked.length === 1
                ? 'Pick at least two tickers, or none to use them all'
                : directions.length === 0
                  ? 'Pick a shoe direction'
                  : timeframes.length === 0
                    ? 'Pick a timeframe'
                    : undefined
            }
          >
            {run.running ? 'Stop' : 'Run scan'}
          </button>
          <div className="shoe-directions" role="group" aria-label="Shoe direction">
            {SHOE_DIRECTIONS.map((d) => (
              <button
                key={d}
                type="button"
                className={directions.includes(d) ? 'active' : ''}
                aria-pressed={directions.includes(d)}
                disabled={run.running}
                title={
                  d === 'forward'
                    ? 'Forward shoe: sharp rise, rounded top, drop, then a plateau to the right'
                    : 'Reverse shoe: the forward shoe flipped across the vertical axis'
                }
                onClick={() => setDirections((cur) => (cur.includes(d) ? cur.filter((x) => x !== d) : [...cur, d]))}
              >
                <ShoeIcon direction={d} />
                {d === 'forward' ? 'Forward' : 'Reverse'}
              </button>
            ))}
          </div>
          <div className="shoe-frames" role="group" aria-label="Timeframes to run">
            {SHOE_TIMEFRAMES.map((t) => (
              <button
                key={t}
                type="button"
                className={timeframes.includes(t) ? 'active' : ''}
                aria-pressed={timeframes.includes(t)}
                disabled={run.running}
                title={`Look for shoes on ${SHOE_TIMEFRAME_LABELS[t]} bars`}
                onClick={() => setTimeframes((cur) => (cur.includes(t) ? cur.filter((x) => x !== t) : [...cur, t]))}
              >
                {SHOE_TIMEFRAME_LABELS[t]}
              </button>
            ))}
          </div>
          <label title="Re-download every ticker from Yahoo instead of using the cache">
            <input type="checkbox" checked={force} disabled={run.running} onChange={(e) => setForce(e.target.checked)} />
            Force
          </label>
          <button
            type="button"
            className="shoe-select-action"
            disabled={saving || selected.run.length === 0}
            title="Tick rows to save them. The box in the header ticks them all."
            onClick={() =>
              change(shoeScanApi.save(selected.run), 'Not saved', () => gridRef.current?.api.deselectAll())
            }
          >
            Save selected{selected.run.length > 0 && ` (${selected.run.length.toLocaleString()})`}
          </button>
          {run.total > 0 && (
            <span>
              {run.found.toLocaleString()} with a shoe · {run.withoutShoe.toLocaleString()} without, hidden
            </span>
          )}
          {scope && (
            <span className="shoe-tickers" title={scope.tickers.join(', ')}>
              {scope.tickers.length} tickers · {scope.ratio_count.toLocaleString()} ratios × {timeframes.length}{' '}
              {timeframes.length === 1 ? 'timeframe' : 'timeframes'} × {directions.length} {directions.length === 1 ? 'direction' : 'directions'}
            </span>
          )}
        </div>

        {run.running && (
          <div className="shoe-progress">
            <span className="shoe-spinner" aria-hidden="true" />
            <div
              className="shoe-progress-track"
              role="progressbar"
              aria-label="Scan progress"
              aria-valuenow={percent}
              aria-valuemin={0}
              aria-valuemax={100}
            >
              <div style={{ width: `${percent}%` }} />
            </div>
            <strong>{percent.toFixed(1)}%</strong>
            <span>
              {run.done.toLocaleString()} of {run.total.toLocaleString()}
            </span>
          </div>
        )}

        {tickerError && (
          <p className="shoe-error" role="alert">
            Could not load the tickers: {tickerError}
          </p>
        )}
        {run.failure && (
          <p className="shoe-error" role="alert">
            {run.failure}
          </p>
        )}
        {run.errors.length > 0 && (
          <details className="shoe-error">
            <summary>
              {run.errors.length.toLocaleString()} left out
            </summary>
            {run.errors.slice(0, 200).map((e) => (
              <div key={e.name}>
                {e.name}: {e.message}
              </div>
            ))}
          </details>
        )}

        <div className="shoe-grid">
          <AgGridReact<ShoeRow>
            ref={gridRef}
            theme={gridTheme}
            onGridReady={openFilterOnHeaderDoubleClick}
            rowData={NO_ROWS}
            columnDefs={columnDefs}
            getRowId={(p) => `${p.data.ratio}:${p.data.timeframe}:${p.data.direction}`}
            defaultColDef={DEFAULT_COLUMN}
            isExternalFilterPresent={isSearching}
            doesExternalFilterPass={passesSearch}
            rowSelection={SELECTION}
            onSelectionChanged={(e) => setSelected((s) => ({ ...s, run: e.api.getSelectedRows() }))}
            overlayNoRowsTemplate="Press Run scan to look for shoes in every ratio."
          />
        </div>
      </div>

      <div className={`shoe-tab ${tab === 'saved' ? '' : 'hidden'}`}>
        <div className="shoe-actions">
          <button
            type="button"
            className="shoe-select-action"
            disabled={saving || selected.saved.length === 0}
            onClick={() => change(shoeScanApi.removeSaved(selected.saved.map((r) => r.id)), 'Not removed')}
          >
            Remove selected{selected.saved.length > 0 && ` (${selected.saved.length.toLocaleString()})`}
          </button>
        </div>
        <div className="shoe-grid">
          <AgGridReact<SavedShoeRow>
            ref={savedGridRef}
            theme={gridTheme}
            onGridReady={openFilterOnHeaderDoubleClick}
            rowData={saved}
            columnDefs={savedColumnDefs}
            getRowId={(p) => String(p.data.id)}
            defaultColDef={DEFAULT_COLUMN}
            isExternalFilterPresent={isSearching}
            doesExternalFilterPass={passesSearch}
            rowSelection={SELECTION}
            onSelectionChanged={(e) => setSelected((s) => ({ ...s, saved: e.api.getSelectedRows() }))}
            overlayNoRowsTemplate="Nothing saved yet. Tick rows on the Run tab and press Save selected."
          />
        </div>
      </div>

      {open && (
        <ShoeChartModal
          ratio={open.ratio}
          initialTimeframe={open.timeframe}
          direction={open.direction}
          theme={theme}
          patternSettingsVersion={patternSettingsVersion}
          onClose={() => setOpen(null)}
        />
      )}
    </section>
  )
}
