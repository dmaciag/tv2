import Foundation
import Observation
import TV2Core

/// The visible x-range in bar-index units; bar `i` is centred on `i`.
struct ChartWindow: Equatable {
    var lo: Double
    var hi: Double
    var span: Double { hi - lo }
}

enum ChangeState {
    case left
    case right(from: Int)
    case drag(from: Int, to: Int, factor: Double, committed: Double, seed: UInt32)
}

struct Explosion {
    let scenario: Scenario
    let into: Timeframe
    let candles: [Candle]
    let indicators: [IndicatorResult]
    /// The real chart's window, to explode again from and to return to.
    let returnRange: TimeRange?
}

/// The state of the one chart: what ChartPanel.tsx holds in the web app.
@MainActor
@Observable
final class ChartModel {
    static let pricePane = "price"
    private static let minimumSpan = 10.0
    private static let defaultBars = 150.0

    unowned let app: AppModel

    var tickerInput: String
    private(set) var timeframe: ChartTimeframe
    var force = false
    var logScale = true

    private(set) var data: ChartData?
    private(set) var loading = false
    private(set) var error: String?

    /// What is drawn: real or exploded bars, after Change and Zero base.
    private(set) var candles: [Candle] = []
    private(set) var indicators: [IndicatorResult] = []
    /// Indicator values lined up with `candles` (NaN where there is none), keyed "adx.plus_di".
    private(set) var lines: [String: [Double]] = [:]

    var window = ChartWindow(lo: 0, hi: 150)
    var crosshair: Int?
    /// Panes whose y-axis follows the visible bars; the others keep `domains`.
    private(set) var manualPanes: Set<String> = []
    var domains: [String: ClosedRange<Double>] = [:]

    private(set) var change: ChangeState?
    private(set) var zeroFactor: Double?
    private(set) var fractal: FractalMatch?
    private(set) var fractalHint: String?
    private(set) var explosion: Explosion?
    private(set) var exploding = false
    private(set) var explodeError: String?
    var explodeInto: Timeframe?
    var variation = Variation.realistic

    @ObservationIgnored private var memoryRanges: [String: TimeRange] = [:]
    @ObservationIgnored private var loadRequest = 0
    @ObservationIgnored private var toolRequest = 0

    init(app: AppModel) {
        self.app = app
        tickerInput = app.state.lastChart.ticker
        timeframe = ChartTimeframe.named(app.state.lastChart.interval) ?? ChartTimeframe(.week1)
    }

    // MARK: Loading

    func loadIfNeeded() {
        if data == nil && !loading { load() }
    }

    func submit() {
        tickerInput = Ticker.normalize(tickerInput)
        load()
    }

    func select(_ timeframe: ChartTimeframe) {
        self.timeframe = timeframe
        load()
    }

    func open(_ view: SavedView) {
        guard let timeframe = ChartTimeframe.named(view.interval) else { return }
        memoryRanges[key(view.ticker, timeframe)] = TimeRange(from: view.from, to: view.to)
        tickerInput = view.ticker
        self.timeframe = timeframe
        load()
    }

    func load() {
        let ticker = Ticker.normalize(tickerInput)
        guard !ticker.isEmpty else { return }
        loadRequest += 1
        toolRequest += 1
        let request = loadRequest
        let wanted = timeframe
        let force = force
        loading = true
        error = nil
        Task {
            do {
                let result = try await app.loader.load(ticker, wanted, force: force)
                guard request == loadRequest else { return }
                show(result)
            } catch {
                guard request == loadRequest else { return }
                self.error = error.localizedDescription
            }
            loading = false
        }
    }

    private func show(_ result: ChartData) {
        data = result
        explosion = nil
        exploding = false
        explodeError = nil
        crosshair = nil
        manualPanes = []
        domains = [:]
        dropEdits()
        explodeInto = nil
        refresh()
        restore(rememberedRange(result.ticker, result.timeframe))
        if !result.timeframe.isSynthetic {
            app.update { $0.lastChart = .init(ticker: result.ticker, interval: result.timeframe.value) }
        }
    }

    // MARK: The visible window

    private func key(_ ticker: String, _ timeframe: ChartTimeframe) -> String {
        "\(Formula.normalize(ticker)):\(timeframe.value)"
    }

    /// A synthetic timeframe falls back to the window of the bars it is built from.
    private func rememberedRange(_ ticker: String, _ timeframe: ChartTimeframe) -> TimeRange? {
        memoryRanges[key(ticker, timeframe)]
            ?? app.state.window(ticker, timeframe.value)
            ?? memoryRanges[key(ticker, ChartTimeframe(timeframe.base))]
            ?? app.state.window(ticker, timeframe.base.rawValue)
    }

