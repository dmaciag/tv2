import Foundation

enum Dates {
    static let secondsPerDay = 86_400
    static let utc = calendar(TimeZone(identifier: "UTC")!)

    static func calendar(_ zone: TimeZone) -> Calendar {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = zone
        return calendar
    }

    static func date(_ seconds: Int) -> Date {
        Date(timeIntervalSince1970: TimeInterval(seconds))
    }

    static func seconds(_ date: Date) -> Int {
        Int(date.timeIntervalSince1970.rounded(.down))
    }

    /// Python and JS `round(time / 86400)`: the calendar day a daily-or-longer bar belongs to.
    static func barDay(_ time: Int) -> Int {
        Int((Double(time) / Double(secondsPerDay)).rounded(.toNearestOrEven))
    }

    /// Months since year 0, UTC.
    static func monthIndex(_ time: Int) -> Int {
        let parts = utc.dateComponents([.year, .month], from: date(time))
        return parts.year! * 12 + parts.month! - 1
    }

    static func monthStart(_ monthIndex: Int) -> Int {
        seconds(utc.date(from: DateComponents(year: monthIndex / 12, month: monthIndex % 12 + 1, day: 1))!)
    }

    static func floorDiv(_ a: Int, _ b: Int) -> Int {
        let q = a / b
        return (a % b != 0) && ((a < 0) != (b < 0)) ? q - 1 : q
    }

    /// Monday of the week containing the day number (days since 1970-01-01, a Thursday).
    static func mondayOf(_ day: Int) -> Int {
        day - (((day + 3) % 7) + 7) % 7
    }
}
