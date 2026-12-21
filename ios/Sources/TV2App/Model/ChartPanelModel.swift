import Foundation
import SwiftUI
import TV2Core

/// What a chart is showing and where: the bars' chart reference plus the window to scroll to.
/// `token` changes with every load so the chart view knows to re-apply the window.
public struct ChartView: Equatable {
    public var chart: ChartRef
    public var range: TimeRange?
    public var token = UUID()

    public init(chart: ChartRef, range: TimeRange?) {
        self.chart = chart
        self.range = range
    }
}

public enum ChangeState: Equatable {
    case pickLeft
    case pickRight(from: Int)
    case drag(from: Int, to: Int, factor: Double, committed: Double, seed: UInt32)
}

public enum FractalState {
    case loading
    case done(FractalMatch)
    case failed(String)
}

public enum ExplodeLevels: Int, CaseIterable, Sendable {
    case one = 1, two = 2
}

public enum ExplodeState {
    case loading(label: String)
    case done(ExplodeResult)
    case failed(label: String, message: String)
}

public enum SaveStatus { case saving, saved, failed }

public struct PriceBox: Equatable {
    public var start: Int
    public var end: Int
    public var low: Double
    public var high: Double
    public var label: String
}

/// One chart panel's state and logic: the port of ui/src/components/ChartPanel.tsx.
@MainActor
public final class ChartPanelModel: ObservableObject, Identifiable {
    public struct Query: Equatable {
        public var ticker: String
        public var timeframe: ChartTimeframe
        public var force: Bool
    }

    public struct Loaded {
        public var query: Query
        public var data: ChartData
        public var view: ChartView
        public var synthetic: SyntheticTimeframe? { query.timeframe.synthetic }
    }

    public let panelId: String
    public let label: String
    public let defaultChart: ChartRef
    public var id: String { panelId }

    private let backend: Backend
    private let saveToViews: (SavedViewInput) async throws -> Void

    @Published public var tickerInput = ""
    @Published public var force = false
    @Published public private(set) var query: Query?
    @Published public private(set) var loaded: Loaded?
    @Published public private(set) var errorMessage: String?
    @Published public private(set) var isLoading = true

    @Published public var theme: ChartTheme = .dark
    @Published public var logScale = true
    @Published public private(set) var resetToken = 0

    /// The bars on screen: loaded bars, with Change and Zero base applied.
    @Published public private(set) var shownCandles: [Candle] = []
    @Published public private(set) var shownIndicators: [IndicatorResult] = []
    @Published public private(set) var change: ChangeState?
    @Published public private(set) var zeroFactor: Double?
    @Published public private(set) var fractal: FractalState?
    @Published public private(set) var fractalBoxes: [PriceBox] = []
    @Published public private(set) var explode: ExplodeState?
    @Published public var explodeLevels: ExplodeLevels = .one
    @Published public var explodeVariation: Variation = .realistic
    @Published public private(set) var saveStatus: SaveStatus?

    private var ranges: [String: TimeRange] = [:]
    private var pendingSave: (chart: ChartRef, range: TimeRange)?
    private var saveTimer: Task<Void, Never>?
    private var loadTask: Task<Void, Never>?
    private var recalcTask: Task<Void, Never>?
    private var editedIndicators: [IndicatorResult]?
    private var fractalTask: Task<Void, Never>?
    private var fractalVersion = -1
    private var candlesVersion = 0
    private var explodeTask: Task<Void, Never>?
    private var lastExplode: (chart: ChartRef, range: TimeRange)?
    private var started = false

    private static let saveViewDelay: Duration = .milliseconds(500)
    private static let recalcDelay: Duration = .milliseconds(150)

    public init(panelId: String, label: String, defaultChart: ChartRef, backend: Backend,
                saveView: @escaping (SavedViewInput) async throws -> Void) {
        self.panelId = panelId
        self.label = label
        self.defaultChart = defaultChart
        self.backend = backend
        self.saveToViews = saveView
    }

    private var api: APIClient { backend.client }

    // MARK: Keys

    private func chartKey(_ chart: ChartRef) -> String { "\(chart.ticker):\(chart.interval.rawValue)" }
    private func syntheticKey(_ ticker: String, _ tf: SyntheticTimeframe) -> String { "\(ticker):\(tf.value)" }

