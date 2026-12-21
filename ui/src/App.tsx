import { useCallback, useEffect, useLayoutEffect, useMemo, useState } from 'react'
import type { ChartRef } from './api/chartStateApi'
import { fibApi, type FibLevel } from './api/fibApi'
import { savedViewApi, type SavedView, type SavedViewInput } from './api/savedViewApi'
import { ChartPanel, type OpenRequest } from './components/ChartPanel'
import { FibConfigModal } from './components/FibConfigModal'
import { Modal } from './components/Modal'
import { NavMenu, type PageId } from './components/NavMenu'
import { PatternConfigModal } from './components/PatternConfigModal'
import { SavedViewsGrid } from './components/SavedViewsGrid'
import { ShapeRecognitionPage } from './components/ShapeRecognitionPage'
import { ShapesPage } from './components/ShapesPage'
import { ShoesPage } from './components/ShoesPage'
import { applyTheme, initialTheme, saveTheme, type Theme } from './types/theme'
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
  const [page, setPage] = useState<PageId>('charts')
  const [theme, setTheme] = useState<Theme>(initialTheme)
  useLayoutEffect(() => applyTheme(theme), [theme])
  const toggleTheme = () => {
    const next = theme === 'dark' ? 'light' : 'dark'
    setTheme(next)
    saveTheme(next)
  }
  const [views, setViews] = useState<SavedView[]>([])
  const [showViews, setShowViews] = useState(false) // hidden unless asked for
  const [openRequests, setOpenRequests] = useState<Record<string, OpenRequest>>({})
  const [chartCount, setChartCount] = useState(DEFAULT_CHART_COUNT)
  const [selectedPanel, setSelectedPanel] = useState(PANELS[0].id)
  const [fibLevels, setFibLevels] = useState<FibLevel[]>([])
  const [configuringFib, setConfiguringFib] = useState(false)
  const openFibConfig = useCallback(() => setConfiguringFib(true), [])
  const [configuringPatterns, setConfiguringPatterns] = useState(false)
  const openPatternConfig = useCallback(() => setConfiguringPatterns(true), [])
  const [patternSettingsVersion, setPatternSettingsVersion] = useState(0) // raised to make every chart scan again
  const [fibSaveError, setFibSaveError] = useState<string | null>(null)
  /** Show the levels the server now holds, or say that the change did not reach it. */
  const storeFibLevels = (saving: Promise<{ levels: FibLevel[] }>) => {
    saving
      .then((result) => {
        setFibLevels(result.levels)
        setFibSaveError(null)
      })
      .catch((err: Error) => setFibSaveError(err.message))
  }
  useEffect(() => {
    fibApi
      .get()
      .then((result) => setFibLevels(result.levels))
      .catch(() => {})
  }, [])
  const shownPanels = useMemo(() => PANELS.slice(0, chartCount), [chartCount])

  const changeLayout = useCallback((count: number) => {
    setChartCount(count)
    // A closed panel forgets the saved view it was told to open, so it comes back showing its own last chart.
    const keep = new Set(PANELS.slice(0, count).map((p) => p.id))
    setSelectedPanel((id) => (keep.has(id) ? id : PANELS[0].id))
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

  const [defaults, setDefaults] = useState<Record<string, number>>({})
  useEffect(() => {
    savedViewApi.defaults().then(setDefaults).catch(() => {})
  }, [])
  const setDefault = useCallback((panelId: string, viewId: number | null) => {
    savedViewApi.setDefault(panelId, viewId).then(setDefaults).catch(() => {})
  }, [])

  const openView = useCallback((view: SavedView, panelId: string) => {
    setShowViews(false) // out of the way of the chart it was opened in
    setSelectedPanel(panelId)
    // Opening into a chart that isn't on screen brings it in.
    setChartCount((count) => Math.max(count, PANELS.findIndex((p) => p.id === panelId) + 1))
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
      <NavMenu current={page} onChange={setPage} />
      {/* The pages stay in place, so charts keep their position and a scan its results. */}
      <div className="pages">
        <div className={`page ${page === 'charts' ? '' : 'hidden'}`}>
          <div className="workspace">
            <div className="layout-bar">
              <button type="button" className="saved-views-toggle" onClick={() => setShowViews(true)}>
                Show saved views
              </button>
              <button type="button" className="fib-config-toggle" onClick={openFibConfig} title="Fib level configuration">
                +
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
                  selected={page === 'charts' && panel.id === selectedPanel}
                  onSelect={setSelectedPanel}
                  fibLevels={fibLevels}
                  onConfigureFib={openFibConfig}
                  patternSettingsVersion={patternSettingsVersion}
                  onConfigurePatterns={openPatternConfig}
                  theme={theme}
                  onToggleTheme={toggleTheme}
                />
              ))}
            </div>
          </div>
        </div>
        <div className={`page ${page === 'shoes' ? '' : 'hidden'}`}>
          <ShoesPage theme={theme} patternSettingsVersion={patternSettingsVersion} />
        </div>
        <div className={`page ${page === 'shapes' ? '' : 'hidden'}`}>
          <ShapesPage theme={theme} />
        </div>
        <div className={`page ${page === 'shape-recognition' ? '' : 'hidden'}`}>
          <ShapeRecognitionPage theme={theme} />
        </div>
      </div>
      {configuringFib && (
        <FibConfigModal
          levels={fibLevels}
          saveError={fibSaveError}
          onChange={(levels) => {
            setFibLevels(levels)
            storeFibLevels(fibApi.save(levels))
          }}
          onReset={() => storeFibLevels(fibApi.reset())}
          onClose={() => setConfiguringFib(false)}
        />
      )}
      {configuringPatterns && (
        <PatternConfigModal
          onSaved={() => setPatternSettingsVersion((v) => v + 1)}
          onClose={() => setConfiguringPatterns(false)}
        />
      )}
      {showViews && (
        <Modal label="Saved views" onClose={() => setShowViews(false)}>
          <SavedViewsGrid
            theme={theme}
            views={views}
            panels={PANELS}
            defaults={defaults}
            onSetDefault={setDefault}
            onOpen={openView}
            onDelete={deleteView}
            onReorder={reorderViews}
          />
        </Modal>
      )}
    </main>
  )
}

export default App
