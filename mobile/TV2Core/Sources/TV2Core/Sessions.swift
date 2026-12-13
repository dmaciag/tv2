import Foundation

/// Port of api/app/scenarios/sessions.py: which lower-timeframe bars make up a parent bar.
struct Market {
    let name: String
    let zone: TimeZone
    /// nil for round-the-clock markets.
    let sessionOpen: (hour: Int, minute: Int)?
    let sessionHours: Double
    let weekdays: Int

    static let stock = Market(
        name: "stock", zone: TimeZone(identifier: "America/New_York")!, sessionOpen: (9, 30),
        sessionHours: 6.5, weekdays: 5)
    static let crypto = Market(
        name: "crypto", zone: TimeZone(identifier: "UTC")!, sessionOpen: nil, sessionHours: 24, weekdays: 7)
    static let fx = Market(
        name: "fx", zone: TimeZone(identifier: "Europe/London")!, sessionOpen: nil, sessionHours: 24, weekdays: 5)

    static func of(_ tickers: Set<String>) -> Market {
        let cryptoSuffix = "-(USD|USDT|USDC|EUR|GBP|JPY|BTC|ETH)$"
        if !tickers.isEmpty, tickers.allSatisfy({ $0.range(of: cryptoSuffix, options: .regularExpression) != nil }) {
            return crypto
        }
        if !tickers.isEmpty, tickers.allSatisfy({ $0.hasSuffix("=X") }) { return fx }
        return stock
    }
}

struct SubBar {
    let stamp: Int
    let hours: Double
    var gapHours: Double = 0
}

enum Sessions {
    /// A wall-clock time on a calendar day (days since 1970-01-01) in a time zone.
    private static func at(day: Int, hour: Int, minute: Int, zone: TimeZone) -> Int {
        var parts = Dates.utc.dateComponents([.year, .month, .day], from: Dates.date(day * Dates.secondsPerDay))
        parts.hour = hour
        parts.minute = minute
        return Dates.seconds(Dates.calendar(zone).date(from: parts)!)
    }

    /// Monday is 0.
    private static func weekday(_ day: Int) -> Int {
        day - Dates.mondayOf(day)
    }

    static func subBars(_ market: Market, _ interval: Timeframe, _ parentTime: Int) -> [SubBar] {
        let overnight = 24 - market.sessionHours
        let day = Dates.barDay(parentTime)

        switch interval {
        case .month3:
            let first = Dates.monthIndex(day * Dates.secondsPerDay)
            return (0..<3).map { k in
                let start = Dates.monthStart(first + k)
                let startDay = start / Dates.secondsPerDay
                let length = Dates.monthStart(first + k + 1) / Dates.secondsPerDay - startDay
                let trading = market.weekdays == 7
                    ? length
                    : (0..<length).filter { weekday(startDay + $0) < market.weekdays }.count
                return SubBar(stamp: start, hours: Double(trading) * market.sessionHours, gapHours: k > 0 ? overnight : 0)
            }
        case .week1:
            return (0..<market.weekdays).map { d in
                SubBar(stamp: (day + d) * Dates.secondsPerDay, hours: market.sessionHours, gapHours: d > 0 ? overnight : 0)
            }
        case .day1:
            guard let open = market.sessionOpen else {
                return (0..<6).map { SubBar(stamp: at(day: day, hour: 4 * $0, minute: 0, zone: market.zone), hours: 4) }
            }
            let start = at(day: day, hour: open.hour, minute: open.minute, zone: market.zone)
            let second = at(day: day, hour: open.hour + 4, minute: open.minute, zone: market.zone)
            return [SubBar(stamp: start, hours: 4), SubBar(stamp: second, hours: market.sessionHours - 4)]
        case .hour4:
            guard let open = market.sessionOpen else {
                return (0..<4).map { SubBar(stamp: parentTime + 3600 * $0, hours: 1) }
            }
            let calendar = Dates.calendar(market.zone)
            var closing = calendar.dateComponents([.year, .month, .day], from: Dates.date(parentTime))
            closing.hour = open.hour
            closing.minute = open.minute
            let close = Dates.seconds(calendar.date(from: closing)!) + Int(market.sessionHours * 3600)
            var bars: [SubBar] = []
            var start = parentTime
            while bars.count < 4 && start < close {
                bars.append(SubBar(stamp: start, hours: min(1.0, Double(close - start) / 3600)))
                start += 3600
            }
            return bars.isEmpty ? [SubBar(stamp: parentTime, hours: 1)] : bars
        case .month1, .hour1:
            return []
        }
    }
}
