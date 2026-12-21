import Foundation
import TV2Core

/// Pure helpers for the chart: scales, ticks and number formats. Kept out of the view so they are easy to check.
enum ChartMath {
    /// Maps values to y inside a pane. `topMargin`/`bottomMargin` are shares of the pane left empty.
    struct Scale {
        var low: Double
        var high: Double
        var logarithmic: Bool
        var top: CGFloat
        var height: CGFloat
        var topMargin: CGFloat
        var bottomMargin: CGFloat

        private func f(_ v: Double) -> Double { logarithmic ? log(v) : v }

        func y(_ value: Double) -> CGFloat {
            let span = f(high) - f(low)
            let t = span == 0 ? 0.5 : (f(value) - f(low)) / span
            let usable = height * (1 - topMargin - bottomMargin)
            return top + height * topMargin + usable * (1 - CGFloat(t))
        }

        func value(atY y: CGFloat) -> Double {
            let usable = height * (1 - topMargin - bottomMargin)
            let t = 1 - Double((y - top - height * topMargin) / max(usable, 1))
            let v = f(low) + t * (f(high) - f(low))
            return logarithmic ? exp(v) : v
        }
    }

    /// About `count` round values between `low` and `high`.
    static func linearTicks(low: Double, high: Double, count: Int) -> [Double] {
        guard high > low, count > 0 else { return [] }
        let rough = (high - low) / Double(count)
        let magnitude = pow(10, floor(log10(rough)))
        let normalized = rough / magnitude
        let step = (normalized < 1.5 ? 1 : normalized < 3 ? 2 : normalized < 7 ? 5 : 10) * magnitude
        var ticks: [Double] = []
        var v = (low / step).rounded(.up) * step
        while v <= high && ticks.count < 50 {
            ticks.append(v)
            v += step
        }
        return ticks
    }

    /// Values spaced evenly in log space, rounded to three significant figures.
    static func logTicks(low: Double, high: Double, count: Int) -> [Double] {
        guard low > 0, high > low, count > 1 else { return [] }
        let a = log(low), b = log(high)
        return (0..<count).map { i in
            let raw = exp(a + (b - a) * Double(i) / Double(count - 1))
            let magnitude = pow(10, floor(log10(raw)) - 2)
            return (raw / magnitude).rounded() * magnitude
        }
    }

    static func decimals(for step: Double) -> Int {
        guard step > 0 else { return 2 }
        return min(max(Int(-floor(log10(step))) + 1, 0), 6)
    }

    static func formatPrice(_ value: Double, decimals: Int = 2) -> String {
        String(format: "%.\(decimals)f", abs(value) < 1e-12 ? 0 : value)
    }

    /// Prices need more places when they are small (a zero-based chart sits near 1, a ratio near 0.02).
    static func priceDecimals(low: Double, high: Double) -> Int {
        let span = max(high - low, abs(high) * 1e-6)
        return min(max(Int(-floor(log10(span / 5))), 0) + (span >= 5 ? 0 : 1), 6).clamped(to: 2...6)
    }

    private static let utc: TimeZone = TimeZone(identifier: "UTC")!

    private static func formatter(_ format: String) -> DateFormatter {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = utc
        f.dateFormat = format
        return f
    }

    private static let year = formatter("yyyy")
    private static let monthYear = formatter("MMM yy")
    private static let monthDay = formatter("MMM d")
    private static let monthDayClock = formatter("MMM d HH:mm")
    private static let full = formatter("MMM d, yyyy")
    private static let fullClock = formatter("MMM d, yyyy HH:mm")

    /// Axis label for a bar, coarser the more time is in view.
    static func axisLabel(time: Int, visibleSeconds: Double, intraday: Bool) -> String {
        let date = Date(timeIntervalSince1970: Double(time))
        let days = visibleSeconds / 86_400
        if intraday && days < 30 { return monthDayClock.string(from: date) }
        if days > 900 { return year.string(from: date) }
        if days > 120 { return monthYear.string(from: date) }
        return monthDay.string(from: date)
    }

    static func barLabel(time: Int, intraday: Bool) -> String {
        let date = Date(timeIntervalSince1970: Double(time))
        return (intraday ? fullClock : full).string(from: date)
    }
}

extension Comparable {
    func clamped(to range: ClosedRange<Self>) -> Self { min(max(self, range.lowerBound), range.upperBound) }
}
