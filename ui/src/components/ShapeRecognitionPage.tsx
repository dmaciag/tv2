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
  shapeRecognitionApi,
  type RecognitionError,
  type RecognitionOptions,
  type RecognitionRow,
  type RecognitionStep,
  type SelfCheck,
} from '../api/shapeRecognitionApi'
import { CHART_OPTIONS } from '../types/shoeTimeframes'
import type { Theme } from '../types/theme'
import { Modal } from './Modal'
import { RecognitionChartModal } from './RecognitionChartModal'
import { COMPACT_COLUMN, compactGridTheme, openFilterOnHeaderDoubleClick } from './gridCompact'
import './ShapeRecognitionPage.css'

ModuleRegistry.registerModules([AllCommunityModule])

// Each folder in shape_images is one shape: its pictures, and a rules.md whose first heading names it.
const IMAGES = import.meta.glob<string>('../shape_images/*/*.{png,jpg,jpeg,webp}', {
  eager: true,
  import: 'default',
})
const RULES = import.meta.glob<string>('../shape_images/*/rules.md', {
  eager: true,
  query: '?raw',
  import: 'default',
})

interface ShapeImage {
  url: string
  caption: string
}

interface Shape {
  id: string
  name: string
  images: ShapeImage[]
}

const folderOf = (path: string) => path.split('/').at(-2)!

/** "2-child-shapes.png" reads as "Child shapes". */
function captionOf(path: string) {
  const words = path.split('/').at(-1)!.replace(/\.\w+$/, '').replace(/^\d+[-_ ]*/, '').replace(/[-_]+/g, ' ')
  return words.charAt(0).toUpperCase() + words.slice(1)
}

