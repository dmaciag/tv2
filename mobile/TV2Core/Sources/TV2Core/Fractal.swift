import Foundation

public struct FractalBox: Codable, Hashable, Sendable {
    public let start: Int
    public let end: Int
    public let low: Double
    public let high: Double
}

public struct FractalMatch: Codable, Hashable, Sendable {
    public let small: FractalBox
    public let big: FractalBox
    public let correlation: Double
    public let timeScale: Double
    public let priceScale: Double

    enum CodingKeys: String, CodingKey {
        case small, big, correlation
        case timeScale = "time_scale"
        case priceScale = "price_scale"
    }
}

public struct FractalError: LocalizedError {
    public let message: String
    public var errorDescription: String? { message }
}

/// Port of api/app/services/fractal_service.py.
public enum Fractal {
    static let shapePoints = 32
    static let minBars = 8
    static let minBarShare = 1.0 / 40
    static let lengthGrowth = 1.15
    static let startsPerLength = 12.0
    static let maxStarts = 400
    static let minTimeScale = 2.0
    static let minShape = 0.25
    static let minCorrelation = 0.85

    private static func round(_ x: Double) -> Int { Int(x.rounded(.toNearestOrEven)) }

    public static func find(_ candles: [Candle]) throws -> FractalMatch {
        let n = candles.count
        let smallest = max(minBars, round(Double(n) * minBarShare))
        if Double(n) < Double(smallest) * (1 + minTimeScale) {
            throw FractalError(message: "Need at least \(round(Double(smallest) * (1 + minTimeScale))) bars")
        }

        let logClose = candles.map { log($0.close) }
        let windows = windows(n, smallest)
        let count = windows.count
        var shapes = [Double]()
        shapes.reserveCapacity(count * shapePoints)
        for w in windows {
            shapes += shape(Array(logClose[w.start..<(w.start + w.length)]))
        }
        let ramp = shape((0..<shapePoints).map(Double.init))
        let moves = windows.map { w -> Double in
            var high = -Double.infinity, low = Double.infinity
            for i in w.start..<(w.start + w.length) {
                high = max(high, candles[i].high)
                low = min(low, candles[i].low)
            }
            return log(high / low)
        }
        let hasShape: [Bool] = (0..<count).map { k in
            var dot = 0.0
            for p in 0..<shapePoints { dot += shapes[k * shapePoints + p] * ramp[p] }
            return 1 - dot * dot >= minShape
        }

        var best: (correlation: Double, small: Int, big: Int)?
        shapes.withUnsafeBufferPointer { flat in
            for bigLength in Set(windows.map(\.length)).sorted() {
                let big = (0..<count).filter { windows[$0].length == bigLength && hasShape[$0] }
                let small = (0..<count).filter {
                    Double(windows[$0].length) * minTimeScale <= Double(bigLength) && hasShape[$0]
                }
                if big.isEmpty || small.isEmpty { continue }

                var top = -Double.infinity
                var pair = (small[0], big[0])
                for s in small {
                    let sStart = windows[s].start, sEnd = sStart + windows[s].length
                    for b in big {
                        let bStart = windows[b].start, bEnd = bStart + windows[b].length
                        guard sEnd <= bStart || bEnd <= sStart, moves[b] > moves[s] else { continue }
                        var dot = 0.0
                        for p in 0..<shapePoints { dot += flat[s * shapePoints + p] * flat[b * shapePoints + p] }
                        if dot > top {
                            top = dot
                            pair = (s, b)
                        }
                    }
                }
                if best == nil || top > best!.correlation { best = (top, pair.0, pair.1) }
            }
        }

        guard let found = best, found.correlation >= minCorrelation else {
            throw FractalError(message: "No pattern in these bars repeats at a larger scale")
        }

        func box(_ k: Int) -> FractalBox {
            let first = windows[k].start, last = first + windows[k].length - 1
            let slice = candles[first...last]
            return FractalBox(
                start: candles[first].time, end: candles[last].time,
                low: slice.map(\.low).min()!, high: slice.map(\.high).max()!)
        }
        return FractalMatch(
            small: box(found.small), big: box(found.big), correlation: found.correlation,
            timeScale: Double(windows[found.big].length) / Double(windows[found.small].length),
            priceScale: moves[found.big] / moves[found.small])
    }

    private static func windows(_ n: Int, _ smallest: Int) -> [(start: Int, length: Int)] {
        var result: [(start: Int, length: Int)] = []
        var length = smallest
        while length <= n - smallest {
            let step = max(1, round(Double(length) / startsPerLength), (n - length) / maxStarts)
            for start in stride(from: 0, through: n - length, by: step) {
                result.append((start, length))
            }
            length = max(length + 1, round(Double(length) * lengthGrowth))
        }
        return result
    }

    /// Resampled to a fixed number of points, centred and scaled to unit length.
    private static func shape(_ v: [Double]) -> [Double] {
        let step = Double(v.count - 1) / Double(shapePoints - 1)
        var resampled = (0..<shapePoints).map { i -> Double in
            let x = i == shapePoints - 1 ? Double(v.count - 1) : Double(i) * step
            let lower = min(Int(x), v.count - 1)
            if lower == v.count - 1 { return v[lower] }
            return v[lower] + (x - Double(lower)) * (v[lower + 1] - v[lower])
        }
        let mean = resampled.reduce(0, +) / Double(shapePoints)
        resampled = resampled.map { $0 - mean }
        let norm = resampled.reduce(0) { $0 + $1 * $1 }.squareRoot()
        return norm > 0 ? resampled.map { $0 / norm } : resampled
    }
}
