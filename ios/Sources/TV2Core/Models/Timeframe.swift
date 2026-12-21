import Foundation

/// A timeframe the API can serve (ui/src/types/candle.ts `TIMEFRAMES`).
public enum Timeframe: String, Codable, CaseIterable, Hashable, Sendable {
    case h1 = "1h", h4 = "4h", d1 = "1d", w1 = "1wk", m1 = "1mo", m3 = "3mo"

    public var label: String {
        switch self {
        case .h1: "1H"
        case .h4: "4H"
        case .d1: "1D"
        case .w1: "1W"
        case .m1: "1M"
        case .m3: "3M"
        }
    }

    public var isIntraday: Bool { self == .h1 || self == .h4 }

    /// The lower timeframe Explode rebuilds this one from (`EXPLODE_TO`).
    public var explodeTarget: Timeframe? {
        switch self {
        case .m3: .m1
        case .w1: .d1
        case .d1: .h4
        case .h4: .h1
        case .m1, .h1: nil
        }
    }

    /// Why Explode isn't offered (`EXPLODE_UNAVAILABLE`).
    public var explodeUnavailableReason: String? {
        switch self {
        case .m1: "Weeks straddle month boundaries, so no set of 1W bars rebuilds a month exactly"
        case .h1: "There is no lower timeframe than 1H"
        default: nil
        }
    }
}

/// A timeframe calculated on the device: `size` bars of `base` merged into one (`SYNTHETIC_TIMEFRAMES`).
public struct SyntheticTimeframe: Hashable, Sendable {
    public let label: String
    public let value: String
    public let base: Timeframe
    public let size: Int

    public static let all: [SyntheticTimeframe] = [
        .init(label: "2H", value: "2h", base: .h1, size: 2),
        .init(label: "3H", value: "3h", base: .h1, size: 3),
        .init(label: "6H", value: "6h", base: .h1, size: 6),
        .init(label: "8H", value: "8h", base: .h4, size: 2),
        .init(label: "2D", value: "2d", base: .d1, size: 2),
        .init(label: "3D", value: "3d", base: .d1, size: 3),
        .init(label: "2W", value: "2wk", base: .w1, size: 2),
        .init(label: "3W", value: "3wk", base: .w1, size: 3),
        .init(label: "2M", value: "2mo", base: .m1, size: 2),
        .init(label: "6M", value: "6mo", base: .m3, size: 2),
    ]
}

/// Anything a chart can be switched to: a real timeframe or a synthetic one. Saved views store its raw string.
public enum ChartTimeframe: Codable, Hashable, Sendable {
    case real(Timeframe)
    case synthetic(SyntheticTimeframe)

    public init?(rawValue: String) {
        if let real = Timeframe(rawValue: rawValue) {
            self = .real(real)
        } else if let synthetic = SyntheticTimeframe.all.first(where: { $0.value == rawValue }) {
            self = .synthetic(synthetic)
        } else {
            return nil
        }
    }

    public var rawValue: String {
        switch self {
        case .real(let tf): tf.rawValue
        case .synthetic(let tf): tf.value
        }
    }

    public var label: String {
        switch self {
        case .real(let tf): tf.label
        case .synthetic(let tf): tf.label
        }
    }

    /// The timeframe whose bars are downloaded (the base, for a synthetic one).
    public var base: Timeframe {
        switch self {
        case .real(let tf): tf
        case .synthetic(let tf): tf.base
        }
    }

    public var synthetic: SyntheticTimeframe? {
        if case .synthetic(let tf) = self { return tf }
        return nil
    }

    public init(from decoder: Decoder) throws {
        let raw = try decoder.singleValueContainer().decode(String.self)
        guard let value = ChartTimeframe(rawValue: raw) else {
            throw DecodingError.dataCorrupted(
                .init(codingPath: decoder.codingPath, debugDescription: "Unknown timeframe \(raw)"))
        }
        self = value
    }

    public func encode(to encoder: Encoder) throws {
        var container = encoder.singleValueContainer()
        try container.encode(rawValue)
    }
}
