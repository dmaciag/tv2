import Foundation

/// Ticker box input (ui/src/api/symbolApi.ts).
public enum Ticker {
    /// A formula combines tickers with `* / ^` and parentheses.
    public static func isFormula(_ input: String) -> Bool {
        input.contains { "*/()".contains($0) } || input.dropFirst().contains("^")
    }

    /// Strips spaces and exchange prefixes and upper-cases: `crypto:btcusd` becomes `BTC-USD`, `NASDAQ:aapl` becomes `AAPL`.
    public static func normalize(_ input: String) -> String {
        var s = String(input.filter { !$0.isWhitespace }).uppercased()
        s = replace(s, #"CRYPTO:([A-Z0-9]+?)USD(?![A-Z])"#, "$1-USD")
        return replace(s, #"[A-Z0-9_]+:"#, "")
    }

    private static func replace(_ s: String, _ pattern: String, _ template: String) -> String {
        let regex = try! NSRegularExpression(pattern: pattern)
        return regex.stringByReplacingMatches(
            in: s, range: NSRange(s.startIndex..., in: s), withTemplate: template)
    }
}
