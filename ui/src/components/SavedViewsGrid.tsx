import { useMemo } from 'react'
import {
  AllCommunityModule,
  ModuleRegistry,
  type ColDef,
  type ICellRendererParams,
  type RowDragEndEvent,
} from 'ag-grid-community'
import { AgGridReact } from 'ag-grid-react'
import type { SavedView } from '../api/savedViewApi'
import {
  INTERVAL_LABELS,
  INTRADAY_TIMEFRAMES,
  isSynthetic,
  SYNTHETIC_BY_VALUE,
  type ChartTimeframe,
} from '../types/candle'
import type { Theme } from '../types/theme'
import { compactGridTheme, openFilterOnHeaderDoubleClick } from './gridCompact'
import './SavedViewsGrid.css'

ModuleRegistry.registerModules([AllCommunityModule])

// Only the first two charts can be given a default view.
const DEFAULTABLE = 2


function timeframeLabel(tf: ChartTimeframe) {
  return isSynthetic(tf) ? `${SYNTHETIC_BY_VALUE[tf].label} (synthetic)` : INTERVAL_LABELS[tf]
}

function hasClock(tf: ChartTimeframe) {
  return INTRADAY_TIMEFRAMES.has(isSynthetic(tf) ? SYNTHETIC_BY_VALUE[tf].base : tf)
}

function formatTime(seconds: number, withClock: boolean) {
  return new Date(seconds * 1000).toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    ...(withClock && { hour: '2-digit', minute: '2-digit' }),
    timeZone: 'UTC',
  })
}

interface Props {
  theme: Theme
  views: SavedView[]
  panels: { id: string; label: string }[]
  onOpen: (view: SavedView, panelId: string) => void
  /** Saved view id each panel opens with on page load. */
  defaults: Record<string, number>
  onSetDefault: (panelId: string, viewId: number | null) => void
  onDelete: (view: SavedView) => void
  onReorder: (ids: number[]) => void
}

export function SavedViewsGrid({ theme, views, panels, onOpen, onDelete, onReorder, defaults, onSetDefault }: Props) {
  const columnDefs = useMemo<ColDef<SavedView>[]>(
    () => [
      {
        field: 'ticker',
        headerName: 'Ticker',
        flex: 1.4,
        minWidth: 120,
        rowDrag: true,
        // A dual chart shows both inputs, and can be filtered by either.
        valueGetter: (p) => (p.data?.ticker2 ? `${p.data.ticker} → ${p.data.ticker2}` : p.data?.ticker),
      },
      { field: 'join_date', headerName: 'Join date', flex: 0.9, minWidth: 110 },
      {
        field: 'interval',
        headerName: 'Timeframe',
        flex: 1,
        minWidth: 110,
        valueFormatter: (p) => (p.value ? timeframeLabel(p.value) : ''),
      },
      {
        field: 'from',
        headerName: 'From',
        flex: 1.2,
        minWidth: 130,
        valueFormatter: (p) => (p.data ? formatTime(p.data.from, hasClock(p.data.interval)) : ''),
      },
      {
        field: 'to',
        headerName: 'To',
        flex: 1.2,
        minWidth: 130,
        valueFormatter: (p) => (p.data ? formatTime(p.data.to, hasClock(p.data.interval)) : ''),
      },
      {
        field: 'updated_at',
        headerName: 'Saved',
        flex: 1.4,
        minWidth: 160,
        valueFormatter: (p) =>
          p.value
            ? new Date(/Z|[+-]\d\d:?\d\d$/.test(p.value) ? p.value : `${p.value}Z`).toLocaleString()
            : '',
      },
      {
        headerName: 'Default on load',
        colId: 'default',
        sortable: false,
        filter: false,
        minWidth: 130,
        flex: 0.9,
        cellRenderer: (p: ICellRendererParams<SavedView>) =>
          p.data && (
            <div className="saved-view-actions">
              {panels.slice(0, DEFAULTABLE).map((panel, i) => {
                const on = defaults[panel.id] === p.data!.id
                return (
                  <button
                    key={panel.id}
                    type="button"
                    className={`open-in ${on ? 'on' : ''}`}
                    aria-pressed={on}
                    title={
                      on
                        ? `Chart ${i + 1} opens with this. Click to stop.`
                        : `Open this in chart ${i + 1} when the page loads`
                    }
                    onClick={() => onSetDefault(panel.id, on ? null : p.data!.id)}
                  >
                    {i + 1}
                  </button>
                )
              })}
            </div>
          ),
      },
      {
        headerName: 'Open in',
        colId: 'actions',
        sortable: false,
        filter: false,
        resizable: false,
        minWidth: 110 + 36 * panels.length, // a numbered button per chart, plus Delete
        flex: 1.6,
        cellRenderer: (p: ICellRendererParams<SavedView>) =>
          p.data && (
            <div className="saved-view-actions">
              {panels.map((panel, i) => (
                <button
                  key={panel.id}
                  type="button"
                  className="open-in"
                  title={`Open in chart ${i + 1}`}
                  onClick={() => onOpen(p.data!, panel.id)}
                >
                  {i + 1}
                </button>
              ))}
              <button type="button" className="danger" onClick={() => onDelete(p.data!)}>
                Delete
              </button>
            </div>
          ),
      },
    ],
    [panels, onOpen, onDelete, defaults, onSetDefault],
  )

  const gridTheme = useMemo(
    () => compactGridTheme(theme),
    [theme],
  )

  function handleRowDragEnd(e: RowDragEndEvent<SavedView>) {
    const ids: number[] = []
    e.api.forEachNode((node) => node.data && ids.push(node.data.id))
    onReorder(ids)
  }

  return (
    <section className="saved-views">
      <h2>Saved views</h2>
      <AgGridReact<SavedView>
        theme={gridTheme}
        onGridReady={openFilterOnHeaderDoubleClick}
        rowData={views}
        columnDefs={columnDefs}
        getRowId={(p) => String(p.data.id)}
        defaultColDef={{ sortable: false, filter: true, resizable: true, suppressHeaderFilterButton: true }}
        rowDragManaged
        onRowDragEnd={handleRowDragEnd}
        domLayout="autoHeight"
        overlayNoRowsTemplate="No saved views yet. Press Add on a chart to save its ticker, timeframe and window."
      />
    </section>
  )
}
