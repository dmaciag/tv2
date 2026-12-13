import Foundation

/// Ports api/app/scenarios/base.py, archetypes.py and services/explode_service.py.
enum AnchorLevel {
    case high, low
    case share(Double)

    var isExtreme: Bool {
        if case .share = self { return false }
        return true
    }
}

struct Anchor {
    let at: Double
    let level: AnchorLevel
    var band: (Double, Double)? = nil
}

struct LeanProfile {
    let firstAt, leanAt, holdAt, holdLevel, band: Double
}

public enum Variation: String, CaseIterable, Identifiable, Codable, Sendable {
    case realistic, strong, maximum

    public var id: String { rawValue }
    public var label: String { rawValue.capitalized }

    public var hint: String {
        switch self {
        case .realistic: return "Candles paced like real bars; the lower-timeframe MACDs stay fairly close"
        case .strong: return "MACDs about 3x further apart; extremes come early and price holds one side, so candles step"
        case .maximum: return "MACDs as far apart as the bars allow; the first lower bar sets the whole range (clearly synthetic)"
        }
    }

    var profile: LeanProfile {
        switch self {
        case .realistic: return LeanProfile(firstAt: 0.20, leanAt: 0.55, holdAt: 0.72, holdLevel: 0.75, band: 0.50)
        case .strong: return LeanProfile(firstAt: 0.06, leanAt: 0.20, holdAt: 0.92, holdLevel: 0.92, band: 0.15)
        case .maximum: return LeanProfile(firstAt: 0.03, leanAt: 0.10, holdAt: 0.97, holdLevel: 0.97, band: 0.06)
        }
    }
}

public enum Scenario: String, CaseIterable, Identifiable, Codable, Sendable {
    case momentumChasing = "momentum_chasing"
    case trendRiding = "trend_riding"
    case momentumFading = "momentum_fading"
    case contrarian

    public var id: String { rawValue }

    public var name: String {
        switch self {
        case .momentumChasing: return "Momentum chasing"
        case .trendRiding: return "Trend riding"
        case .momentumFading: return "Momentum fading"
        case .contrarian: return "Contrarian"
        }
    }

    public var hint: String {
        switch self {
        case .momentumChasing: return "Each bar leans the way the lower-timeframe MACD histogram points"
        case .trendRiding: return "Each bar leans the way the lower-timeframe MACD line points"
        case .momentumFading: return "Each bar leans against the lower-timeframe MACD histogram"
        case .contrarian: return "Each bar leans opposite to the lower-timeframe MACD line"
        }
    }

    func plan(macdUp: Bool, histogramUp: Bool, profile: LeanProfile) -> [Anchor] {
        let up: Bool
        switch self {
        case .momentumChasing: up = histogramUp
        case .trendRiding: up = macdUp
        case .momentumFading: up = !histogramUp
        case .contrarian: up = !macdUp
        }
        let band = up ? (1 - profile.band, 1.0) : (0.0, profile.band)
        return [
            Anchor(at: profile.firstAt, level: up ? .low : .high),
            Anchor(at: profile.leanAt, level: up ? .high : .low),
            Anchor(at: profile.holdAt, level: .share(up ? profile.holdLevel : 1 - profile.holdLevel), band: band),
        ]
    }
}

/// MACD(12, 26, 9) of the bars generated so far.
private struct MomentumTracker {
    var fast: Double?
    var slow = 0.0
    var signal = 0.0

    func context(fallbackUp: Bool) -> (macdUp: Bool, histogramUp: Bool) {
        guard let fast else { return (fallbackUp, fallbackUp) }
        let line = fast - slow
        return (line >= 0, line >= signal)
    }

    mutating func update(_ close: Double) {
        guard var value = fast else {
            fast = close
            slow = close
            signal = 0
            return
        }
        value += 2.0 / 13 * (close - value)
        fast = value
        slow += 2.0 / 27 * (close - slow)
        signal += 2.0 / 10 * ((value - slow) - signal)
    }
}

public struct ExplodeError: LocalizedError {
    public let message: String
    public var errorDescription: String? { message }
}

public struct ExplodedScenario: Sendable {
    public let scenario: Scenario
    public let candles: [Candle]
    public let indicators: [IndicatorResult]
    /// Largest difference between the original bars and these bars re-aggregated.
    public let maxOHLCError: Double
}

public enum Explode {
    static let warmupSubBars = 150.0
    static let maxGeneratedBars = 50_000

