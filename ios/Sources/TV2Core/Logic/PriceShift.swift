import Foundation

/// The "Change" tool: bend the prices between two bars by `factor`, with a seeded wobble so it looks like a real
/// move (ui/src/types/priceShift.ts). Same seed, same curve.
public struct PriceShift: Hashable, Sendable {
    public var from: Int
    public var to: Int
    public var factor: Double
    public var seed: UInt32

    public init(from: Int, to: Int, factor: Double, seed: UInt32) {
        self.from = from
        self.to = to
        self.factor = factor
        self.seed = seed
    }

    public static let edgeShare = 0.1
    public static let noise = 1.5

    private static func smoothstep(_ x: Double) -> Double {
        let t = min(max(x, 0), 1)
        return t * t * (3 - 2 * t)
    }

    /// mulberry32, as in the web version.
    struct SeededRandom {
        var a: UInt32

        mutating func next() -> Double {
            a = a &+ 0x6D2B_79F5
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

    static func curve(count n: Int, seed: UInt32) -> [Double] {
        let edge = max(1, Double(n) * edgeShare)
        func smooth(_ p: Double) -> Double { min(smoothstep(p / edge), smoothstep((Double(n) - p) / edge)) }
        var random = SeededRandom(a: seed)
        let steps = (0..<n).map { smooth(Double($0) + 1) - smooth(Double($0)) }
        var noisy = steps.map { $0 + noise * abs($0) * random.normal() }

        func sign(_ x: Double) -> Int { x > 0 ? 1 : (x < 0 ? -1 : 0) }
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
            if size > 0 { for i in k..<j { noisy[i] -= excess * abs(steps[i]) / size } }
            k = j
        }

        var curve = [0.0]
        for step in noisy { curve.append(curve[curve.count - 1] + step) }
        return curve
    }

    public func apply(to candles: [Candle]) -> [Candle] {
        let start = candles.firstIndex { $0.time >= from } ?? -1
        var end = candles.count - 1
        while end >= 0 && candles[end].time > to { end -= 1 }
        if start < 0 || end < start || factor == 1 { return candles }

        let curve = Self.curve(count: end - start + 1, seed: seed)
        func factorAt(_ share: Double) -> Double { pow(factor, share) }

        return candles.enumerated().map { i, c in
            if i < start || i > end { return c }
            let p = i - start
            let open = c.open * factorAt(curve[p])
            let closeFactor = factorAt(curve[p + 1])
            let close = c.close * closeFactor
            let midFactor = factorAt((curve[p] + curve[p + 1]) / 2)
            let upperWick = (c.high - max(c.open, c.close)) * midFactor
            let lowerWick = (min(c.open, c.close) - c.low) * midFactor
            var out = c
            out.open = open
            out.close = close
            out.adjClose = c.adjClose * closeFactor
            out.high = max(open, close) + upperWick
            out.low = min(open, close) - lowerWick
            return out
        }
    }
}
