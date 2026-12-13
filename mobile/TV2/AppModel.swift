import Foundation
import Observation
import TV2Core

enum AppTab: Hashable {
    case chart, saved, settings
}

/// Shared services and the persisted state (the web app's state.db).
@MainActor
@Observable
final class AppModel {
    var tab = AppTab.chart
    private(set) var state = AppState()
    let cache: CandleCache
    let loader: ChartLoader
    @ObservationIgnored private let stateURL: URL
    @ObservationIgnored private var saveTask: Task<Void, Never>?
    @ObservationIgnored private(set) var chart: ChartModel!

    init() {
        let support = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        try? FileManager.default.createDirectory(at: support, withIntermediateDirectories: true)
        stateURL = support.appendingPathComponent("app_state.json")
        cache = CandleCache(root: support.appendingPathComponent("json_data"))
        let history = Bundle.main.url(forResource: "crypto", withExtension: "db").map { CryptoHistory(path: $0.path) }
        loader = ChartLoader(candleService: CandleService(cache: cache, history: history))
        if let data = try? Data(contentsOf: stateURL),
           let saved = try? JSONDecoder().decode(AppState.self, from: data) {
            state = saved
        }
        seedCache()
        chart = ChartModel(app: self)
    }

    /// The TradingView history imported on the PC, used until Force replaces it.
    func seedCache() {
        for ticker in ["BTC-USD", "WFTM-USD"] where cache.load(ticker, "1d") == nil {
            guard let url = Bundle.main.url(forResource: "seed_\(ticker)_1d", withExtension: "json"),
                  let data = try? Data(contentsOf: url),
                  let series = try? JSONDecoder().decode(CachedSeries.self, from: data)
            else { continue }
            try? cache.save(series)
        }
    }

    func update(_ change: (inout AppState) -> Void) {
        change(&state)
        saveTask?.cancel()
        saveTask = Task { [weak self] in
            try? await Task.sleep(for: .milliseconds(500))
            if !Task.isCancelled { self?.saveNow() }
        }
    }

    func saveNow() {
        if let data = try? JSONEncoder().encode(state) {
            try? data.write(to: stateURL, options: .atomic)
        }
    }

    func open(_ view: SavedView) {
        chart.open(view)
        tab = .chart
    }
}