    private func restore(_ range: TimeRange?) {
        let n = Double(candles.count)
        if let range,
           let first = candles.firstIndex(where: { $0.time >= range.from }),
           let last = candles.lastIndex(where: { $0.time <= range.to }), last >= first {
            window = clamped(ChartWindow(lo: Double(first) - 0.5, hi: Double(last) + 0.5))
        } else {
            window = clamped(ChartWindow(lo: n - Self.defaultBars - 0.5, hi: n + 4.5))
        }
    }

    func clamped(_ proposed: ChartWindow) -> ChartWindow {
        let n = Double(candles.count)
        guard n > 0 else { return proposed }
        let span = min(max(proposed.span, Self.minimumSpan), n + 10)
        var hi = proposed.lo + span
        // `hi` is the edge kept when zooming.
        if proposed.span != span { hi = proposed.hi }
        hi = min(max(hi, min(span / 2, n)), n - 1 + span / 2)
        return ChartWindow(lo: hi - span, hi: hi)
    }

    var visibleIndices: ClosedRange<Int>? {
        guard !candles.isEmpty else { return nil }
        let first = max(0, Int(window.lo.rounded(.up)))
        let last = min(candles.count - 1, Int(window.hi.rounded(.down)))
        return first <= last ? first...last : nil
    }

    private var visibleRange: TimeRange? {
        visibleIndices.map { TimeRange(from: candles[$0.lowerBound].time, to: candles[$0.upperBound].time) }
    }

    /// Called when a pan or pinch ends. Exploded bars are made up, so their window is not kept.
    func rememberWindow() {
        guard let data, explosion == nil, let range = visibleRange else { return }
        memoryRanges[key(data.ticker, data.timeframe)] = range
        if !data.timeframe.isSynthetic {
            app.update { $0.setWindow(range, data.ticker, data.timeframe.value) }
        }
    }

    func fitAll() {
        manualPanes = []
        domains = [:]
        window = ChartWindow(lo: -0.5, hi: Double(candles.count) + 4.5)
        rememberWindow()
    }

    func setAuto(_ pane: String, _ auto: Bool, current: ClosedRange<Double>) {
        if auto {
            manualPanes.remove(pane)
            domains[pane] = nil
        } else {
            manualPanes.insert(pane)
            domains[pane] = current
        }
    }

    // MARK: Derived bars

    private func refresh() {
        let source = explosion?.candles ?? data?.candles ?? []
        var shown = source
        var edited = false
        if case .drag(let from, let to, let factor, _, let seed) = change, factor != 1 {
            shown = Transforms.shift(shown, from: from, to: to, factor: factor, seed: seed)
            edited = true
        }
        if let zeroFactor {
            shown = Transforms.scale(shown, by: zeroFactor)
            edited = true
        }
        candles = shown
        indicators = edited ? Indicators.calculate(shown) : (explosion?.indicators ?? data?.indicators ?? [])

        var index: [Int: Int] = [:]
        for (i, candle) in shown.enumerated() { index[candle.time] = i }
        var aligned: [String: [Double]] = [:]
        for indicator in indicators {
            for line in indicator.lines {
                var values = [Double](repeating: .nan, count: shown.count)
                for point in line.values {
                    if let i = index[point.time] { values[i] = point.value }
                }
                aligned["\(indicator.id).\(line.key)"] = values
            }
        }
        lines = aligned
    }

    private func clearFractal() {
        fractal = nil
        fractalHint = nil
    }

    /// Anything laid over the previous bars no longer applies.
    private func dropEdits() {
        change = nil
        zeroFactor = nil
        clearFractal()
    }

    // MARK: Change

    var changeBand: (from: Int, to: Int)? {
        switch change {
        case .right(let from): return (from, from)
        case .drag(let from, let to, _, _, _): return (from, to)
        default: return nil
        }
    }

    var changeHint: String? {
        switch change {
        case .left: return "Change: tap the left edge"
        case .right: return "Change: tap the right edge"
        case .drag(_, _, let factor, _, _):
            return String(format: "Change: drag the price pane up or down · %+.2f%%", (factor - 1) * 100)
        case nil: return nil
        }
    }

    var isChangeDragging: Bool {
        if case .drag = change { return true }
        return false
    }

    func startChange() {
        change = .left
        clearFractal()
        refresh()
    }

    func clearChange() {
        change = nil
        setAuto(Self.pricePane, true, current: 0...1)
        refresh()
    }

