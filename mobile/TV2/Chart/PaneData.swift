import Foundation
import TV2Core

/// One drawn candle. When more bars are visible than can be drawn, neighbours are merged.
struct DrawnBar: Identifiable {
    let id: Int
    let x: Double
    let halfWidth: Double
    let open, high, low, close: Double
}

struct DrawnPoint: Identifiable {
    let id: String
    let x: Double
    let value: Double
    let series: String
}

@MainActor
enum PaneData {
    private static let maxDrawn = 500

    /// Visible indices plus one each side, and how many bars share a drawn bar.
    private static func slice(_ model: ChartModel) -> (range: ClosedRange<Int>, step: Int)? {
        guard !model.candles.isEmpty else { return nil }
        let first = max(0, Int(model.window.lo.rounded(.down)) - 1)
        let last = min(model.candles.count - 1, Int(model.window.hi.rounded(.up)) + 1)
        guard first <= last else { return nil }
        let step = max(1, Int((model.window.span / Double(maxDrawn)).rounded(.up)))
        // Groups start on multiples of `step`, so they don't shimmer while panning.
        return ((first / step * step)...last, step)
    }

    static func bars(_ model: ChartModel) -> [DrawnBar] {
        guard let (range, step) = slice(model) else { return [] }
        return stride(from: range.lowerBound, through: range.upperBound, by: step).map { start in
            let group = model.candles[start..<min(start + step, model.candles.count)]
            var high = -Double.infinity, low = Double.infinity
            for bar in group {
                high = max(high, bar.high)
                low = min(low, bar.low)
            }
            return DrawnBar(
                id: start, x: Double(start) + Double(group.count - 1) / 2,
                halfWidth: 0.35 * Double(group.count),
                open: group[group.startIndex].open, high: high, low: low,
                close: group[group.endIndex - 1].close)
        }
    }

    static func points(_ model: ChartModel, _ indicator: IndicatorResult) -> [DrawnPoint] {
        guard let (range, step) = slice(model) else { return [] }
        var points: [DrawnPoint] = []
        for line in indicator.lines {
            let series = "\(indicator.id).\(line.key)"
            guard let values = model.lines[series] else { continue }
            for i in stride(from: range.lowerBound, through: range.upperBound, by: step) where !values[i].isNaN {
                points.append(DrawnPoint(id: "\(series).\(i)", x: Double(i), value: values[i], series: series))
            }
        }
        return points
    }

    static func priceDomain(_ model: ChartModel, log: Bool) -> ClosedRange<Double> {
        if let manual = model.domains[ChartModel.pricePane] { return manual }
        guard let visible = model.visibleIndices else { return 1...2 }
        var high = -Double.infinity, low = Double.infinity
        for bar in model.candles[visible] {
            high = max(high, bar.high)
            low = min(low, bar.low)
        }
        guard high.isFinite, low.isFinite else { return 1...2 }
        if high <= low {
            let pad = max(abs(high) * 0.01, 1e-8)
            return (low - pad)...(high + pad)
        }
        if log && low > 0 {
            let factor = pow(high / low, 0.05)
            return (low / factor)...(high * factor)
        }
        let pad = (high - low) * 0.05
        return (low - pad)...(high + pad)
    }

    static func indicatorDomain(_ model: ChartModel, _ indicator: IndicatorResult) -> ClosedRange<Double> {
        if let manual = model.domains[indicator.id] { return manual }
        var high = -Double.infinity, low = Double.infinity
        if let visible = model.visibleIndices {
            for line in indicator.lines {
                guard let values = model.lines["\(indicator.id).\(line.key)"] else { continue }
                for i in visible where !values[i].isNaN {
                    high = max(high, values[i])
                    low = min(low, values[i])
                }
            }
        }
        if indicator.id == "macd" {
            high = max(high, 0)
            low = min(low, 0)
        }
        guard high.isFinite, low.isFinite, high > low else { return -1...1 }
        let pad = (high - low) * 0.08
        return (low - pad)...(high + pad)
    }

    /// About three x labels, on whole bars.
    static func ticks(_ model: ChartModel) -> [Double] {
        guard let visible = model.visibleIndices else { return [] }
        let step = max(1, Int(model.window.span / 3.5))
        let first = (visible.lowerBound + step - 1) / step * step
        return stride(from: first, through: visible.upperBound, by: step).map(Double.init)
    }
}
