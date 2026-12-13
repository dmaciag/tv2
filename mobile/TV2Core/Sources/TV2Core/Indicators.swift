import Foundation

/// Port of api/app/indicators and indicator_service.py. NaN means "no value", as in pandas.
public enum Indicators {
    public static let defaultIDs = ["adx", "macd"]

    public static func calculate(_ candles: [Candle], ids: [String] = defaultIDs) -> [IndicatorResult] {
        ids.compactMap { id in
            switch id {
            case "adx": return adx(candles)
            case "macd": return macd(candles)
            default: return nil
            }
        }
    }

    static func seededAverage(_ values: [Double], length: Int, alpha: Double) -> [Double] {
        var out = [Double](repeating: .nan, count: values.count)
        let valid = values.indices.filter { !values[$0].isNaN }
        if valid.count < length { return out }

        let first = valid[0]
        let start = first + length - 1
        var sum = 0.0
        for i in first...start { sum += values[i] }
        out[start] = sum / Double(length)
        var i = start + 1
        while i < values.count {
            out[i] = alpha * values[i] + (1 - alpha) * out[i - 1]
            i += 1
        }
        return out
    }

    static func ema(_ values: [Double], _ length: Int) -> [Double] {
        seededAverage(values, length: length, alpha: 2 / Double(length + 1))
    }

    static func rma(_ values: [Double], _ length: Int) -> [Double] {
        seededAverage(values, length: length, alpha: 1 / Double(length))
    }

    static func adx(_ candles: [Candle], diLength: Int = 14, smoothing: Int = 14) -> IndicatorResult {
        let n = candles.count
        var plusDM = [Double](repeating: .nan, count: n)
        var minusDM = [Double](repeating: .nan, count: n)
        var trueRange = [Double](repeating: .nan, count: n)
        for i in 1..<max(n, 1) {
            let bar = candles[i], prev = candles[i - 1]
            let up = bar.high - prev.high
            let down = prev.low - bar.low
            plusDM[i] = (up > down && up > 0) ? up : 0
            minusDM[i] = (down > up && down > 0) ? down : 0
            trueRange[i] = max(bar.high - bar.low, abs(bar.high - prev.close), abs(bar.low - prev.close))
        }

        let tr = rma(trueRange, diLength)
        let plusSmoothed = rma(plusDM, diLength)
        let minusSmoothed = rma(minusDM, diLength)
        var plusDI = [Double](repeating: .nan, count: n)
        var minusDI = [Double](repeating: .nan, count: n)
        var dx = [Double](repeating: .nan, count: n)
        for i in 0..<n {
            plusDI[i] = 100 * plusSmoothed[i] / tr[i]
            minusDI[i] = 100 * minusSmoothed[i] / tr[i]
            var sum = plusDI[i] + minusDI[i]
            if sum == 0 { sum = 1 }
            dx[i] = 100 * abs(plusDI[i] - minusDI[i]) / sum
        }

        // A simple rolling mean, not RMA: this is what matches TradingView.
        var adx = [Double](repeating: .nan, count: n)
        if n >= smoothing {
            for i in (smoothing - 1)..<n {
                var sum = 0.0
                for j in (i - smoothing + 1)...i { sum += dx[j] }
                if sum.isFinite { adx[i] = sum / Double(smoothing) }
            }
        }

        return IndicatorResult(id: "adx", name: "ADX / DMI", lines: [
            line("adx", "ADX", candles, adx),
            line("plus_di", "+DI", candles, plusDI),
            line("minus_di", "-DI", candles, minusDI),
        ])
    }

    static func macd(_ candles: [Candle], fast: Int = 12, slow: Int = 26, signal: Int = 9) -> IndicatorResult {
        let closes = candles.map(\.close)
        let quick = ema(closes, fast), long = ema(closes, slow)
        let macd = closes.indices.map { quick[$0] - long[$0] }
        return IndicatorResult(id: "macd", name: "MACD", lines: [
            line("macd", "MACD", candles, macd),
            line("signal", "Signal", candles, ema(macd, signal)),
        ])
    }

    private static func line(_ key: String, _ label: String, _ candles: [Candle], _ values: [Double]) -> IndicatorLine {
        var points: [IndicatorPoint] = []
        points.reserveCapacity(values.count)
        for (candle, value) in zip(candles, values) where !value.isNaN {
            points.append(IndicatorPoint(time: candle.time, value: value))
        }
        return IndicatorLine(key: key, label: label, values: points)
    }
}
