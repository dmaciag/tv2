import Foundation

public struct CandleSeries: Sendable {
    public enum Source: String, Sendable {
        case cache, yahoo, computed
    }

    public let ticker: String
    public let interval: String
    public let source: Source
    public let fetchedAt: String
    public let candles: [Candle]
}

/// Port of SymbolService.get_candles: cache, else download, backfill and save.
public struct CandleService: Sendable {
    public let cache: CandleCache
    let market: MarketDataSource
    let history: CryptoHistory?

    public init(cache: CandleCache, market: MarketDataSource = YahooClient(), history: CryptoHistory? = nil) {
        self.cache = cache
        self.market = market
        self.history = history
    }

    public func candles(_ ticker: String, _ timeframe: Timeframe, force: Bool = false) async throws -> CandleSeries {
        let symbol = Ticker.resolve(ticker)
        guard Ticker.isValid(symbol) else { throw MarketDataError.invalidTicker(symbol) }

        if !force, let cached = cache.load(symbol, timeframe.rawValue) {
            return CandleSeries(
                ticker: symbol, interval: timeframe.rawValue, source: .cache,
                fetchedAt: cached.fetchedAt, candles: cached.candles)
        }
        let downloaded = try await market.download(symbol, timeframe)
        let candles = backfill(symbol, timeframe, downloaded)
        let fetchedAt = CandleCache.timestamp()
        try cache.save(CachedSeries(ticker: symbol, interval: timeframe.rawValue, fetchedAt: fetchedAt, candles: candles))
        return CandleSeries(
            ticker: symbol, interval: timeframe.rawValue, source: .yahoo, fetchedAt: fetchedAt, candles: candles)
    }

    func backfill(_ symbol: String, _ timeframe: Timeframe, _ candles: [Candle]) -> [Candle] {
        let intervals: Set<Timeframe> = [.day1, .week1, .month1, .month3]
        guard let history, intervals.contains(timeframe), candles.count >= 2 else { return candles }
        let keep = timeframe == .day1 ? candles : Array(candles.dropFirst())
        let days = history.dailyBefore(symbol, keep[0].time)
        if days.isEmpty { return candles }
        return Self.daysToBars(days, timeframe, anchor: keep[0].time) + keep
    }

    static func daysToBars(_ days: [CryptoDay], _ timeframe: Timeframe, anchor: Int) -> [Candle] {
        let anchorMonth = Dates.monthIndex(anchor)

        func periodStart(_ t: Int) -> Int {
            if timeframe == .day1 { return t }
            if timeframe == .week1 {
                return Dates.mondayOf(Dates.floorDiv(t, Dates.secondsPerDay)) * Dates.secondsPerDay
            }
            let months = timeframe == .month3 ? 3 : 1
            let m = anchorMonth + Dates.floorDiv(Dates.monthIndex(t) - anchorMonth, months) * months
            return Dates.monthStart(m)
        }

        var bars: [Candle] = []
        for day in days {
            let volume = Int(day.coins * (day.high + day.low + day.close) / 3)
            let start = periodStart(day.time)
            if let last = bars.last, last.time == start {
                var bar = last
                bar.high = max(bar.high, day.high)
                bar.low = min(bar.low, day.low)
                bar.close = day.close
                bar.adjClose = day.close
                bar.volume += volume
                bars[bars.count - 1] = bar
            } else {
                bars.append(Candle(
                    time: start, open: day.open, high: day.high, low: day.low, close: day.close, volume: volume))
            }
        }
        return bars
    }
}
