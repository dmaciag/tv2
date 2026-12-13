import Foundation

/// The same JSON layout as api/app/repositories/candle_cache_repository.py.
public struct CachedSeries: Codable, Sendable {
    public let ticker: String
    public let interval: String
    public let fetchedAt: String
    public let candles: [Candle]

    public init(ticker: String, interval: String, fetchedAt: String, candles: [Candle]) {
        self.ticker = ticker
        self.interval = interval
        self.fetchedAt = fetchedAt
        self.candles = candles
    }

    enum CodingKeys: String, CodingKey {
        case ticker, interval, candles
        case fetchedAt = "fetched_at"
    }
}

public struct CandleCache: Sendable {
    public let root: URL

    public init(root: URL) {
        self.root = root
    }

    private func url(_ ticker: String, _ interval: String) -> URL {
        root.appendingPathComponent(ticker).appendingPathComponent("\(interval).json")
    }

    private func compositeURL(_ formula: String, _ interval: String) -> URL {
        let digest = String(SHA1.hex("v2:\(formula)").prefix(16))
        return root.appendingPathComponent("_composite").appendingPathComponent(digest)
            .appendingPathComponent("\(interval).json")
    }

    public func load(_ ticker: String, _ interval: String) -> CachedSeries? {
        read(url(ticker, interval))
    }

    public func save(_ series: CachedSeries) throws {
        try write(series, to: url(series.ticker, series.interval))
    }

    public func loadComposite(_ formula: String, _ interval: String) -> CachedSeries? {
        read(compositeURL(formula, interval))
    }

    public func saveComposite(_ series: CachedSeries) throws {
        try write(series, to: compositeURL(series.ticker, series.interval))
    }

    private func read(_ url: URL) -> CachedSeries? {
        guard let data = try? Data(contentsOf: url) else { return nil }
        return try? JSONDecoder().decode(CachedSeries.self, from: data)
    }

    private func write(_ series: CachedSeries, to url: URL) throws {
        try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        try JSONEncoder().encode(series).write(to: url, options: .atomic)
    }

    public func sizeInBytes() -> Int {
        let keys: Set<URLResourceKey> = [.fileSizeKey]
        guard let files = FileManager.default.enumerator(at: root, includingPropertiesForKeys: Array(keys)) else { return 0 }
        var total = 0
        for case let file as URL in files {
            total += (try? file.resourceValues(forKeys: keys).fileSize) ?? 0
        }
        return total
    }

    public func clear() throws {
        if FileManager.default.fileExists(atPath: root.path) {
            try FileManager.default.removeItem(at: root)
        }
    }

    public static func timestamp(_ date: Date = Date()) -> String {
        ISO8601DateFormatter().string(from: date)
    }
}
