import Foundation

/// Port of api/app/services/arithmetic_service.py.
public struct ArithmeticService: Sendable {
    private let candleService: CandleService

    public init(candleService: CandleService) {
        self.candleService = candleService
    }

    public func candles(_ formula: String, _ timeframe: Timeframe, force: Bool = false) async throws -> CandleSeries {
        let formula = Formula.normalize(formula)
        let node = try Formula.parse(formula)
        if node.tickers.isEmpty { throw FormulaError(message: "Formula needs at least one ticker") }

        let cache = candleService.cache
        if !force, let cached = cache.loadComposite(formula, timeframe.rawValue) {
            return CandleSeries(
                ticker: formula, interval: timeframe.rawValue, source: .cache,
                fetchedAt: cached.fetchedAt, candles: cached.candles)
        }
        let candles = try await compute(node, timeframe, force: force)
        let fetchedAt = CandleCache.timestamp()
        try cache.saveComposite(CachedSeries(
            ticker: formula, interval: timeframe.rawValue, fetchedAt: fetchedAt, candles: candles))
        return CandleSeries(
            ticker: formula, interval: timeframe.rawValue, source: .computed, fetchedAt: fetchedAt, candles: candles)
    }

    private func compute(_ node: FormulaNode, _ timeframe: Timeframe, force: Bool) async throws -> [Candle] {
        let builtFrom: [Timeframe: Timeframe] = [.week1: .day1, .month1: .day1, .month3: .day1, .hour4: .hour1]
        guard let base = builtFrom[timeframe] else {
            return try await combine(node, timeframe, force: force)
        }
        let starts = try await combine(node, timeframe, force: force).map(\.time)
        // The components were just downloaded if forced, so the base interval is forced separately.
        let bars = try await combine(node, base, force: force)
        return Self.group(bars, into: starts)
    }

    private func combine(_ node: FormulaNode, _ timeframe: Timeframe, force: Bool) async throws -> [Candle] {
        var series: [String: [Candle]] = [:]
        for ticker in node.tickers.sorted() {
            series[ticker] = try await candleService.candles(ticker, timeframe, force: force).candles
        }
        return try Self.combine(node, series, daily: !timeframe.isIntraday)
    }

    /// Puts each base bar into the last interval start at or before it (bisect_right - 1).
    static func group(_ bars: [Candle], into starts: [Int]) -> [Candle] {
        var grouped: [Int: Candle] = [:]
        for bar in bars {
            var lo = 0, hi = starts.count
            while lo < hi {
                let mid = (lo + hi) / 2
                if starts[mid] <= bar.time { lo = mid + 1 } else { hi = mid }
            }
            if lo == 0 { continue }
            let start = starts[lo - 1]
            if var merged = grouped[start] {
                merged.high = max(merged.high, bar.high)
                merged.low = min(merged.low, bar.low)
                merged.close = bar.close
                merged.adjClose = bar.adjClose
                grouped[start] = merged
            } else {
                grouped[start] = Candle(
                    time: start, open: bar.open, high: bar.high, low: bar.low, close: bar.close, adjClose: bar.adjClose)
            }
        }
        return grouped.values.sorted { $0.time < $1.time }
    }

    /// The formula applied field by field on the dates every ticker has.
    static func combine(_ node: FormulaNode, _ series: [String: [Candle]], daily: Bool) throws -> [Candle] {
        func key(_ t: Int) -> Int { daily ? Dates.barDay(t) : t }

        var byKey: [String: [Int: Candle]] = [:]
        for (ticker, candles) in series {
            byKey[ticker] = Dictionary(candles.map { (key($0.time), $0) }, uniquingKeysWith: { $1 })
        }
        var common: Set<Int>?
        for bars in byKey.values {
            common = common.map { $0.intersection(bars.keys) } ?? Set(bars.keys)
        }
        let names = series.keys.sorted().joined(separator: ", ")
        guard let shared = common, !shared.isEmpty else { throw MarketDataError.noOverlap(names) }

        var candles: [Candle] = []
        var env: [String: Double] = [:]
        for k in shared.sorted() {
            func evaluate(_ field: KeyPath<Candle, Double>) -> Double {
                for (ticker, bars) in byKey { env[ticker] = bars[k]![keyPath: field] }
                return node.value(env)
            }
            let open = evaluate(\.open)
            let close = evaluate(\.close)
            let adjClose = evaluate(\.adjClose)
            let ofHigh = evaluate(\.high)
            let ofLow = evaluate(\.low)
            let prices = [ofHigh, ofLow, open, close].filter { !$0.isNaN }
            let high = prices.max() ?? .nan
            let low = prices.min() ?? .nan
            guard [open, high, low, close, adjClose].allSatisfy({ $0.isFinite }) else { continue }
            candles.append(Candle(
                time: daily ? k * Dates.secondsPerDay : k,
                open: open, high: high, low: low, close: close, adjClose: adjClose))
        }
        if candles.isEmpty { throw MarketDataError.noOverlap(names) }
        return candles
    }
}