    func tap(index: Int) {
        guard candles.indices.contains(index) else { return }
        let time = candles[index].time
        switch change {
        case .left:
            change = .right(from: time)
        case .right(let from):
            change = .drag(
                from: min(from, time), to: max(from, time), factor: 1, committed: 1,
                seed: UInt32.random(in: .min ... .max))
        default:
            break
        }
    }

    /// `ratio` is the price under the finger over the price where the drag began.
    func dragChange(ratio: Double, done: Bool) {
        guard case .drag(let from, let to, _, let committed, let seed) = change, ratio > 0 else { return }
        let factor = committed * ratio
        change = .drag(from: from, to: to, factor: factor, committed: done ? factor : committed, seed: seed)
        clearFractal()
        refresh()
    }

    // MARK: Zero base and Fractal

    func toggleZeroBase() {
        if zeroFactor != nil {
            zeroFactor = nil
        } else {
            let visible = visibleIndices.map { Array(candles[$0]) } ?? candles
            zeroFactor = Transforms.zeroBaseFactor(visible)
        }
        manualPanes = []
        domains = [:]
        clearFractal()
        refresh()
    }

    func toggleFractal() {
        if fractal != nil || fractalHint != nil {
            toolRequest += 1
            clearFractal()
            return
        }
        let bars = visibleIndices.map { Array(candles[$0]) } ?? candles
        toolRequest += 1
        let request = toolRequest
        fractalHint = "Fractal: searching the visible bars…"
        Task {
            let result = await Task.detached { Result { try Fractal.find(bars) } }.value
            guard request == toolRequest else { return }
            switch result {
            case .success(let match):
                fractal = match
                fractalHint = String(format: "Fractal: %.0f%% shape match", match.correlation * 100)
            case .failure(let error):
                fractalHint = "Fractal: \(error.localizedDescription)"
            }
        }
    }

    // MARK: Explode

    var explodeTargets: [Timeframe] { data?.timeframe.base.explodeTargets ?? [] }

    var chosenExplodeTarget: Timeframe? {
        explodeTargets.first { $0 == explodeInto } ?? explodeTargets.first
    }

    func explode(_ scenario: Scenario) {
        guard let data, let into = chosenExplodeTarget else { return }
        let base = data.timeframe.base
        let returnRange = explosion != nil
            ? explosion?.returnRange
            : (visibleRange ?? memoryRanges[key(data.ticker, data.timeframe)])
        let shown = data.candles
        guard let first = shown.first else { return }
        let from = returnRange?.from ?? first.time
        var to = returnRange?.to ?? Int.max
        // A synthetic timeframe is exploded from the bars it is built from, up to the end of its last visible bar.
        if data.timeframe.isSynthetic { to = (shown.first { $0.time > to }?.time ?? Int.max) - 1 }

        toolRequest += 1
        let request = toolRequest
        let variation = variation
        exploding = true
        explodeError = nil
        Task {
            do {
                var bars = shown
                if data.timeframe.isSynthetic {
                    bars = try await app.loader.baseSeries(data.ticker, base).candles
                }
                let end = min(to, bars[bars.count - 1].time)
                let source = bars
                let result = try await Task.detached {
                    try Explode.down(
                        symbol: data.ticker, interval: base, candles: source, from: from, to: end,
                        into: into, scenario: scenario, variation: variation)
                }.value
                guard request == toolRequest else { return }
                dropEdits()
                explosion = Explosion(
                    scenario: scenario, into: into, candles: result.candles,
                    indicators: result.indicators, returnRange: returnRange)
                manualPanes = []
                domains = [:]
                crosshair = nil
                refresh()
                window = ChartWindow(lo: -0.5, hi: Double(candles.count) - 0.5)
            } catch {
                guard request == toolRequest else { return }
                explodeError = error.localizedDescription
            }
            exploding = false
        }
    }

    func backToRealBars() {
        guard let explosion else { return }
        toolRequest += 1
        self.explosion = nil
        exploding = false
        explodeError = nil
        manualPanes = []
        domains = [:]
        crosshair = nil
        dropEdits()
        refresh()
        restore(explosion.returnRange)
    }

    // MARK: Saved views

    var alreadySaved: Bool {
        data.map { app.state.hasView($0.ticker, $0.timeframe.value) } ?? false
    }

    /// Always saves the real chart, even while exploded bars are showing.
    func saveView() {
        guard let data, let first = data.candles.first, let last = data.candles.last else { return }
        let range = (explosion != nil ? explosion?.returnRange : visibleRange)
            ?? TimeRange(from: first.time, to: last.time)
        app.update { $0.saveView(ticker: data.ticker, interval: data.timeframe.value, range: range) }
    }
}
