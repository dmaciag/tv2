import { useCallback, useEffect, useLayoutEffect, useMemo, useState } from 'react'
import { chartMatchingApi, type MatchChart, type MatchResult } from './api/chartMatchingApi'
import type { ChartRef } from './api/chartStateApi'
import { fibApi, type FibLevel } from './api/fibApi'
import { savedViewApi, type SavedView, type SavedViewInput } from './api/savedViewApi'
import { ChartPanel, type OpenRequest } from './components/ChartPanel'
import { FibConfigModal } from './components/FibConfigModal'
import { HistoryPage } from './components/HistoryPage'
import { Modal } from './components/Modal'
import { NavMenu, type PageId } from './components/NavMenu'
import { PatternConfigModal } from './components/PatternConfigModal'
import { SavedViewsGrid } from './components/SavedViewsGrid'
import { RatioMatchPage } from './components/RatioMatchPage'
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
const MATCHING_KEY = 'tv2.matching'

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

  // Matching: on unless turned off. Each chart sends its bars and lines; the shapes they share come back as boxes.
  const [matching, setMatching] = useState(() => localStorage.getItem(MATCHING_KEY) !== 'off')
  const toggleMatching = () => {
    setMatching((on) => {
      localStorage.setItem(MATCHING_KEY, on ? 'off' : 'on')
      return !on
    })
  }
  const [matchSeries, setMatchSeries] = useState<Record<string, MatchChart>>({})
  const reportMatchSeries = useCallback((panelId: string, chart: MatchChart | null) => {
    setMatchSeries((prev) => {
      if (chart === null) {
        if (!(panelId in prev)) return prev
        const { [panelId]: _, ...rest } = prev
        return rest
      }
      return { ...prev, [panelId]: chart }
    })
  }, [])
  const [matchResult, setMatchResult] = useState<MatchResult | null>(null)
  const [matchError, setMatchError] = useState<string | null>(null)
  const matchCharts = useMemo(
    () => shownPanels.flatMap((p) => matchSeries[p.id] ?? []),
    [shownPanels, matchSeries],
  )
  useEffect(() => {
    if (!matching || matchCharts.length < 2) {
      setMatchResult(null)
      setMatchError(null)
      return
    }
    const abort = new AbortController()
    const timer = window.setTimeout(() => {
      chartMatchingApi
        .match(matchCharts, abort.signal)
        .then((result) => {
          setMatchResult(result)
          setMatchError(null)
        })
        .catch((err: Error) => {
          if (err.name !== 'AbortError') setMatchError(err.message)
        })
    }, 300)
    return () => {
      window.clearTimeout(timer)
      abort.abort()
    }
  }, [matching, matchCharts])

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
    savedViewApi
      .defaults()
      .then((loaded) => {
        setDefaults(loaded)
        // Start with as many charts as the highest one given a default; with none, the usual two.
        const highest = Math.max(...PANELS.map((p, i) => (p.id in loaded ? i + 1 : 0)))
        if (highest > 0) setChartCount(highest)
      })
      .catch(() => {})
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
              <button
                type="button"
                className="matching-toggle"
                aria-pressed={matching}
                onClick={toggleMatching}
                title="Find the shapes the open charts share on price, MACD, ADX and +DI − −DI, and box them in one color per shape"
              >
                Matching
              </button>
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
            {matching && (
              <div className="matching-strip" aria-live="polite">
                {matchError ? (
                  <span className="matching-error">Matching: {matchError}</span>
                ) : matchCharts.length < 2 ? (
                  <span>Matching: open at least two charts to compare their shapes.</span>
                ) : !matchResult ? (
                  <span>Matching: comparing the charts…</span>
                ) : matchResult.groups.length === 0 ? (
                  <span>Matching: no shape is shared by two or more charts in the bars on screen.</span>
                ) : (
                  matchResult.groups.map((g) => (
                    <p key={g.letter} style={{ borderLeftColor: g.color }}>
                      <strong style={{ color: g.color }}>{g.letter}</strong> {g.explanation}
                    </p>
                  ))
                )}
              </div>
            )}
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
                  onOpenView={openView}
                  selected={page === 'charts' && panel.id === selectedPanel}
                  onSelect={setSelectedPanel}
                  fibLevels={fibLevels}
                  onConfigureFib={openFibConfig}
                  patternSettingsVersion={patternSettingsVersion}
                  onConfigurePatterns={openPatternConfig}
                  theme={theme}
                  onToggleTheme={toggleTheme}
                  matching={matching}
                  onMatchSeries={reportMatchSeries}
                  matchBoxes={matching ? (matchResult?.charts[panel.id] ?? null) : null}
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
          <RatioMatchPage theme={theme} />
        </div>
        <div className={`page ${page === 'history' ? '' : 'hidden'}`}>
          <HistoryPage theme={theme} />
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
        <Modal label="Saved views" className="wide" onClose={() => setShowViews(false)}>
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
