import Foundation

/// One OHLCV bar. `time` is the bar's open time in Unix seconds (UTC). Mirrors the API's `Candle` schema.
public struct Candle: Codable, Hashable, Sendable {
    public var time: Int
    public var open: Double
    public var high: Double
    public var low: Double
    public var close: Double
    public var adjClose: Double
    public var volume: Int

    public init(time: Int, open: Double, high: Double, low: Double, close: Double, adjClose: Double, volume: Int) {
        self.time = time
        self.open = open
        self.high = high
        self.low = low
        self.close = close
        self.adjClose = adjClose
        self.volume = volume
    }
}

extension Array where Element == Candle {
    /// The bar open at `time` (the last one that started at or before it), by binary search.
    public func bar(at time: Int) -> Candle? {
        var lo = 0
        var hi = count
        while lo < hi {
            let mid = (lo + hi) / 2
            if self[mid].time <= time { lo = mid + 1 } else { hi = mid }
        }
        return lo > 0 ? self[lo - 1] : nil
    }

    /// Index of the first bar starting at or after `time` (count when there is none).
    public func firstIndex(atOrAfter time: Int) -> Int {
        var lo = 0
        var hi = count
        while lo < hi {
            let mid = (lo + hi) / 2
            if self[mid].time < time { lo = mid + 1 } else { hi = mid }
        }
        return lo
    }
}
