import { useCallback, useEffect, useMemo, useState } from 'react'
import type { ChartRef } from './api/chartStateApi'
import { savedViewApi, type SavedView, type SavedViewInput } from './api/savedViewApi'
import { ChartPanel, type OpenRequest } from './components/ChartPanel'
import { SavedViewsGrid } from './components/SavedViewsGrid'
import './App.css'

const LEFT_DEFAULT: ChartRef = { ticker: 'MSFT', interval: '1wk' }
const RIGHT_DEFAULT: ChartRef = { ticker: 'AAPL', interval: '1wk' }
const THIRD_DEFAULT: ChartRef = { ticker: 'NVDA', interval: '1wk' }
const FOURTH_DEFAULT: ChartRef = { ticker: 'GOOGL', interval: '1wk' }

const PANELS = [
  { id: 'left', label: 'Open 1', defaultChart: LEFT_DEFAULT },
  { id: 'right', label: 'Open 2', defaultChart: RIGHT_DEFAULT },
  { id: 'third', label: 'Open 3', defaultChart: THIRD_DEFAULT },
  { id: 'fourth', label: 'Open 4', defaultChart: FOURTH_DEFAULT },
]

const DEFAULT_CHART_COUNT = 2

function App() {
  const [views, setViews] = useState<SavedView[]>([])
  const [showViews, setShowViews] = useState(false) // hidden unless asked for
  const [openRequests, setOpenRequests] = useState<Record<string, OpenRequest>>({})
  const [chartCount, setChartCount] = useState(DEFAULT_CHART_COUNT)
  const shownPanels = useMemo(() => PANELS.slice(0, chartCount), [chartCount])

  const changeLayout = useCallback((count: number) => {
    setChartCount(count)
    // A closed panel forgets the saved view it was told to open, so it comes back showing its own last chart.
    const keep = new Set(PANELS.slice(0, count).map((p) => p.id))
    setOpenRequests((prev) => Object.fromEntries(Object.entries(prev).filter(([id]) => keep.has(id))))
  }, [])

  const refreshViews = useCallback(
    () =>
      savedViewApi
        .list()
        .then(setViews)
        .catch(() => {}),
    [],
  )

  useEffect(() => {
    refreshViews()
  }, [refreshViews])

  const saveView = useCallback(
    (view: SavedViewInput) => savedViewApi.save(view).then(refreshViews),
    [refreshViews],
  )

  const openView = useCallback((view: SavedView, panelId: string) => {
    setOpenRequests((prev) => ({
      ...prev,
      [panelId]: { view, nonce: (prev[panelId]?.nonce ?? 0) + 1 },
    }))
  }, [])

  const deleteView = useCallback(
    (view: SavedView) => {
      setViews((prev) => prev.filter((v) => v.id !== view.id))
      savedViewApi.remove(view.id).catch(refreshViews)
    },
    [refreshViews],
  )

  const reorderViews = useCallback(
    (ids: number[]) => {
      setViews((prev) => {
        const byId = new Map(prev.map((v) => [v.id, v]))
        return ids.flatMap((id) => byId.get(id) ?? [])
      })
      savedViewApi.reorder(ids).then(setViews).catch(refreshViews)
    },
    [refreshViews],
  )

  return (
    <main>
      <div className="workspace">
        <div className="layout-bar">
          <button type="button" className="saved-views-toggle" onClick={() => setShowViews((v) => !v)}>
            {showViews ? 'Hide saved views' : 'Show saved views'}
          </button>
          <label>
            Layout
            <select value={chartCount} onChange={(e) => changeLayout(Number(e.target.value))}>
              {PANELS.map((_, i) => (
                <option key={i} value={i + 1}>
                  {i + 1} {i === 0 ? 'chart' : 'charts'}
                </option>
              ))}
            </select>
          </label>
        </div>
        <div className={`chart-grid charts-${chartCount}`}>
          {shownPanels.map((panel) => (
            <ChartPanel
              key={panel.id}
              panelId={panel.id}
              label={panel.label}
              defaultChart={panel.defaultChart}
              openRequest={openRequests[panel.id] ?? null}
              onSaveView={saveView}
              savedViews={views}
            />
          ))}
        </div>
      </div>
      {showViews && (
        <SavedViewsGrid
          views={views}
          panels={shownPanels}
          onOpen={openView}
          onDelete={deleteView}
          onReorder={reorderViews}
        />
      )}
    </main>
  )
}

export default App
