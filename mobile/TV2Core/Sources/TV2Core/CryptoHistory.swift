import Foundation
#if canImport(SQLite3)
import SQLite3
#else
import CSQLite
#endif

public struct CryptoDay: Sendable {
    public let time: Int
    public let open, high, low, close, coins: Double

    public init(time: Int, open: Double, high: Double, low: Double, close: Double, coins: Double) {
        self.time = time
        self.open = open
        self.high = high
        self.low = low
        self.close = close
        self.coins = coins
    }
}

/// Read-only view of api/db/crypto.db: daily bars older than what Yahoo has.
public struct CryptoHistory: Sendable {
    public let path: String

    public init(path: String) {
        self.path = path
    }

    public func dailyBefore(_ symbol: String, _ before: Int) -> [CryptoDay] {
        guard FileManager.default.fileExists(atPath: path) else { return [] }
        var db: OpaquePointer?
        defer { sqlite3_close(db) }
        guard sqlite3_open_v2(path, &db, SQLITE_OPEN_READONLY, nil) == SQLITE_OK else { return [] }

        var statement: OpaquePointer?
        defer { sqlite3_finalize(statement) }
        let sql = "SELECT time, open, high, low, close, volume FROM candles"
            + " WHERE symbol = ? AND interval = '1d' AND time < ? ORDER BY time"
        guard sqlite3_prepare_v2(db, sql, -1, &statement, nil) == SQLITE_OK else { return [] }
        let transient = unsafeBitCast(-1, to: sqlite3_destructor_type.self)
        sqlite3_bind_text(statement, 1, symbol, -1, transient)
        sqlite3_bind_int64(statement, 2, sqlite3_int64(before))

        var days: [CryptoDay] = []
        while sqlite3_step(statement) == SQLITE_ROW {
            days.append(CryptoDay(
                time: Int(sqlite3_column_int64(statement, 0)),
                open: sqlite3_column_double(statement, 1),
                high: sqlite3_column_double(statement, 2),
                low: sqlite3_column_double(statement, 3),
                close: sqlite3_column_double(statement, 4),
                coins: sqlite3_column_double(statement, 5)))
        }
        return days
    }
}
