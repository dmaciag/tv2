import Foundation

/// Rescaling prices so the lowest one in view is 1 (ui/src/types/zeroBase.ts).
public enum ZeroBase {
    /// Multiply every price by `factor` (volume is left alone).
    public static func scale(_ candles: [Candle], by factor: Double) -> [Candle] {
        candles.map { c in
            var c = c
            c.open *= factor
            c.high *= factor
            c.low *= factor
            c.close *= factor
            c.adjClose *= factor
            return c
        }
    }

    /// The factor that turns the lowest low into 1; `nil` when there is no positive low to base on.
    public static func factor(for candles: [Candle]) -> Double? {
        guard let lowest = candles.map(\.low).min(), lowest.isFinite, lowest > 0 else { return nil }
        return 1 / lowest
    }
}
