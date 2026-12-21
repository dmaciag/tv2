import Foundation

/// What a chart shows: a ticker or formula plus a real timeframe (`ChartRef`).
public struct ChartRef: Codable, Hashable, Sendable {
    public var ticker: String
    public var interval: Timeframe

    public init(ticker: String, interval: Timeframe) {
        self.ticker = ticker
        self.interval = interval
    }
}

/// A visible window in Unix seconds. The API names the keys `from` and `to`.
public struct TimeRange: Codable, Hashable, Sendable {
    public var from: Int
    public var to: Int

    public init(from: Int, to: Int) {
        self.from = from
        self.to = to
    }
}

/// A JSON value, for the indicator `params` the API returns as a free-form object.
public enum JSONValue: Codable, Hashable, Sendable {
    case number(Double)
    case string(String)
    case bool(Bool)
    case null

    public init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if c.decodeNil() { self = .null }
        else if let b = try? c.decode(Bool.self) { self = .bool(b) }
        else if let n = try? c.decode(Double.self) { self = .number(n) }
        else { self = .string(try c.decode(String.self)) }
    }

    public func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        switch self {
        case .number(let n): try c.encode(n)
        case .string(let s): try c.encode(s)
        case .bool(let b): try c.encode(b)
        case .null: try c.encodeNil()
        }
    }
}

public struct IndicatorPoint: Codable, Hashable, Sendable {
    public var time: Int
    public var value: Double
}

public struct IndicatorLine: Codable, Hashable, Sendable {
    public var key: String
    public var label: String
    public var values: [IndicatorPoint]
}

public struct IndicatorResult: Codable, Hashable, Sendable, Identifiable {
    public var id: String
    public var name: String
    public var params: [String: JSONValue]
    public var lines: [IndicatorLine]
}

public enum ChartSource: String, Codable, Sendable {
    case cache, yfinance, computed

    public var label: String {
        switch self {
        case .cache: "cached"
        case .yfinance: "downloaded"
        case .computed: "computed"
        }
    }
}

/// `GET /api/symbols/{ticker}/chart` and `GET /api/arithmetic/chart`.
public struct ChartData: Codable, Sendable {
    public var ticker: String
    public var interval: Timeframe
    public var source: ChartSource
    public var fetchedAt: String
    public var candles: [Candle]
    public var indicators: [IndicatorResult]

    public init(ticker: String, interval: Timeframe, source: ChartSource, fetchedAt: String,
                candles: [Candle], indicators: [IndicatorResult]) {
        self.ticker = ticker
        self.interval = interval
        self.source = source
        self.fetchedAt = fetchedAt
        self.candles = candles
        self.indicators = indicators
    }
}

public struct SymbolRecord: Codable, Hashable, Sendable, Identifiable {
    public var id: Int
    public var ticker: String
    public var name: String
    public var exchange: String
    public var price: Double
}

public struct SymbolCreate: Codable, Sendable {
    public var ticker: String
    public var name: String
    public var exchange: String
    public var price: Double

    public init(ticker: String, name: String, exchange: String, price: Double = 0) {
        self.ticker = ticker
        self.name = name
        self.exchange = exchange
        self.price = price
    }
}

public struct SymbolUpdate: Codable, Sendable {
    public var name: String?
    public var exchange: String?
    public var price: Double?

    public init(name: String? = nil, exchange: String? = nil, price: Double? = nil) {
        self.name = name
        self.exchange = exchange
        self.price = price
    }
}
