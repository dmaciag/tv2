import Foundation

public struct Candle: Codable, Hashable, Sendable {
    /// Bar open time, Unix seconds (UTC).
    public var time: Int
    public var open: Double
    public var high: Double
    public var low: Double
    public var close: Double
    public var adjClose: Double
    public var volume: Int

    public init(time: Int, open: Double, high: Double, low: Double, close: Double, adjClose: Double? = nil, volume: Int = 0) {
        self.time = time
        self.open = open
        self.high = high
        self.low = low
        self.close = close
        self.adjClose = adjClose ?? close
        self.volume = volume
    }

    public var isUp: Bool { close >= open }

    enum CodingKeys: String, CodingKey {
        case time, open, high, low, close, volume
        case adjClose = "adj_close"
    }
}

public struct IndicatorPoint: Codable, Hashable, Sendable {
    public let time: Int
    public let value: Double

    public init(time: Int, value: Double) {
        self.time = time
        self.value = value
    }
}

public struct IndicatorLine: Codable, Hashable, Sendable {
    public let key: String
    public let label: String
    public var values: [IndicatorPoint]

    public init(key: String, label: String, values: [IndicatorPoint]) {
        self.key = key
        self.label = label
        self.values = values
    }
}

public struct IndicatorResult: Codable, Hashable, Sendable {
    public let id: String
    public let name: String
    public var lines: [IndicatorLine]

    public init(id: String, name: String, lines: [IndicatorLine]) {
        self.id = id
        self.name = name
        self.lines = lines
    }
}

/// Visible time window, Unix seconds.
public struct TimeRange: Codable, Hashable, Sendable {
    public var from: Int
    public var to: Int

    public init(from: Int, to: Int) {
        self.from = from
        self.to = to
    }
}

/// The timeframes that are downloaded (ui/src/types/candle.ts TIMEFRAMES).
public enum Timeframe: String, CaseIterable, Codable, Identifiable, Sendable {
    case hour1 = "1h"
    case hour4 = "4h"
    case day1 = "1d"
    case week1 = "1wk"
    case month1 = "1mo"
    case month3 = "3mo"

    public var id: String { rawValue }

    public var label: String {
        switch self {
        case .hour1: return "1H"
        case .hour4: return "4H"
        case .day1: return "1D"
        case .week1: return "1W"
        case .month1: return "1M"
        case .month3: return "3M"
        }
    }

    public var isIntraday: Bool { self == .hour1 || self == .hour4 }

    /// The next timeframe down that Explode can rebuild exactly.
    public var explodesTo: Timeframe? {
        switch self {
        case .month3: return .month1
        case .week1: return .day1
        case .day1: return .hour4
        case .hour4: return .hour1
        case .month1, .hour1: return nil
        }
    }

    /// Every timeframe these bars can be exploded into, nearest first.
    public var explodeTargets: [Timeframe] {
        var targets: [Timeframe] = []
        var next = explodesTo
        while let timeframe = next {
            targets.append(timeframe)
            next = timeframe.explodesTo
        }
        return targets
    }

    public var explodeUnavailableReason: String? {
        switch self {
        case .month1: return "Weeks straddle month boundaries, so no set of 1W bars rebuilds a month exactly"
        case .hour1: return "There is no lower timeframe than 1H"
        default: return nil
        }
    }
}

/// A downloaded timeframe, or `size` bars of `base` merged into one on the device.
public struct ChartTimeframe: Hashable, Identifiable, Sendable {
    public let value: String
    public let label: String
    public let base: Timeframe
    public let size: Int

    public var id: String { value }
    public var isSynthetic: Bool { size > 1 }

    public init(_ real: Timeframe) {
        value = real.rawValue
        label = real.label
        base = real
        size = 1
    }

    private init(_ value: String, _ label: String, _ base: Timeframe, _ size: Int) {
        self.value = value
        self.label = label
        self.base = base
        self.size = size
    }

    public static let synthetic: [ChartTimeframe] = [
        .init("2h", "2H", .hour1, 2), .init("3h", "3H", .hour1, 3),
        .init("6h", "6H", .hour1, 6), .init("8h", "8H", .hour4, 2),
        .init("2d", "2D", .day1, 2), .init("3d", "3D", .day1, 3),
        .init("2wk", "2W", .week1, 2), .init("3wk", "3W", .week1, 3),
        .init("2mo", "2M", .month1, 2), .init("6mo", "6M", .month3, 2),
    ]

    public static let all: [ChartTimeframe] = Timeframe.allCases.map(ChartTimeframe.init) + synthetic

    public static func named(_ value: String) -> ChartTimeframe? {
        all.first { $0.value == value }
    }
}
