import SwiftUI

/// Colours from ui/src/components/PriceChart.tsx and ChartPanel.css, and number and date formats.
enum Style {
    static let up = color(0x26a69a)
    static let down = color(0xef5350)
    static let background = color(0x131722)
    static let text = color(0xd1d4dc)
    static let grid = color(0x2a2e39)
    static let accent = color(0x2962ff)
    static let fractal = color(0xf5c518)
    static let fallback = color(0xb2b5be)

    static let lines: [String: Color] = [
        "adx.adx": .white,
        "adx.plus_di": up,
        "adx.minus_di": down,
        "macd.macd": accent,
        "macd.signal": color(0xff6d00),
    ]

    private static func color(_ hex: Int) -> Color {
        Color(
            red: Double((hex >> 16) & 0xff) / 255,
            green: Double((hex >> 8) & 0xff) / 255,
            blue: Double(hex & 0xff) / 255)
    }

    /// More decimals for small prices (FTM trades around 0.02).
    static func price(_ value: Double) -> String {
        let magnitude = abs(value)
        var decimals = 2
        if magnitude > 0 && magnitude.isFinite {
            decimals = max(2, min(8, Int((-log10(magnitude)).rounded(.up)) + 3))
        }
        return String(format: "%.*f", decimals, value)
    }

    private static func formatter(_ format: String) -> DateFormatter {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = TimeZone(identifier: "UTC")
        formatter.dateFormat = format
        return formatter
    }

    private static let day = formatter("d MMM yyyy")
    private static let clock = formatter("d MMM yy HH:mm")

    static func date(_ time: Int, intraday: Bool) -> String {
        (intraday ? clock : day).string(from: Date(timeIntervalSince1970: TimeInterval(time)))
    }
}