    private func rangeKey(for loaded: Loaded) -> String {
        loaded.synthetic.map { syntheticKey(loaded.query.ticker, $0) } ?? chartKey(loaded.view.chart)
    }

    // MARK: Loading

    /// Opens whatever this panel showed last time (or its default). Safe to call from `.task` more than once.
    public func start() async {
        guard !started else { return }
        started = true
        let saved = (try? await api.panel(panelId)) ?? nil
        let chart = saved ?? defaultChart
        tickerInput = chart.ticker
        setQuery(Query(ticker: chart.ticker, timeframe: .real(chart.interval), force: false))
    }

    public var timeframe: ChartTimeframe { query?.timeframe ?? .real(defaultChart.interval) }

    public func selectTimeframe(_ timeframe: ChartTimeframe) {
        guard let query else { return }
        setQuery(Query(ticker: query.ticker, timeframe: timeframe, force: force))
    }

    public func submit() {
        let ticker = Ticker.normalize(tickerInput)
        tickerInput = ticker
        if !ticker.isEmpty { setQuery(Query(ticker: ticker, timeframe: timeframe, force: force)) }
    }

    /// Opens a saved view here: its ticker, timeframe and window.
    public func open(_ view: SavedView) {
        let key = view.interval.synthetic.map { syntheticKey(view.ticker, $0) }
            ?? chartKey(ChartRef(ticker: view.ticker, interval: view.interval.base))
        ranges[key] = TimeRange(from: view.from, to: view.to)
        tickerInput = view.ticker
        setQuery(Query(ticker: view.ticker, timeframe: view.interval, force: false))
    }

    private func setQuery(_ new: Query) {
        query = new
        isLoading = true
        errorMessage = nil
        loadTask?.cancel()
        loadTask = Task { await load(new) }
    }

    private func load(_ query: Query) async {
        let synthetic = query.timeframe.synthetic
        let base = query.timeframe.base
        let chart = ChartRef(ticker: query.ticker, interval: base)
        let known = ranges[synthetic.map { syntheticKey(query.ticker, $0) } ?? ""] ?? ranges[chartKey(chart)]
        do {
            async let range: TimeRange? = known != nil ? known : ((try? await api.savedRange(ticker: chart.ticker, interval: base)) ?? nil)
            var data = try await api.chart(query.ticker, interval: base, force: query.force)
            if let synthetic {
                let candles = Synthetic.merge(data.candles, base: base, size: synthetic.size)
                data.candles = candles
                data.indicators = try await api.indicators(for: candles, ids: data.indicators.map(\.id))
            }
            let window = await range
            try Task.checkCancellation()
            let shown = ChartRef(ticker: data.ticker, interval: data.interval)
            loaded = Loaded(query: query, data: data, view: ChartView(chart: shown, range: window))
            isLoading = false
            change = nil
            zeroFactor = nil
            editedIndicators = nil
            recompute()
            if synthetic == nil { Task { try? await api.setPanel(panelId, to: shown) } }
        } catch is CancellationError {
            return
        } catch {
            guard !Task.isCancelled else { return }
            errorMessage = error.localizedDescription
            isLoading = false
        }
    }

    // MARK: Visible range (saved so the chart comes back where you left it)

    public func visibleRangeChanged(_ chart: ChartRef, _ range: TimeRange) {
        if let synthetic = loaded?.synthetic {
            ranges[syntheticKey(chart.ticker, synthetic)] = range // not saved on the server, as on the web
            return
        }
        ranges[chartKey(chart)] = range
        if let pending = pendingSave, chartKey(pending.chart) != chartKey(chart) { flushViewSave() }
        pendingSave = (chart, range)
        saveTimer?.cancel()
        saveTimer = Task { [weak self] in
            try? await Task.sleep(for: Self.saveViewDelay)
            if !Task.isCancelled { self?.flushViewSave() }
        }
    }

    /// Writes any window change that is still waiting its half second. Call when the app goes to the background.
    public func flushViewSave() {
        saveTimer?.cancel()
        guard let pending = pendingSave else { return }
        pendingSave = nil
        let api = self.api
        Task { try? await api.saveRange(ticker: pending.chart.ticker, interval: pending.chart.interval, range: pending.range) }
    }

    private func currentRange() -> TimeRange? {
        guard let loaded else { return nil }
        return ranges[rangeKey(for: loaded)]
    }

