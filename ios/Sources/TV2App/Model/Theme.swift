import SwiftUI

extension Color {
    init(hex: UInt32, opacity: Double = 1) {
        self.init(
            .sRGB,
            red: Double((hex >> 16) & 0xFF) / 255,
            green: Double((hex >> 8) & 0xFF) / 255,
            blue: Double(hex & 0xFF) / 255,
            opacity: opacity)
    }
}

/// Chart colours (PriceChart.tsx `themes`, UP/DOWN and LINE_COLORS). Dark is the default, as on the web.
public enum ChartTheme: String, CaseIterable, Sendable {
    case dark, light

    public var toggled: ChartTheme { self == .dark ? .light : .dark }

    public var background: Color { self == .dark ? Color(hex: 0x131722) : .white }
    public var text: Color { self == .dark ? Color(hex: 0xD1D4DC) : Color(hex: 0x191919) }
    public var grid: Color { self == .dark ? Color(hex: 0x2A2E39) : Color(hex: 0xF0F3FA) }
    public var border: Color { self == .dark ? Color(hex: 0x363A45) : Color(hex: 0xD6DCDE) }
    public var accent: Color { Color(hex: 0x2962FF) }
    public var fractal: Color { self == .dark ? Color(hex: 0xF5C518) : Color(hex: 0xC9A000) }

    public static let up = Color(hex: 0x26A69A)
    public static let down = Color(hex: 0xEF5350)

    /// Line colour by `indicatorId.lineKey`.
    func lineColor(_ key: String) -> Color {
        switch key {
        case "adx.adx": text == Color(hex: 0x191919) ? Color(hex: 0x191919) : .white
        case "adx.plus_di": Self.up
        case "adx.minus_di": Self.down
        case "macd.macd": Color(hex: 0x2962FF)
        case "macd.signal": Color(hex: 0xFF6D00)
        default: Color(hex: 0xB2B5BC)
        }
    }
}
