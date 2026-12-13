# TV2 for iOS

The web app with one chart, in Swift. It runs entirely on the phone: it downloads from Yahoo itself and does not
use the Python API.

| Folder | What |
|---|---|
| `TV2Core/` | Swift package with all the logic (data, formulas, indicators, Explode, Fractal, saved state) |
| `TV2/` | SwiftUI app |
| `TV2.xcodeproj` | Xcode 16 or later, iOS 17 or later |

## Run it (needs a Mac)

Open `TV2.xcodeproj`, choose an iPhone simulator and press Run. For a real iPhone, pick your team under
Signing & Capabilities first.

## Test the logic (no Mac needed)

On macOS: `cd TV2Core && swift test`.

On Windows, with Docker, from the repository root (PowerShell):

```powershell
docker run --rm -v "${PWD}/mobile/TV2Core:/src:ro" -v tv2-swift-build:/build -w /src swift:6.1-noble `
  sh -c "apt-get update -qq && apt-get install -qq -y libsqlite3-dev && swift test --scratch-path /build"
```

Docker tests `TV2Core` only. The SwiftUI screens can be compiled only on macOS; the GitHub workflow
`.github/workflows/ios.yml` does that on every push that touches `mobile/`.

## Keeping it in step with the web app

The tests compare Swift with output recorded from the Python API and the web UI. After changing either, run from
`api/`, then run the Swift tests:

```
.venv/Scripts/python.exe scripts/export_swift_fixtures.py
node scripts/export_swift_fixtures.mjs
```

## Touch controls

| Gesture | Does |
|---|---|
| Drag | Pan |
| Pinch | Zoom, keeping the right edge fixed |
| Hold, then drag | Crosshair in all panes |
| Pane's Auto off, then drag | Also moves that pane's y-axis |
| Change: tap two bars, then drag the price pane | Move that span up or down |