    private func visibleCandles(_ bars: [Candle]) -> [Candle] {
        guard let range = currentRange() else { return bars }
        let visible = bars.filter { $0.time >= range.from && $0.time <= range.to }
        return visible.isEmpty ? bars : visible
    }

    // MARK: Derived bars: Change, then Zero base

    private var isEdited: Bool {
        if case .drag = change { return true }
        return zeroFactor != nil
    }

    private func recompute() {
        var bars = loaded?.data.candles ?? []
        if case .drag(let from, let to, let factor, _, let seed) = change {
            bars = PriceShift(from: from, to: to, factor: factor, seed: seed).apply(to: bars)
        }
        if let zeroFactor { bars = ZeroBase.scale(bars, by: zeroFactor) }
        shownCandles = bars
        candlesVersion += 1
        shownIndicators = isEdited ? (editedIndicators ?? loaded?.data.indicators ?? []) : (loaded?.data.indicators ?? [])
        updateFractalBoxes()
        recalcTask?.cancel()
        guard isEdited, let ids = loaded?.data.indicators.map(\.id) else { return }
        let api = self.api
        let version = candlesVersion
        recalcTask = Task { [weak self] in
            try? await Task.sleep(for: Self.recalcDelay)
            guard !Task.isCancelled else { return }
            guard let result = try? await api.indicators(for: bars, ids: ids) else { return }
            guard let self, !Task.isCancelled, version == self.candlesVersion else { return }
            self.editedIndicators = result
            self.shownIndicators = result
        }
    }

    // MARK: Change

    public func startChange() {
        editedIndicators = nil
        change = .pickLeft
        recompute()
    }

    public func clearChange() {
        editedIndicators = nil
        change = nil
        recompute()
    }

    public func pickChangeEdge(_ time: Int) {
        switch change {
        case .pickLeft:
            change = .pickRight(from: time)
        case .pickRight(let from):
            let (a, b) = from <= time ? (from, time) : (time, from)
            change = .drag(from: a, to: b, factor: 1, committed: 1, seed: UInt32.random(in: 0...UInt32.max))
        default:
            return
        }
        recompute()
    }

    public func dragChange(ratio: Double, done: Bool) {
        guard case .drag(let from, let to, _, let committed, let seed) = change else { return }
        let factor = committed * ratio
        change = .drag(from: from, to: to, factor: factor, committed: done ? factor : committed, seed: seed)
        recompute()
    }

    /// The span to shade on the chart while picking and dragging.
    public var changeBand: (from: Int, to: Int?)? {
        switch change {
        case .pickRight(let from): (from, nil)
        case .drag(let from, let to, _, _, _): (from, to)
        default: nil
        }
    }

    public var changeHint: String? {
        switch change {
        case .pickLeft: "Change: tap the left edge"
        case .pickRight: "Change: tap the right edge"
        case .drag(_, _, let factor, _, _):
            "Change: drag the price pane up or down · \(factor >= 1 ? "+" : "")\(String(format: "%.2f", (factor - 1) * 100))%"
        case nil: nil
        }
    }

    public var isPickingChangeEdge: Bool {
        switch change {
        case .pickLeft, .pickRight: true
        default: false
        }
    }

    public var isDraggingChange: Bool {
        if case .drag = change { return true }
        return false
    }

    // MARK: Zero base

    /// Rescale so the lowest price now in view is 1; again to go back to real prices.
    public func toggleZeroBase() {
        editedIndicators = nil
        if zeroFactor != nil {
            zeroFactor = nil
        } else {
            let base = loaded?.data.candles ?? []
            let shifted = shownCandles.count == base.count ? shownCandles : base
            zeroFactor = ZeroBase.factor(for: visibleCandles(shifted))
        }
        recompute()
    }

    // MARK: Fractal

    private var shownFractal: FractalState? { fractalVersion == candlesVersion ? fractal : nil }

    public var fractalHint: String? {
        switch shownFractal {
        case .loading: "Fractal: searching the visible bars…"
        case .done(let match): "Fractal: \(Int((match.correlation * 100).rounded()))% shape match"
        case .failed(let message): "Fractal: \(message)"
        case nil: nil
        }
    }

    public var isFractalOn: Bool { shownFractal != nil }

