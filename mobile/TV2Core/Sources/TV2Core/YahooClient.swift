import Foundation
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif

public enum MarketDataError: LocalizedError, Equatable {
    case invalidTicker(String)
    case noData(String)
    case noOverlap(String)
    case http(Int)

    public var errorDescription: String? {
        switch self {
        case .invalidTicker: return "Invalid ticker"
        case .noData(let ticker): return "No market data for \(ticker)"
        case .noOverlap(let tickers): return "No bars shared by all of: \(tickers)"
        case .http(let status): return "Yahoo request failed (\(status))"
        }
    }
}

public protocol MarketDataSource: Sendable {
    func download(_ ticker: String, _ timeframe: Timeframe) async throws -> [Candle]
}

/// The Yahoo chart endpoint that yfinance wraps, with the same row handling as symbol_service.py.
public struct YahooClient: MarketDataSource {
    public init() {}

    public func download(_ ticker: String, _ timeframe: Timeframe) async throws -> [Candle] {
        let source: Timeframe = timeframe == .hour4 ? .hour1 : timeframe
        // 730d means 730 trading days, as in yfinance. range=max would return coarser bars,
        // so the full history is asked for with explicit dates.
        let now = Dates.seconds(Date())
        let span = source == .hour1
            ? "range=730d"
            : "period1=\(now - 99 * 365 * Dates.secondsPerDay)&period2=\(now)"
        let allowed = CharacterSet.alphanumerics.union(CharacterSet(charactersIn: "-._~"))
        let path = ticker.addingPercentEncoding(withAllowedCharacters: allowed) ?? ticker
        let address = "https://query1.finance.yahoo.com/v8/finance/chart/\(path)"
            + "?\(span)&interval=\(source.rawValue)"
            + "&includePrePost=false&events=div%2Csplits"
        guard let url = URL(string: address) else { throw MarketDataError.invalidTicker(ticker) }

        var request = URLRequest(url: url)
        request.timeoutInterval = 60
        request.setValue(
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15",
            forHTTPHeaderField: "User-Agent")
        let (data, response) = try await URLSession.shared.data(for: request)
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        if status == 404 { throw MarketDataError.noData(ticker) }
        guard status == 200 else { throw MarketDataError.http(status) }
        return try Self.parse(data, ticker: ticker, timeframe: timeframe)
    }

    private struct Response: Decodable {
        struct Chart: Decodable { let result: [Result]? }
        struct Result: Decodable {
            let meta: Meta
            let timestamp: [Int]?
            let indicators: Series
        }
        struct Meta: Decodable { let exchangeTimezoneName: String? }
        struct Series: Decodable {
            let quote: [Quote]
            let adjclose: [Adjusted]?
        }
        struct Quote: Decodable {
            let open, high, low, close: [Double?]?
            let volume: [Double?]?
        }
        struct Adjusted: Decodable { let adjclose: [Double?]? }
        let chart: Chart
    }

    static func parse(_ data: Data, ticker: String, timeframe: Timeframe) throws -> [Candle] {
        let response = try JSONDecoder().decode(Response.self, from: data)
        guard let result = response.chart.result?.first, let stamps = result.timestamp,
              let quote = result.indicators.quote.first,
              let opens = quote.open, let highs = quote.high, let lows = quote.low, let closes = quote.close
        else { throw MarketDataError.noData(ticker) }

        let zone = TimeZone(identifier: result.meta.exchangeTimezoneName ?? "UTC") ?? TimeZone(identifier: "UTC")!
        let calendar = Dates.calendar(zone)
        let intraday = timeframe.isIntraday
        let adjusted = result.indicators.adjclose?.first?.adjclose

        var candles: [Candle] = []
        for (i, stamp) in stamps.enumerated() {
            guard i < closes.count, let o = opens[i], let h = highs[i], let l = lows[i], let c = closes[i] else { continue }
            var time = stamp
            if !intraday {
                // Daily and longer bars are stamped midnight UTC of the exchange's calendar date.
                let parts = calendar.dateComponents([.year, .month, .day], from: Dates.date(stamp))
                time = Dates.seconds(Dates.utc.date(from: parts)!)
            }
            var adj = c
            if let adjusted, i < adjusted.count, let value = adjusted[i] { adj = value }
            var volume = 0
            if let volumes = quote.volume, i < volumes.count, let value = volumes[i] { volume = Int(value) }
            candles.append(Candle(time: time, open: o, high: h, low: l, close: c, adjClose: adj, volume: volume))
        }
        candles = mergeLiveRow(candles, timeframe)
        if candles.isEmpty { throw MarketDataError.noData(ticker) }
        if timeframe == .hour4 { candles = hourlyTo4h(candles, zone: zone) }
        return candles
    }

    /// Yahoo can return the live quote as a second row for the period still forming.
    static func mergeLiveRow(_ candles: [Candle], _ timeframe: Timeframe) -> [Candle] {
        guard !timeframe.isIntraday, candles.count > 1 else { return candles }
        func period(_ time: Int) -> Int {
            switch timeframe {
            case .week1: return Dates.mondayOf(Dates.barDay(time))
            case .month1: return Dates.monthIndex(time)
            case .month3: return Dates.monthIndex(time) / 3
            default: return Dates.barDay(time)
            }
        }
        var merged = candles
        let last = merged[merged.count - 1], previous = merged[merged.count - 2]
        guard period(last.time) == period(previous.time) else { return candles }
        merged.removeLast()
        if timeframe == .day1 {
            merged[merged.count - 1] = last
        } else {
            merged[merged.count - 1] = Candle(
                time: previous.time, open: previous.open, high: max(previous.high, last.high),
                low: min(previous.low, last.low), close: last.close, adjClose: last.adjClose,
                volume: previous.volume + last.volume)
        }
        return merged
    }

    /// Port of _hourly_to_4h: every 4 hourly bars within one exchange-local day.
    static func hourlyTo4h(_ hours: [Candle], zone: TimeZone) -> [Candle] {
        let calendar = Dates.calendar(zone)
        var bars: [Candle] = []
        var day: DateComponents?
        var count = 0
        for bar in hours {
            let date = calendar.dateComponents([.year, .month, .day], from: Dates.date(bar.time))
            if date != day {
                day = date
                count = 0
            }
            if count % 4 == 0 {
                bars.append(bar)
            } else {
                var merged = bars[bars.count - 1]
                merged.high = max(merged.high, bar.high)
                merged.low = min(merged.low, bar.low)
                merged.close = bar.close
                merged.adjClose = bar.adjClose
                merged.volume += bar.volume
                bars[bars.count - 1] = merged
            }
            count += 1
        }
        return bars
    }
}
