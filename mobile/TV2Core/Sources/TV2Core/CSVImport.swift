import Foundation

public struct CSVImportError: LocalizedError {
    public let message: String
    public var errorDescription: String? { message }
}

/// TradingView "Export chart data": `time,open,high,low,close,...` with Unix seconds or ISO dates.
public enum CSVImport {
    public static func candles(from text: String) throws -> [Candle] {
        let lines = text.split(whereSeparator: \.isNewline).map(String.init)
        guard let header = lines.first else { throw CSVImportError(message: "The file is empty") }
        let columns = header.split(separator: ",", omittingEmptySubsequences: false).map {
            $0.trimmingCharacters(in: .whitespaces).lowercased().replacingOccurrences(of: "\u{feff}", with: "")
        }
        let needed = ["time", "open", "high", "low", "close"]
        let at = needed.compactMap { columns.firstIndex(of: $0) }
        guard at.count == needed.count else {
            throw CSVImportError(message: "Expected the columns \(needed.joined(separator: ", "))")
        }

        let iso = ISO8601DateFormatter()
        let day = DateFormatter()
        day.locale = Locale(identifier: "en_US_POSIX")
        day.timeZone = TimeZone(identifier: "UTC")
        day.dateFormat = "yyyy-MM-dd"

        var byTime: [Int: Candle] = [:]
        for (number, line) in lines.enumerated().dropFirst() {
            let cells = line.split(separator: ",", omittingEmptySubsequences: false).map(String.init)
            guard cells.count > at.max()! else {
                throw CSVImportError(message: "Line \(number + 1) is missing columns")
            }
            let raw = cells[at[0]]
            let time = Int(raw) ?? iso.date(from: raw).map(Dates.seconds) ?? day.date(from: raw).map(Dates.seconds)
            let prices = at.dropFirst().compactMap { Double(cells[$0]) }
            guard let time, prices.count == 4 else {
                throw CSVImportError(message: "Line \(number + 1) could not be read")
            }
            byTime[time] = Candle(time: time, open: prices[0], high: prices[1], low: prices[2], close: prices[3])
        }
        if byTime.isEmpty { throw CSVImportError(message: "The file has no rows") }
        return byTime.values.sorted { $0.time < $1.time }
    }
}
