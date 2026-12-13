import Foundation

/// Ports ui/src/api/symbolApi.ts, api/app/tickers.py and TICKER_PATTERN.
public enum Ticker {
    private static let cryptoShorthands = [
        "BTC": "BTC-USD",
        "ETH": "ETH-USD",
        "XRP": "XRP-USD",
        "DOGE": "DOGE-USD",
        "FTM": "WFTM-USD",
        "FTM-USD": "WFTM-USD",
    ]

    /// Uppercases, removes spaces and strips TradingView exchange prefixes:
    /// `BATS:TSLA/BATS:NVDA` becomes `TSLA/NVDA`, `CRYPTO:BTCUSD` becomes `BTC-USD`.
    public static func normalize(_ input: String) -> String {
        var s = input.components(separatedBy: .whitespacesAndNewlines).joined().uppercased()
        s = s.replacingOccurrences(
            of: "CRYPTO:([A-Z0-9]+?)USD(?![A-Z])", with: "$1-USD", options: .regularExpression)
        s = s.replacingOccurrences(of: "[A-Z0-9_]+:", with: "", options: .regularExpression)
        return s
    }

    /// A leading `^` is an index ticker (`^GSPC`), not a power.
    public static func isFormula(_ input: String) -> Bool {
        input.contains { "*/()".contains($0) } || input.dropFirst().contains("^")
    }

    public static func resolve(_ ticker: String) -> String {
        let upper = ticker.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        return cryptoShorthands[upper] ?? upper
    }

    public static func isValid(_ ticker: String) -> Bool {
        ticker.range(of: "^\\^?[A-Z0-9][A-Z0-9.=-]{0,15}$", options: .regularExpression) != nil
    }
}