const SHAPES: Shape[] = [...new Set(Object.keys(IMAGES).map(folderOf))].sort().map((id) => {
  const rules = Object.entries(RULES).find(([path]) => folderOf(path) === id)?.[1] ?? ''
  return {
    id,
    name: rules.match(/^#\s+(.+)$/m)?.[1].trim() ?? id.replace(/[-_]+/g, ' '),
    images: Object.keys(IMAGES)
      .filter((path) => folderOf(path) === id)
      .sort()
      .map((path) => ({ url: IMAGES[path], caption: captionOf(path) })),
  }
})

const TIMEFRAME_LABELS = Object.fromEntries(CHART_OPTIONS.map((o) => [o.value, o.label]))
const DEFAULT_TIMEFRAMES = ['1d', '2d', '3d', '1wk', '2wk', '3wk']
const DEFAULT_COLUMN: ColDef = { sortable: true, filter: true, resizable: true, ...COMPACT_COLUMN }
const NO_ROWS: RecognitionRow[] = []
const NO_CHILDREN = { price: [], macd: [] }
const MAX_NUMERATORS = 2

const formatDay = (seconds: number) =>
  new Date(seconds * 1000).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC' })
const percent = (p: { value?: number | null }) => (p.value == null ? '' : `${p.value.toFixed(0)}%`)

interface Run {
  running: boolean
  done: number
  total: number
  found: number
  below: number
  errors: RecognitionError[]
  failure: string | null
}

const NOT_RUN: Run = { running: false, done: 0, total: 0, found: 0, below: 0, errors: [], failure: null }

interface Props {
  theme: Theme
}

export function ShapeRecognitionPage({ theme }: Props) {
  const [viewing, setViewing] = useState<Shape | null>(null)
  // The shapes switched off, so that every shape starts selected.
  const [skipped, setSkipped] = useState<Set<string>>(new Set())
  const [options, setOptions] = useState<RecognitionOptions | null>(null)
  const [optionsError, setOptionsError] = useState<string | null>(null)
  const [checks, setChecks] = useState<SelfCheck[] | null>(null)
  const [numerators, setNumerators] = useState<Set<string>>(new Set())
  const [picked, setPicked] = useState<Set<string>>(new Set()) // the denominators
  // Off: one composite numerator, and the shape forming now. On: every numerator on its own, at the start of each chart.
  const [historical, setHistorical] = useState(false)
  const [timeframes, setTimeframes] = useState<Set<string>>(new Set(DEFAULT_TIMEFRAMES))
  const [minSimilarity, setMinSimilarity] = useState(70)
  const [namesMustMatch, setNamesMustMatch] = useState(false)
  const [run, setRun] = useState<Run>(NOT_RUN)
  const [open, setOpen] = useState<RecognitionRow | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  // Rows are added to the grid directly: there can be too many to hand it the whole list on every update.
  const gridRef = useRef<AgGridReact<RecognitionRow>>(null)

  useEffect(() => {
    shapeRecognitionApi
      .options()
      .then((o) => {
        setOptions(o)
        setPicked(new Set(o.stocks.map((s) => s.ticker))) // all of them, to start
      })
      .catch((err: Error) => setOptionsError(err.message))
    shapeRecognitionApi
      .selfCheck()
      .then(setChecks)
      .catch(() => setChecks([]))
    return () => abortRef.current?.abort()
  }, [])

  const allPicked = !!options && picked.size === options.stocks.length
  const allNumerators = !!options && numerators.size === options.stocks.length
  // A numerator ticker is not also divided by.
  const baskets = (n: number) => n + (n * (n - 1)) / 2
  const below = [...picked].filter((t) => !numerators.has(t)).length
  const ratioCount = !numerators.size
    ? 0
    : historical // each numerator over the denominators other than itself
      ? [...numerators].reduce((sum, n) => sum + baskets(picked.size - (picked.has(n) ? 1 : 0)), 0)
      : baskets(below)

  function changeHistorical(on: boolean) {
    setHistorical(on)
    // Without historical the numerator is one composite of a few tickers: keep the first of those picked.
    if (!on) setNumerators((p) => new Set([...p].slice(0, MAX_NUMERATORS)))
  }
  const numeratorName = (options?.stocks ?? [])
    .filter((s) => numerators.has(s.ticker))
    .map((s) => (numerators.size > 1 ? `${s.label}^0.5` : s.label))
    .join(' × ')
  const runFor = (options?.timeframes ?? []).filter((t) => timeframes.has(t))
  const shapesFor = (options?.shapes ?? []).map((s) => s.id).filter((id) => !skipped.has(id))

  function addSteps(steps: RecognitionStep[]) {
    const rows = steps.flatMap((s) => s.rows)
    const errors = steps.flatMap((s) => s.errors)
    const { done, total, below_count } = steps[steps.length - 1]
    if (rows.length) gridRef.current?.api.applyTransaction({ add: rows })
    setRun((r) => ({
      ...r,
      done,
      total,
      below: below_count,
      found: r.found + rows.length,
      errors: errors.length ? [...r.errors, ...errors] : r.errors,
    }))
  }

  function start() {
    const abort = new AbortController()
    abortRef.current = abort
    setRun({ ...NOT_RUN, running: true })
    gridRef.current?.api.setGridOption('rowData', [])
    shapeRecognitionApi
      .run(
        {
          numerators: [...numerators],
          denominators: [...picked],
          timeframes: runFor,
          shapes: shapesFor,
          min_similarity: minSimilarity,
          historical,
        },
        abort.signal,
        addSteps,
      )
      .then(() => setRun((r) => ({ ...r, running: false })))
      .catch((err: Error) =>
        setRun((r) => ({ ...r, running: false, failure: abort.signal.aborted ? 'Stopped' : err.message })),
      )
  }

  const isFiltering = useCallback(() => namesMustMatch, [namesMustMatch])
  const passesFilter = useCallback((node: IRowNode<RecognitionRow>) => !!node.data?.macd_names_match, [])
  useEffect(() => {
    gridRef.current?.api?.onFilterChanged()
  }, [namesMustMatch])

  const columnDefs = useMemo<ColDef<RecognitionRow>[]>(
    () => [
      { field: 'ratio', headerName: 'Ratio', flex: 2.5, minWidth: 220, pinned: 'left' },
      {
        field: 'timeframe',
        headerName: 'TF',
        width: 80,
        valueFormatter: (p) => TIMEFRAME_LABELS[p.value as string] ?? p.value,
        comparator: (a: string, b: string) => CHART_OPTIONS.findIndex((o) => o.value === a) - CHART_OPTIONS.findIndex((o) => o.value === b),
      },
      {
        field: 'level',
        headerName: 'Level',
        width: 110,
        headerTooltip: "Denoised: compared with the shape at its higher timeframe. Granular: at its lower one. The ratio's TF is the one with about as many bars.",
        valueFormatter: (p) => (p.value === 'granular' ? 'Granular' : 'Denoised'),
      },
      { field: 'shape_name', headerName: 'Shape', flex: 1.6, minWidth: 180 },
      { field: 'shape_timeframe', headerName: 'Shape TF', width: 100, valueFormatter: (p) => TIMEFRAME_LABELS[p.value as string] ?? p.value },
      { field: 'similarity', headerName: 'Similarity', width: 110, sort: 'desc', valueFormatter: percent },
      {
        headerName: 'Shape',
        children: [
          { field: 'price', headerName: 'Price', width: 90, valueFormatter: percent },
          { field: 'macd', headerName: 'MACD', width: 90, valueFormatter: percent },
          { field: 'rough', headerName: 'Rough', width: 90, valueFormatter: percent, headerTooltip: 'How alike the two are in bar-to-bar noise' },
        ],
      },
      {
        headerName: 'Child shapes',
        children: [
          { field: 'child_price', headerName: 'Price', width: 90, valueFormatter: percent },
          { field: 'child_macd', headerName: 'MACD', width: 90, valueFormatter: percent },
        ],
      },
      {
        field: 'names_alike',
        headerName: 'Names alike',
        width: 120,
        headerTooltip: "Of the whole shape's and its children's names, on price and MACD, how many swing like the example's",
        valueFormatter: (p) => (p.data ? `${p.data.names_alike} of ${p.data.names_total}` : ''),
      },
      { field: 'macd_names_match', headerName: 'MACD names match', width: 140, cellDataType: 'boolean' },
      { field: 'macd_name', headerName: 'MACD shape', flex: 1.6, minWidth: 180 },
      { field: 'macd_children', headerName: 'MACD children', flex: 2.2, minWidth: 240 },
      { field: 'price_name', headerName: 'Price shape', flex: 1.6, minWidth: 170 },
      { field: 'price_children', headerName: 'Price children', flex: 2.2, minWidth: 240 },
      {
        headerName: 'Dates',
        field: 'end',
        minWidth: 210,
        filter: false,
        valueFormatter: (p) => (p.data ? `${formatDay(p.data.start)} – ${formatDay(p.data.end)}` : ''),
      },
      { field: 'bars', headerName: 'Bars', width: 80 },
      {
        field: 'span',
        headerName: 'Range',
        minWidth: 230,
        headerTooltip: 'Historical: the first bar to the bottom before the boom. Else the whole chart.',
        valueFormatter: (p) =>
          !p.data
            ? ''
            : p.data.span === 'history'
              ? `to the bottom ${formatDay(p.data.bottom!)}, boom ${formatDay(p.data.boom!)}`
              : 'the whole chart',
      },
      { field: 'bars_ago', headerName: 'Bars ago', width: 100 },
      {
        headerName: '',
        colId: 'open',
        sortable: false,
        filter: false,
        resizable: false,
        width: 90,
        pinned: 'right',
        cellRenderer: (p: ICellRendererParams<RecognitionRow>) =>
          p.data && (
            <button type="button" className="recognition-open" onClick={() => setOpen(p.data!)}>
              Open
            </button>
          ),
      },
    ],
    [],
  )

  const gridTheme = useMemo(() => compactGridTheme(theme), [theme])
  // Rounded down, so it says 100 only once everything is done.
  const progress = run.total ? Math.floor((run.done / run.total) * 1000) / 10 : 0
  const openChildren = options?.shapes.find((s) => s.id === open?.shape)?.children ?? NO_CHILDREN

  return (
    <div className="shape-recognition">
      <header>
        <label
          className="recognition-historical"
          title="Off: one numerator (or a composite of two) and the shape forming now. On: every numerator picked, each on its own, looking for the shapes at the start of each chart, before its boom."
        >
          <input
            type="checkbox"
            checked={historical}
            disabled={run.running}
            onChange={(e) => changeHistorical(e.target.checked)}
          />
          Historical
        </label>
        <div className="recognition-stocks" role="group" aria-label="Numerators">
          <span className="recognition-label">
            {historical ? 'Numerators' : `Numerators (up to ${MAX_NUMERATORS}, as one composite)`}
          </span>
          {historical && (
            <label>
              <input
                type="checkbox"
                checked={allNumerators}
                disabled={!options || run.running}
                onChange={() => setNumerators(allNumerators ? new Set() : new Set(options!.stocks.map((s) => s.ticker)))}
              />
              Select all
            </label>
          )}
          {options?.stocks.map((s) => (
            <label key={s.ticker} title={s.name}>
              <input
                type="checkbox"
                checked={numerators.has(s.ticker)}
                disabled={run.running || (!historical && !numerators.has(s.ticker) && numerators.size >= MAX_NUMERATORS)}
                onChange={() =>
                  setNumerators((p) => {
                    const next = new Set(p)
                    if (next.has(s.ticker)) next.delete(s.ticker)
                    else next.add(s.ticker)
                    return next
                  })
                }
              />
              {s.label}
            </label>
          ))}
        </div>
        <div className="recognition-stocks" role="group" aria-label="Denominators">
          <span className="recognition-label">Denominators</span>
          <label>
            <input
              type="checkbox"
              checked={allPicked}
              disabled={!options || run.running}
              onChange={() => setPicked(allPicked ? new Set() : new Set(options!.stocks.map((s) => s.ticker)))}
            />
            Select all
          </label>
          {options?.stocks.map((s) => (
            <label key={s.ticker} title={s.name}>
              <input
                type="checkbox"
                checked={picked.has(s.ticker)}
                disabled={run.running}
                onChange={() =>
                  setPicked((p) => {
                    const next = new Set(p)
                    if (next.has(s.ticker)) next.delete(s.ticker)
                    else next.add(s.ticker)
                    return next
                  })
                }
              />
              {s.label}
            </label>
          ))}
        </div>
      </header>

      <div className="shape-list">
        {SHAPES.map((shape, i) => (
          <div key={shape.id} className="shape-item">
            <button
              type="button"
              className="shape-card"
              onClick={() => setViewing(shape)}
              title={`${shape.name}: open its pictures`}
            >
              <img src={shape.images[0].url} alt={shape.name} />
              <span>{shape.name}</span>
              <SelfCheckLine checks={checks?.filter((c) => c.shape === shape.name) ?? null} />
            </button>
            <button
              type="button"
              className="shape-number"
              aria-pressed={!skipped.has(shape.id)}
              aria-label={`Recognize ${shape.name}`}
              title={skipped.has(shape.id) ? 'Not looked for: click to select' : 'Looked for: click to unselect'}
              disabled={run.running}
              onClick={() =>
                setSkipped((p) => {
                  const next = new Set(p)
                  if (next.has(shape.id)) next.delete(shape.id)
                  else next.add(shape.id)
                  return next
                })
              }
            >
              {i + 1}
            </button>
          </div>
        ))}
        {SHAPES.length === 0 && <p>No shapes yet. Add a folder to ui/src/shape_images.</p>}
      </div>

      <div className="recognition-timeframes" role="group" aria-label="Timeframes to run for">
        <span className="recognition-label">Timeframes</span>
        {options?.timeframes.map((t) => (
          <button
            key={t}
            type="button"
            className={timeframes.has(t) ? 'active' : ''}
            aria-pressed={timeframes.has(t)}
            disabled={run.running}
            onClick={() =>
              setTimeframes((ts) => {
                const next = new Set(ts)
                if (next.has(t)) next.delete(t)
                else next.add(t)
                return next
              })
            }
          >
            {TIMEFRAME_LABELS[t] ?? t}
          </button>
        ))}
        {options && (
          <button
            type="button"
            className="recognition-all"
            disabled={run.running}
            onClick={() => setTimeframes(new Set(timeframes.size === options.timeframes.length ? [] : options.timeframes))}
          >
            {timeframes.size === options.timeframes.length ? 'None' : 'All'}
          </button>
        )}
      </div>

      <div className="recognition-actions">
        <button
          type="button"
          className="recognition-run"
          onClick={run.running ? () => abortRef.current?.abort() : start}
          disabled={!run.running && (ratioCount === 0 || runFor.length === 0 || shapesFor.length === 0)}
        >
          {run.running ? 'Stop' : 'Run'}
        </button>
        <span className="recognition-for">
          Running for: {shapesFor.length} of {options?.shapes.length ?? 0} shapes ·{' '}
          {!numerators.size
            ? 'pick a numerator'
            : historical
              ? `${numerators.size} numerators, each over the denominators, in history`
              : `${numeratorName} over ${below} denominators, forming now`}{' '}
          ·{' '}
          {ratioCount.toLocaleString()} ratios × {runFor.length} timeframes
          {runFor.length > 0 && ` (${runFor.map((t) => TIMEFRAME_LABELS[t] ?? t).join(', ')})`}
        </span>
        <label title="Matches less alike than this are not sent to the page">
          Min similarity
          <input
            type="number"
            min={0}
            max={100}
            value={minSimilarity}
            disabled={run.running}
            onChange={(e) => setMinSimilarity(Number(e.target.value))}
          />
          %
        </label>
        <label title="Show only matches whose MACD shape and every MACD child shape swing like the example's">
          <input type="checkbox" checked={namesMustMatch} onChange={(e) => setNamesMustMatch(e.target.checked)} />
          MACD names must match
        </label>
        {run.total > 0 && (
          <span>
            {run.found.toLocaleString()} found · {run.below.toLocaleString()} under {minSimilarity}%, hidden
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
      {run.errors.length > 0 && (
        <details className="recognition-error">
          <summary>{run.errors.length.toLocaleString()} left out</summary>
          {run.errors.slice(0, 200).map((e) => (
            <div key={e.name}>
              {e.name}: {e.message}
            </div>
          ))}
        </details>
      )}

      <div className="recognition-grid">
        <AgGridReact<RecognitionRow>
          ref={gridRef}
          theme={gridTheme}
          onGridReady={openFilterOnHeaderDoubleClick}
          rowData={NO_ROWS}
          columnDefs={columnDefs}
          getRowId={(p) => `${p.data.ratio}:${p.data.timeframe}`}
          defaultColDef={DEFAULT_COLUMN}
          isExternalFilterPresent={isFiltering}
          doesExternalFilterPass={passesFilter}
          onRowDoubleClicked={(e) => e.data && setOpen(e.data)}
          overlayNoRowsTemplate="Press Run to find, in every ratio, the stretch most like each shape."
        />
      </div>

      {viewing && (
        <Modal label={viewing.name} onClose={() => setViewing(null)}>
          <div className="shape-viewer">
            <h3>{viewing.name}</h3>
            <div className="shape-viewer-images">
              {viewing.images.map((image) => (
                <figure key={image.url}>
                  <img src={image.url} alt={`${viewing.name}: ${image.caption}`} />
                  <figcaption>{image.caption}</figcaption>
                </figure>
              ))}
            </div>
          </div>
        </Modal>
      )}
      {open && (
        <RecognitionChartModal row={open} childNames={openChildren} theme={theme} onClose={() => setOpen(null)} />
      )}
    </div>
  )
}

/** Whether a shape's own examples are found again under the global rules. */
function SelfCheckLine({ checks }: { checks: SelfCheck[] | null }) {
  if (checks === null) return <small className="self-check">Checking itself…</small>
  if (!checks.length) return <small className="self-check">No examples to check</small>
  const found = checks.filter((c) => c.found).length
  return (
    <small
      className={`self-check ${found === checks.length ? 'ok' : 'bad'}`}
      title={checks.map((c) => `${c.ratio} ${TIMEFRAME_LABELS[c.timeframe] ?? c.timeframe}: ${c.message}`).join('\n')}
    >
      {found === checks.length ? '✓' : '✕'} Finds itself: {found} of {checks.length}
    </small>
  )
}
