import Foundation

/// Ports ui/src/types/synthetic.ts, zeroBase.ts and priceShift.ts.
public enum Transforms {
    // MARK: Synthetic timeframes

    private static func groupKeys(_ candles: [Candle], base: Timeframe, size: Int) -> [Int] {
        switch base {
        case .hour1, .hour4:
            // Every `size` bars within one UTC day.
            var keys: [Int] = []
            var day: Int?
            var slot = 0
            var group = 0
            for c in candles {
                let d = Dates.floorDiv(c.time, Dates.secondsPerDay)
                slot = d == day ? slot + 1 : 0
                day = d
                if slot % size == 0 { group += 1 }
                keys.append(group)
            }
            return keys
        case .day1:
            return candles.indices.map { $0 / size }
        case .week1:
            return candles.map { Dates.floorDiv(Dates.barDay($0.time) + 3, 7 * size) }
        case .month1:
            return candles.map { Dates.floorDiv(month($0.time), size) }
        case .month3:
            return candles.map { Dates.floorDiv(month($0.time), 3 * size) }
        }
    }

    private static func month(_ time: Int) -> Int {
        Dates.monthIndex(Dates.barDay(time) * Dates.secondsPerDay)
    }

    public static func merge(_ candles: [Candle], base: Timeframe, size: Int) -> [Candle] {
        let keys = groupKeys(candles, base: base, size: size)
        var merged: [Candle] = []
        for (i, c) in candles.enumerated() {
            if i > 0, keys[i] == keys[i - 1] {
                var bar = merged[merged.count - 1]
                bar.high = max(bar.high, c.high)
                bar.low = min(bar.low, c.low)
                bar.close = c.close
                bar.adjClose = c.adjClose
                bar.volume += c.volume
                merged[merged.count - 1] = bar
            } else {
                merged.append(c)
            }
        }
        return merged
    }

    // MARK: Zero base

    /// Multiply every price by `factor` (volume is left alone).
    public static func scale(_ candles: [Candle], by factor: Double) -> [Candle] {
        candles.map { c in
            var bar = c
            bar.open *= factor
            bar.high *= factor
            bar.low *= factor
            bar.close *= factor
            bar.adjClose *= factor
            return bar
        }
    }

    /// The factor that turns the lowest low into 1; nil if there is no positive low to base on.
    public static func zeroBaseFactor(_ candles: [Candle]) -> Double? {
        guard let lowest = candles.map(\.low).min(), lowest.isFinite, lowest > 0 else { return nil }
        return 1 / lowest
    }

    // MARK: Change (price shift)

    static let edgeShare = 0.1
    static let shiftNoise = 1.5

    private static func smoothstep(_ x: Double) -> Double {
        let t = min(max(x, 0), 1)
        return t * t * (3 - 2 * t)
    }

    /// mulberry32, with JavaScript's 32-bit wrapping.
    private struct Random {
        var a: UInt32

        mutating func next() -> Double {
            a = a &+ 0x6d2b_79f5
            var t = (a ^ (a >> 15)) &* (a | 1)
            t ^= t &+ ((t ^ (t >> 7)) &* (t | 61))
            return Double(t ^ (t >> 14)) / 4_294_967_296
        }

        mutating func normal() -> Double {
            let u = next()
            let v = next()
            return (-2 * log(1 - u)).squareRoot() * cos(2 * Double.pi * v)
        }
    }

    private static func sign(_ x: Double) -> Int { x > 0 ? 1 : (x < 0 ? -1 : 0) }

    private static func shiftCurve(_ n: Int, seed: UInt32) -> [Double] {
        let edge = max(1, Double(n) * edgeShare)
        func smooth(_ p: Int) -> Double {
            min(smoothstep(Double(p) / edge), smoothstep(Double(n - p) / edge))
        }
        var random = Random(a: seed)
        let steps = (0..<n).map { smooth($0 + 1) - smooth($0) }
        var noisy: [Double] = []
        for step in steps { noisy.append(step + shiftNoise * abs(step) * random.normal()) }

        var k = 0
        while k < n {
            var j = k
            while j < n && sign(steps[j]) == sign(steps[k]) { j += 1 }
            var size = 0.0
            var excess = 0.0
            for i in k..<j {
                size += abs(steps[i])
                excess += noisy[i] - steps[i]
            }
            if size > 0 {
                for i in k..<j { noisy[i] -= (excess * abs(steps[i])) / size }
            }
            k = j
        }

        var curve = [0.0]
        for step in noisy { curve.append(curve[curve.count - 1] + step) }
        return curve
    }

    /// Move the bars between `from` and `to` by up to `factor`, easing in and out.
    public static func shift(_ candles: [Candle], from: Int, to: Int, factor: Double, seed: UInt32) -> [Candle] {
        let start = candles.firstIndex { $0.time >= from }
        let end = candles.lastIndex { $0.time <= to }
        guard let start, let end, end >= start, factor != 1 else { return candles }

        let curve = shiftCurve(end - start + 1, seed: seed)
        func factorAt(_ share: Double) -> Double { pow(factor, share) }

        var result = candles
        for i in start...end {
            let c = candles[i]
            let p = i - start
            let open = c.open * factorAt(curve[p])
            let closeFactor = factorAt(curve[p + 1])
            let close = c.close * closeFactor
            let midFactor = factorAt((curve[p] + curve[p + 1]) / 2)
            let upperWick = (c.high - max(c.open, c.close)) * midFactor
            let lowerWick = (min(c.open, c.close) - c.low) * midFactor
            result[i].open = open
            result[i].close = close
            result[i].adjClose = c.adjClose * closeFactor
            result[i].high = max(open, close) + upperWick
            result[i].low = min(open, close) - lowerWick
        }
        return result
    }
}