    private func updateFractalBoxes() {
        guard case .done(let match) = shownFractal else { fractalBoxes = []; return }
        fractalBoxes = [
            PriceBox(start: match.small.start, end: match.small.end, low: match.small.low, high: match.small.high, label: "Small"),
            PriceBox(start: match.big.start, end: match.big.end, low: match.big.low, high: match.big.high,
                     label: "Big · \(String(format: "%.1f", match.timeScale))× longer · \(String(format: "%.1f", match.priceScale))× the move"),
        ]
    }

    public func toggleFractal() {
        fractalTask?.cancel()
        if isFractalOn {
            fractal = nil
            updateFractalBoxes()
            return
        }
        let bars = shownCandles
        let version = candlesVersion
        fractal = .loading
        fractalVersion = version
        let visible = visibleCandles(bars)
        let api = self.api
        fractalTask = Task { [weak self] in
            let state: FractalState
            do { state = .done(try await api.fractal(in: visible)) } catch { state = .failed(error.localizedDescription) }
            guard let self, !Task.isCancelled, version == self.candlesVersion else { return }
            self.fractal = state
            self.updateFractalBoxes()
        }
    }

    // MARK: Explode

    public var explodeTarget: Timeframe? {
        guard let loaded, loaded.synthetic == nil else { return nil }
        return loaded.view.chart.interval.explodeTarget
    }

    public var explodeHelp: String {
        guard let loaded else { return "Load a chart first" }
        if let synthetic = loaded.synthetic {
            return "Explode isn't available on synthetic timeframes (\(synthetic.label) is built from \(synthetic.base.label) bars on the device)"
        }
        let interval = loaded.view.chart.interval
        if explodeTarget != nil { return "Rebuild the visible \(interval.label) bars from lower-timeframe bars, one or two levels down" }
        return interval.explodeUnavailableReason ?? "Not available for this timeframe"
    }

    public func startExplode(levels: ExplodeLevels) {
        explodeLevels = levels
        guard let loaded, !loaded.data.candles.isEmpty else { return }
        let chart = loaded.view.chart
        let bars = loaded.data.candles
        let range = ranges[chartKey(chart)] ?? TimeRange(from: bars[0].time, to: bars[bars.count - 1].time)
        runExplode(chart, range, explodeVariation)
    }

    public func changeExplodeVariation(_ variation: Variation) {
        explodeVariation = variation
        if let last = lastExplode { runExplode(last.chart, last.range, variation) }
    }

    private func runExplode(_ chart: ChartRef, _ range: TimeRange, _ variation: Variation) {
        guard let target = chart.interval.explodeTarget else { return }
        lastExplode = (chart, range)
        let label = "\(chart.ticker) \(chart.interval.label) → \(target.label)"
        explodeTask?.cancel()
        explode = .loading(label: label)
        let api = self.api
        explodeTask = Task { [weak self] in
            let state: ExplodeState
            do {
                state = .done(try await api.explode(chart.ticker, interval: chart.interval, range: range, variation: variation))
            } catch {
                state = .failed(label: label, message: error.localizedDescription)
            }
            guard let self, !Task.isCancelled else { return }
            self.explode = state
        }
    }

    public func closeExplode() {
        explodeTask?.cancel()
        explode = nil
    }

    /// Used by the Explode screen for the second level down.
    public var client: APIClient { api }

    // MARK: Save to Saved views

    public func saveView() {
        guard let loaded, !loaded.data.candles.isEmpty else { return }
        let bars = loaded.data.candles
        let range = ranges[rangeKey(for: loaded)] ?? TimeRange(from: bars[0].time, to: bars[bars.count - 1].time)
        let input = SavedViewInput(ticker: loaded.data.ticker, interval: loaded.query.timeframe, from: range.from, to: range.to)
        saveStatus = .saving
        Task {
            do {
                try await saveToViews(input)
                saveStatus = .saved
            } catch {
                saveStatus = .failed
            }
            try? await Task.sleep(for: .milliseconds(1500))
            saveStatus = nil
        }
    }

    public func reset() { resetToken += 1 }

    // MARK: Header

    public var lastChangePercent: Double? {
        guard shownCandles.count >= 2 else { return nil }
        let last = shownCandles[shownCandles.count - 1].close
        let prev = shownCandles[shownCandles.count - 2].close
        return (last - prev) / prev * 100
    }
}
