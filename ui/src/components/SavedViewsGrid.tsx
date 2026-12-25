import { useEffect, useMemo, useRef, useState } from 'react'
import {
  AllCommunityModule,
  ModuleRegistry,
  type ColDef,
  type ICellRendererParams,
  type RowDragEndEvent,
} from 'ag-grid-community'
import { AgGridReact } from 'ag-grid-react'
import type { SavedView } from '../api/savedViewApi'
import type { Theme } from '../types/theme'
import { compactGridTheme, openFilterOnHeaderDoubleClick } from './gridCompact'
import { formatTime, hasClock, matchesTicker, timeframeLabel } from './savedViewLabels'
import './SavedViewsGrid.css'

ModuleRegistry.registerModules([AllCommunityModule])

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
  const gridRef = useRef<AgGridReact<SavedView>>(null)
  const [search, setSearch] = useState('')
  useEffect(() => {
    gridRef.current?.api?.onFilterChanged()
  }, [search])

  const columnDefs = useMemo<ColDef<SavedView>[]>(
    () => [
      {
        field: 'interval',
        headerName: 'Timeframe',
        flex: 0.7,
        minWidth: 100,
        valueFormatter: (p) => (p.value ? timeframeLabel(p.value) : ''),
      },
      {
        field: 'ticker',
        headerName: 'Ticker',
        flex: 2.8,
        minWidth: 240,
        rowDrag: true,
        // A dual chart shows both inputs, and can be filtered by either.
        valueGetter: (p) => (p.data?.ticker2 ? `${p.data.ticker} → ${p.data.ticker2}` : p.data?.ticker),
      },
      { field: 'join_date', headerName: 'Join date', width: 100, minWidth: 100 },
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
        minWidth: 30 + 36 * panels.length, // a numbered button per chart
        flex: 1.1,
        cellRenderer: (p: ICellRendererParams<SavedView>) =>
          p.data && (
            <div className="saved-view-actions">
              {panels.map((panel, i) => {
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
              <button
                type="button"
                className="danger delete"
                title="Delete"
                aria-label="Delete"
                onClick={() => onDelete(p.data!)}
              />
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
      <div className="saved-views-header">
        <h2>Saved views</h2>
        <input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Filter by ticker"
          aria-label="Filter saved views by ticker"
        />
      </div>
      <AgGridReact<SavedView>
        ref={gridRef}
        // An outside filter keeps every row in the grid, so reordering still saves all of them.
        isExternalFilterPresent={() => search.trim() !== ''}
        doesExternalFilterPass={(node) => !!node.data && matchesTicker(node.data, search)}
        theme={gridTheme}
        onGridReady={openFilterOnHeaderDoubleClick}
        rowData={views}
        columnDefs={columnDefs}
        getRowId={(p) => String(p.data.id)}
        defaultColDef={{ sortable: false, filter: true, resizable: true, suppressHeaderFilterButton: true }}
        rowDragManaged
        onRowDragEnd={handleRowDragEnd}
        domLayout="autoHeight"
        overlayNoRowsTemplate="No saved views yet. Press Save on a chart to save its ticker, timeframe and window."
      />
    </section>
  )
}
