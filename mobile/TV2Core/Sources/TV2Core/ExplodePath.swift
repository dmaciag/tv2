import Foundation

/// Port of api/app/scenarios/path.py. Deterministic: the "texture" is the asset's own returns.
struct TickLayout {
    let spans: [(first: Int, last: Int)]
    let total: Int
    let waypointTicks: [Int]

    init(_ bars: [SubBar], tickHours: Double) {
        var spans: [(first: Int, last: Int)] = []
        var tick = 0
        for bar in bars {
            if bar.gapHours > 0 {
                tick += max(1, Int((bar.gapHours / tickHours * ExplodePath.gapTickWeight).rounded(.toNearestOrEven)))
            }
            let length = max(2, Int((bar.hours / tickHours).rounded(.toNearestOrEven)))
            spans.append((tick, tick + length))
            tick += length
        }
        self.spans = spans
        total = tick
        waypointTicks = spans.flatMap { Array(($0.first + 1)..<$0.last) }
    }
}

struct Texture {
    let steps: [Double]

    init(_ closes: [Double]) {
        let positive = closes.allSatisfy { $0 > 0 }
        var returns: [Double] = []
        for i in 1..<max(closes.count, 1) {
            let r = positive ? log(closes[i]) - log(closes[i - 1]) : closes[i] - closes[i - 1]
            if r.isFinite { returns.append(r) }
        }
        var spread = 0.0
        var mean = 0.0
        if returns.count > 1 {
            mean = returns.reduce(0, +) / Double(returns.count)
            spread = (returns.reduce(0) { $0 + ($1 - mean) * ($1 - mean) } / Double(returns.count)).squareRoot()
        }
        steps = spread > 0 ? returns.map { min(max(($0 - mean) / spread, -4), 4) } : [0]
    }

    func take(_ count: Int, barIndex: Int, variant: Int) -> [Double] {
        let offset = barIndex * count + variant * (steps.count / 4 + 1)
        let taken = (0..<count).map { steps[(offset + $0) % steps.count] }
        return variant % 2 == 1 ? taken.reversed() : taken
    }
}

enum ExplodePath {
    static let gapTickWeight = 0.08
    static let tickHours: [Timeframe: Double] = [.hour4: 1.0 / 12, .day1: 0.5, .week1: 0.5, .month3: 3.25]
    static let textureScale: [Timeframe: Double] = [.hour4: 1.0, .day1: 1.0, .week1: 1.0, .month3: 0.8]

    static func path(
        open: Double, high: Double, low: Double, close: Double, plan: [Anchor],
        layout: TickLayout, steps: [Double], textureScale: Double
    ) -> [Double] {
        func value(_ level: AnchorLevel) -> Double {
            switch level {
            case .high: return high
            case .low: return low
            case .share(let s): return low + s * (high - low)
            }
        }

        var waypoints: [(tick: Int, value: Double, band: (Double, Double)?)] = [(0, open, nil)]
        for (tick, anchor) in anchorTicks(plan, layout) {
            waypoints.append((tick, value(anchor.level), anchor.band))
        }
        waypoints.append((layout.total, close, nil))

        let sigma = textureScale * (high - low) / Double(layout.total).squareRoot()
        var path = [Double](repeating: 0, count: layout.total + 1)
        for k in 0..<(waypoints.count - 1) {
            let (a, va, _) = waypoints[k]
            let (b, vb, band) = waypoints[k + 1]
            var walk = [0.0]
            var sum = 0.0
            for i in a..<b {
                sum += steps[i]
                walk.append(sum)
            }
            let lo = band.map { value(.share($0.0)) } ?? low
            let hi = band.map { value(.share($0.1)) } ?? high
            for i in 0...(b - a) {
                let frac = Double(i) / Double(b - a)
                let wiggle = (walk[i] - frac * walk[b - a]) * sigma
                path[a + i] = reflect(va + (vb - va) * frac + wiggle, lo, hi)
            }
        }

        for waypoint in waypoints { path[waypoint.tick] = waypoint.value }
        return path
    }

    private static func anchorTicks(_ plan: [Anchor], _ layout: TickLayout) -> [(Int, Anchor)] {
        let candidates = layout.waypointTicks
        let extremes = plan.indices.filter { plan[$0].level.isExtreme }
        let i1 = extremes[0], i2 = extremes[1]
        var t1 = extremeTick(plan[i1].at, layout)
        var t2 = extremeTick(plan[i2].at, layout)
        if t2 <= t1 {
            if let later = candidates.first(where: { $0 > t1 }) {
                t2 = later
            } else {
                t1 = candidates.last { $0 < t2 }!
            }
        }
        var ticks = [i1: t1, i2: t2]

        for (i, anchor) in plan.enumerated() where ticks[i] == nil {
            let lo = ticks.filter { $0.key < i }.values.max() ?? 0
            let hi = ticks.filter { $0.key > i }.values.min() ?? layout.total
            let wanted = extremeTick(anchor.at, layout)
            var closest: Int?
            for candidate in candidates where candidate > lo && candidate < hi {
                if closest == nil || abs(candidate - wanted) < abs(closest! - wanted) { closest = candidate }
            }
            if let closest { ticks[i] = closest }
        }
        return ticks.sorted { $0.value < $1.value }.map { ($0.value, plan[$0.key]) }
    }

    private static func extremeTick(_ at: Double, _ layout: TickLayout) -> Int {
        let lengths = layout.spans.map { Double($0.last - $0.first) }
        let total = lengths.reduce(0, +)
        var running = 0.0
        let ends = lengths.map { length -> Double in
            running += length
            return running / total
        }
        let k = min(ends.firstIndex { $0 > at } ?? lengths.count, lengths.count - 1)
        let start = k > 0 ? ends[k - 1] : 0
        let within = (at - start) / (ends[k] - start)
        let (first, last) = layout.spans[k]
        let interior = Array((first + 1)..<last)
        return interior[Int(((0.2 + 0.6 * within) * Double(interior.count - 1)).rounded(.toNearestOrEven))]
    }

    /// Fold a value back inside [low, high] as if the edges were mirrors.
    private static func reflect(_ value: Double, _ low: Double, _ high: Double) -> Double {
        let span = high - low
        var folded = fmod(value - low, 2 * span)
        if folded < 0 { folded += 2 * span }
        return low + (folded > span ? 2 * span - folded : folded)
    }

    static func splitVolume(_ total: Int, _ ranges: [Double]) -> [Int] {
        if total <= 0 { return [Int](repeating: 0, count: ranges.count) }
        var mean = ranges.reduce(0, +) / Double(ranges.count)
        if mean == 0 { mean = 1 }
        let weights = ranges.map { $0 + 0.1 * mean }
        let sum = weights.reduce(0, +)
        let raw = weights.map { Double(total) * $0 / sum }
        var shares = raw.map { Int($0.rounded(.down)) }
        let order = raw.indices.sorted {
            let a = raw[$0] - Double(shares[$0]), b = raw[$1] - Double(shares[$1])
            return a != b ? a > b : $0 > $1
        }
        let left = total - shares.reduce(0, +)
        for i in order.prefix(max(0, left)) { shares[i] += 1 }
        return shares
    }
}
