import Foundation

public enum Variation: String, Codable, CaseIterable, Hashable, Sendable {
    case realistic, strong, maximum

    public var label: String { rawValue.capitalized }

    public var hint: String {
        switch self {
        case .realistic: "Candles paced like real bars; the lower-timeframe MACDs stay fairly close"
        case .strong: "MACDs about 3x further apart; extremes come early and price holds one side, so candles step"
        case .maximum: "MACDs as far apart as the bars allow; the first lower bar sets the whole range (clearly synthetic)"
        }
    }
}

public enum Market: String, Codable, Sendable {
    case stock, crypto, fx
}

public struct ExplodeScenario: Codable, Hashable, Sendable, Identifiable {
    public var id: String
    public var name: String
    public var description: String
    public var candles: [Candle]
    public var indicators: [IndicatorResult]
    /// Largest difference between the original bars and these bars re-aggregated; 0 means identical OHLC.
    public var maxOhlcError: Double
}

public struct ExplodeResult: Codable, Hashable, Sendable {
    public var ticker: String
    public var interval: Timeframe
    public var subInterval: Timeframe
    public var market: Market
    public var fromTime: Int
    public var toTime: Int
    public var parentBars: Int
    public var variation: Variation
    public var scenarios: [ExplodeScenario]
}

/// Body of `POST /api/explode/candles`: explode bars you already hold (used for the second level down).
public struct ExplodeCandlesRequest: Codable, Sendable {
    public var symbol: String
    public var interval: Timeframe
    public var candles: [Candle]
    public var fromTime: Int
    public var toTime: Int
    public var scenarios: [String]?
    public var variation: Variation

    public init(symbol: String, interval: Timeframe, candles: [Candle], fromTime: Int, toTime: Int,
                scenarios: [String]? = nil, variation: Variation) {
        self.symbol = symbol
        self.interval = interval
        self.candles = candles
        self.fromTime = fromTime
        self.toTime = toTime
        self.scenarios = scenarios
        self.variation = variation
    }
}

public struct FractalBox: Codable, Hashable, Sendable {
    public var start: Int
    public var end: Int
    public var low: Double
    public var high: Double
}

public struct FractalMatch: Codable, Hashable, Sendable {
    public var small: FractalBox
    public var big: FractalBox
    public var correlation: Double
    public var timeScale: Double
    public var priceScale: Double
}

public struct SavedViewInput: Codable, Hashable, Sendable {
    public var ticker: String
    public var interval: ChartTimeframe
    public var from: Int
    public var to: Int

    public init(ticker: String, interval: ChartTimeframe, from: Int, to: Int) {
        self.ticker = ticker
        self.interval = interval
        self.from = from
        self.to = to
    }
}

public struct SavedView: Codable, Hashable, Sendable, Identifiable {
    public var id: Int
    public var ticker: String
    public var interval: ChartTimeframe
    public var from: Int
    public var to: Int
    public var position: Int
    public var updatedAt: String
}
