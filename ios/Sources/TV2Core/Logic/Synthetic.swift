import Foundation

/// Merging `size` bars of a base timeframe into one (ui/src/types/synthetic.ts).
public enum Synthetic {
    private static let secondsPerDay = 86_400.0

    private static func barDay(_ time: Int) -> Int { Int((Double(time) / secondsPerDay).rounded()) }

    private static let utc: Calendar = {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(identifier: "UTC")!
        return calendar
    }()

    private static func barMonth(_ time: Int) -> Int {
        let parts = utc.dateComponents([.year, .month], from: Date(timeIntervalSince1970: Double(barDay(time)) * secondsPerDay))
        return parts.year! * 12 + (parts.month! - 1)
    }

    private static func floorDiv(_ a: Int, _ b: Int) -> Int { Int((Double(a) / Double(b)).rounded(.down)) }

    /// One key per candle; neighbours with the same key are merged.
    static func groupKeys(_ candles: [Candle], base: Timeframe, size: Int) -> [String] {
        switch base {
        case .h1, .h4:
            var day = Int.min
            var slot = 0
            return candles.map { c in
                let d = floorDiv(c.time, 86_400)
                slot = d == day ? slot + 1 : 0
                day = d
                return "\(d):\(slot / size)"
            }
        case .d1:
            return candles.indices.map { String($0 / size) }
        case .w1:
            return candles.map { String(floorDiv(barDay($0.time) + 3, 7 * size)) }
        case .m1:
            return candles.map { String(floorDiv(barMonth($0.time), size)) }
        case .m3:
            return candles.map { String(floorDiv(barMonth($0.time), 3 * size)) }
        }
    }

    public static func merge(_ candles: [Candle], base: Timeframe, size: Int) -> [Candle] {
        let keys = groupKeys(candles, base: base, size: size)
        var merged: [Candle] = []
        for (i, c) in candles.enumerated() {
            if i > 0 && keys[i] == keys[i - 1] {
                merged[merged.count - 1].high = max(merged[merged.count - 1].high, c.high)
                merged[merged.count - 1].low = min(merged[merged.count - 1].low, c.low)
                merged[merged.count - 1].close = c.close
                merged[merged.count - 1].adjClose = c.adjClose
                merged[merged.count - 1].volume += c.volume
            } else {
                merged.append(c)
            }
        }
        return merged
    }
}
