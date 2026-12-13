import Foundation

public struct SavedView: Codable, Identifiable, Hashable, Sendable {
    public let id: Int
    public let ticker: String
    /// A ChartTimeframe value, which may be synthetic.
    public let interval: String
    public var from: Int
    public var to: Int
    public var position: Int
    public var updatedAt: Date
}

/// What state.db holds for the web app, as one JSON file.
public struct AppState: Codable, Sendable {
    public struct ChartRef: Codable, Hashable, Sendable {
        public var ticker: String
        public var interval: String

        public init(ticker: String, interval: String) {
            self.ticker = ticker
            self.interval = interval
        }
    }

    public var lastChart = ChartRef(ticker: "MSFT", interval: "1wk")
    public private(set) var windows: [String: TimeRange] = [:]
    public private(set) var savedViews: [SavedView] = []

    public init() {}

    private static func key(_ ticker: String, _ interval: String) -> String {
        "\(Formula.normalize(ticker)):\(interval)"
    }

    public func window(_ ticker: String, _ interval: String) -> TimeRange? {
        windows[Self.key(ticker, interval)]
    }

    public mutating func setWindow(_ range: TimeRange, _ ticker: String, _ interval: String) {
        windows[Self.key(ticker, interval)] = range
    }

    /// Port of SavedViewRepository.upsert: one view per ticker and timeframe, new ones on top.
    public mutating func saveView(ticker: String, interval: String, range: TimeRange, now: Date = Date()) {
        let ticker = Formula.normalize(ticker)
        if let i = savedViews.firstIndex(where: { $0.ticker == ticker && $0.interval == interval }) {
            savedViews[i].from = range.from
            savedViews[i].to = range.to
            savedViews[i].updatedAt = now
        } else {
            let top = savedViews.map(\.position).min() ?? 0
            let id = (savedViews.map(\.id).max() ?? 0) + 1
            savedViews.append(SavedView(
                id: id, ticker: ticker, interval: interval, from: range.from, to: range.to,
                position: top - 1, updatedAt: now))
        }
        sortViews()
    }

    public mutating func reorderViews(_ ids: [Int]) {
        var ordered = ids.compactMap { id in savedViews.first { $0.id == id } }
        let listed = Set(ordered.map(\.id))
        ordered += savedViews.filter { !listed.contains($0.id) }.sorted { $0.position < $1.position }
        for i in ordered.indices { ordered[i].position = i }
        savedViews = ordered
    }

    public mutating func deleteView(_ id: Int) {
        savedViews.removeAll { $0.id == id }
    }

    public func hasView(_ ticker: String, _ interval: String) -> Bool {
        savedViews.contains { $0.ticker == Formula.normalize(ticker) && $0.interval == interval }
    }

    private mutating func sortViews() {
        savedViews.sort {
            $0.position != $1.position ? $0.position < $1.position : $0.updatedAt > $1.updatedAt
        }
    }
}
