# TV2 for iOS (SwiftUI)

The iPhone/iPad version of the React app in `../ui`, talking to the same FastAPI backend in `../api`.

The backend stays where it is. yfinance, the indicator maths, formulas, Explode and Fractal are Python, so the app
calls the API for them (as the web UI does) and does the drawing and the light client-side maths itself.

## What came from where

| Web (`ui/src`) / API | iOS |
| --- | --- |
| `types/candle.ts`, `types/symbol.ts`, the API's pydantic schemas | `Sources/TV2Core/Models/` (`Codable` structs) |
| `api/*.ts` (`request.ts`, `symbolApi`, `explodeApi`, `chartStateApi`, `savedViewApi`, `fractalApi`, `indicatorApi`) | `Sources/TV2Core/Networking/APIClient.swift` (one async client, same endpoints) |
| `types/synthetic.ts`, `types/priceShift.ts`, `types/zeroBase.ts`, `normalizeTicker` | `Sources/TV2Core/Logic/` (checked against the TypeScript output) |
| `components/ChartPanel.tsx` | `Model/ChartPanelModel.swift` (state and logic), `Views/ChartPanelView.swift` (toolbar) |
| `components/PriceChart.tsx` (lightweight-charts) | `Chart/PriceChartView.swift`: a Canvas chart with candles, volume, MACD and ADX panes, log scale, crosshair, Change band, Fractal boxes |
| `components/crosshairSync.ts` | `Model/CrosshairBus.swift` |
| `components/ExplodeModal.tsx` | `Views/ExplodeView.swift`: replaces the panel's chart in place; 1 or 2 levels down |
| `components/SavedViewsGrid.tsx` | `Views/SavedViewsView.swift` |
| `App.tsx` | `Model/AppModel.swift`, `Views/RootView.swift` (4 charts across by default) |
| `index.css` dark theme | `Model/Theme.swift` (dark by default, ☀ per chart for light) |

The API itself needed no changes. Native apps are not subject to CORS.

## Run it

1. Start the API: `cd ../api && venv/bin/uvicorn app.main:app --port 8174`
   (add `--host 0.0.0.0` to reach it from a real phone).
2. Needs full **Xcode 15+** (the command line tools alone cannot build an iOS app).
   Either
   - `brew install xcodegen && cd ios && xcodegen generate && open TV2.xcodeproj`, or
   - in Xcode: File > New > Project > iOS App, then File > Add Package Dependencies > Add Local... > this `ios`
     folder, add the `TV2App` library to the app, and make the app's entry point `WindowGroup { RootView() }`
     (copy `App/TV2Main.swift`). In the target's Info, allow local networking (see `project.yml`).
3. Run on a simulator. The default API address is `http://localhost:8174`. On a real device, open the gear icon
   and enter your Mac's address, e.g. `http://192.168.1.20:8174`, then Test connection.

iPad (regular width) shows the charts side by side, 4 by default. On iPhone they are pages you swipe between.
Layout (top right) picks 1 to 4 charts.

Gestures: drag to scroll, pinch to zoom, press and hold for the crosshair (all charts follow it).
Explode is a menu on each chart: **1 level down** or **2 levels down** (weekly or daily charts only).

## Checks

`swift build` builds both libraries on a Mac. `Tests/TV2CoreTests` (run in Xcode with Cmd+U) holds golden numbers
produced by the original TypeScript.

## Not ported

- The per-pane "Auto" y-axis buttons and dragging the price axis: the y-axes always fit the visible bars.
- Mouse-wheel zoom and keyboard shortcuts other than Esc to close Explode.