    /// One timeframe down, for each requested scenario.
    public static func candles(
        symbol: String, interval: Timeframe, candles input: [Candle], from: Int, to: Int,
        scenarios: [Scenario] = Scenario.allCases, variation: Variation = .realistic
    ) throws -> [ExplodedScenario] {
        guard interval.explodesTo != nil else {
            throw ExplodeError(message: "Explode isn't available for \(interval.rawValue)")
        }
        let candles = input.sorted { $0.time < $1.time }
        let visible = candles.indices.filter { candles[$0].time >= from && candles[$0].time <= to }
        guard let first = visible.first, let last = visible.last else {
            throw ExplodeError(message: "No market data for \(symbol) in that range")
        }

        let market = Market.of(try Formula.parse(symbol).tickers)
        let perParent = Sessions.subBars(market, interval, candles[first].time).count
        let allowed = maxGeneratedBars / (perParent * scenarios.count)
        if visible.count > allowed {
            throw ExplodeError(message: "\(visible.count) bars are visible; zoom in to \(allowed) or fewer to explode")
        }
        let start = max(0, first - Int((warmupSubBars / Double(perParent)).rounded(.up)))
        let texture = Texture(candles.map(\.close))
        let barsOf = (start...last).map { Sessions.subBars(market, interval, candles[$0].time) }
        let tickHours = ExplodePath.tickHours[interval]!
        let textureScale = ExplodePath.textureScale[interval]!

        var results: [ExplodedScenario] = []
        for (variant, scenario) in Scenario.allCases.enumerated() where scenarios.contains(scenario) {
            var momentum = MomentumTracker()
            var groups: [[Candle]] = []
            for i in start...last {
                let parent = candles[i]
                let context = momentum.context(fallbackUp: parent.close >= parent.open)
                let bars = barsOf[i - start]
                let group = explodeBar(
                    parent,
                    plan: scenario.plan(
                        macdUp: context.macdUp, histogramUp: context.histogramUp, profile: variation.profile),
                    bars: bars, layout: TickLayout(bars, tickHours: tickHours),
                    texture: texture, textureScale: textureScale, barIndex: i, variant: variant)
                for bar in group { momentum.update(bar.close) }
                groups.append(group)
            }
            let subCandles = groups.flatMap { $0 }
            let indicators = Indicators.calculate(subCandles)

            let visibleGroups = Array(groups[(first - start)...])
            let cutoff = visibleGroups[0][0].time
            var error = 0.0
            for (j, group) in visibleGroups.enumerated() {
                error = max(error, reaggregationError(candles[first + j], group))
            }
            let trimmed = indicators.map { indicator -> IndicatorResult in
                var copy = indicator
                copy.lines = indicator.lines.map { original in
                    var line = original
                    line.values = original.values.filter { $0.time >= cutoff }
                    return line
                }
                return copy
            }
            results.append(ExplodedScenario(
                scenario: scenario, candles: subCandles.filter { $0.time >= cutoff },
                indicators: trimmed, maxOHLCError: error))
        }
        return results
    }

    /// Port of explodeDown in ui/src/types/explode.ts: one level at a time until `into`.
    public static func down(
        symbol: String, interval: Timeframe, candles: [Candle], from: Int, to: Int,
        into: Timeframe, scenario: Scenario, variation: Variation
    ) throws -> (candles: [Candle], indicators: [IndicatorResult]) {
        var interval = interval
        var candles = candles
        var from = from
        var to = to
        var indicators: [IndicatorResult] = []
        while interval != into {
            guard let next = interval.explodesTo else {
                throw ExplodeError(message: "Explode isn't available for \(interval.rawValue)")
            }
            let result = try Self.candles(
                symbol: symbol, interval: interval, candles: candles, from: from, to: to,
                scenarios: [scenario], variation: variation)[0]
            candles = result.candles
            indicators = result.indicators
            interval = next
            from = candles[0].time
            to = candles[candles.count - 1].time
        }
        return (candles, indicators)
    }

    private static func explodeBar(
        _ parent: Candle, plan: [Anchor], bars: [SubBar], layout: TickLayout,
        texture: Texture, textureScale: Double, barIndex: Int, variant: Int
    ) -> [Candle] {
        let open = parent.open, close = parent.close
        let high = max(parent.high, open, close)
        let low = min(parent.low, open, close)

        let path: [Double]
        if high > low {
            let steps = texture.take(layout.total, barIndex: barIndex, variant: variant)
            path = ExplodePath.path(
                open: open, high: high, low: low, close: close, plan: plan,
                layout: layout, steps: steps, textureScale: textureScale)
        } else {
            path = [Double](repeating: open, count: layout.total + 1)
        }

        let adjRatio = parent.close != 0 ? parent.adjClose / parent.close : 1
        let pieces = layout.spans.map { Array(path[$0.first...$0.last]) }
        let volumes = ExplodePath.splitVolume(parent.volume, pieces.map { $0.max()! - $0.min()! })
        return (0..<bars.count).map { i in
            let piece = pieces[i]
            let end = piece[piece.count - 1]
            return Candle(
                time: bars[i].stamp, open: piece[0], high: piece.max()!, low: piece.min()!,
                close: end, adjClose: end * adjRatio, volume: volumes[i])
        }
    }

    private static func reaggregationError(_ parent: Candle, _ group: [Candle]) -> Double {
        max(
            abs(group[0].open - parent.open),
            abs(group.map(\.high).max()! - parent.high),
            abs(group.map(\.low).min()! - parent.low),
            abs(group[group.count - 1].close - parent.close))
    }
}
