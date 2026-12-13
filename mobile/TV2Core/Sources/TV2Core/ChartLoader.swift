import Foundation

public struct ChartData: Sendable {
    public let ticker: String
    public let timeframe: ChartTimeframe
    public let source: CandleSeries.Source
    public let fetchedAt: String
    public let candles: [Candle]
    public let indicators: [IndicatorResult]
}

/// What the web ChartPanel does with a query: ticker or formula, synthetic merge, indicators.
public struct ChartLoader: Sendable {
    public let candleService: CandleService

    public init(candleService: CandleService) {
        self.candleService = candleService
    }

    public func baseSeries(_ ticker: String, _ timeframe: Timeframe, force: Bool = false) async throws -> CandleSeries {
        if Ticker.isFormula(ticker) {
            return try await ArithmeticService(candleService: candleService).candles(ticker, timeframe, force: force)
        }
        return try await candleService.candles(ticker, timeframe, force: force)
    }

    public func load(_ ticker: String, _ timeframe: ChartTimeframe, force: Bool = false) async throws -> ChartData {
        let series = try await baseSeries(ticker, timeframe.base, force: force)
        let candles = timeframe.isSynthetic
            ? Transforms.merge(series.candles, base: timeframe.base, size: timeframe.size)
            : series.candles
        return ChartData(
            ticker: series.ticker, timeframe: timeframe, source: series.source, fetchedAt: series.fetchedAt,
            candles: candles, indicators: Indicators.calculate(candles))
    }
}
