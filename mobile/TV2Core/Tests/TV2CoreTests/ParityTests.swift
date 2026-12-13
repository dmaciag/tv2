import Foundation
import XCTest

@testable import TV2Core

/// Swift ports against output recorded from the Python API and the web UI.
/// Regenerate with api/scripts/export_swift_fixtures.py and .mjs.
final class ParityTests: XCTestCase {
    private func fixture<T: Decodable>(_ name: String, _ type: T.Type) throws -> T {
        let url = try XCTUnwrap(Bundle.module.url(forResource: name, withExtension: "json", subdirectory: "Fixtures"))
        return try JSONDecoder().decode(type, from: Data(contentsOf: url))
    }

    private func assertClose(
        _ a: Double, _ b: Double, _ message: @autoclosure () -> String,
        file: StaticString = #filePath, line: UInt = #line
    ) {
        XCTAssertEqual(a, b, accuracy: 1e-9 * max(1, abs(b)), message(), file: file, line: line)
    }

    private func assertEqual(
        _ got: [Candle], _ want: [Candle], _ label: String, file: StaticString = #filePath, line: UInt = #line
    ) {
        XCTAssertEqual(got.count, want.count, "\(label) bar count", file: file, line: line)
        for (g, w) in zip(got, want) {
            guard g.time == w.time, g.volume == w.volume else {
                return XCTFail("\(label) at \(w.time): got time \(g.time) volume \(g.volume), want \(w.volume)",
                               file: file, line: line)
            }
            for (x, y) in [(g.open, w.open), (g.high, w.high), (g.low, w.low), (g.close, w.close), (g.adjClose, w.adjClose)]
            where abs(x - y) > 1e-9 * max(1, abs(y)) {
                return XCTFail("\(label) at \(w.time): \(x) != \(y)", file: file, line: line)
            }
        }
    }

    private func assertEqual(
        _ got: [IndicatorResult], _ want: [IndicatorResult], _ label: String,
        file: StaticString = #filePath, line: UInt = #line
    ) {
        XCTAssertEqual(got.map(\.id), want.map(\.id), label, file: file, line: line)
        for (g, w) in zip(got, want) {
            for (gl, wl) in zip(g.lines, w.lines) {
                XCTAssertEqual(gl.key, wl.key, file: file, line: line)
                XCTAssertEqual(gl.values.count, wl.values.count, "\(label) \(wl.key) count", file: file, line: line)
                for (p, q) in zip(gl.values, wl.values)
                where p.time != q.time || abs(p.value - q.value) > 1e-8 * max(1, abs(q.value)) {
                    return XCTFail("\(label) \(wl.key) at \(q.time): \(p.value) != \(q.value)", file: file, line: line)
                }
            }
        }
    }

    // MARK: Indicators

    private struct IndicatorCase: Decodable {
        let candles: [Candle]
        let indicators: [IndicatorResult]
    }

    func testIndicators() throws {
        for name in ["msft_1wk", "ttd_1wk", "btc_1d", "ttd_1h"] {
            let data = try fixture("indicators_\(name)", IndicatorCase.self)
            assertEqual(Indicators.calculate(data.candles), data.indicators, name)
        }
    }

    // MARK: Formulas

    private struct FormulaCase: Decodable {
        let formula: String
        let interval: String
        let series: [String: [String: [Candle]]]
        let candles: [Candle]
        let indicators: [IndicatorResult]
    }

    func testFormulaCharts() throws {
        for name in ["ttd_team_1wk", "basket_1d", "inverse_1mo", "ttd_team_4h"] {
            let data = try fixture("formula_\(name)", FormulaCase.self)
            let node = try Formula.parse(Formula.normalize(data.formula))
            let timeframe = try XCTUnwrap(Timeframe(rawValue: data.interval))
            var candles = try ArithmeticService.combine(
                node, try XCTUnwrap(data.series[data.interval]), daily: !timeframe.isIntraday)
            let base = ["1wk": "1d", "1mo": "1d", "3mo": "1d", "4h": "1h"][data.interval]
            if let base {
                let bars = try ArithmeticService.combine(
                    node, try XCTUnwrap(data.series[base]), daily: base == "1d")
                candles = ArithmeticService.group(bars, into: candles.map(\.time))
            }
            assertEqual(candles, data.candles, name)
            assertEqual(Indicators.calculate(candles), data.indicators, name)
        }
    }

    func testParser() throws {
        XCTAssertEqual(try Formula.parse("ttd/(aapl^0.5*msft^0.25)").tickers, ["TTD", "AAPL", "MSFT"])
        XCTAssertEqual(try Formula.parse("^GSPC*2").tickers, ["^GSPC"])
        XCTAssertEqual(try Formula.parse("2/BTC").tickers, ["BTC-USD"])
        XCTAssertEqual(try Formula.parse("A^-2").value(["A": 4]), 0.0625, accuracy: 1e-12)
        for bad in ["", "A+B", "(A", "A B", "A^B"] {
            XCTAssertThrowsError(try Formula.parse(bad), bad)
        }
    }

    func testTickers() {
        XCTAssertEqual(Ticker.normalize("BATS:TSLA/BATS:NVDA"), "TSLA/NVDA")
        XCTAssertEqual(Ticker.normalize("crypto:btcusd"), "BTC-USD")
        XCTAssertEqual(Ticker.normalize("CRYPTOCAP:BTC"), "BTC")
        XCTAssertTrue(Ticker.isFormula("A/B"))
        XCTAssertTrue(Ticker.isFormula("A^2"))
        XCTAssertFalse(Ticker.isFormula("^GSPC"))
        XCTAssertEqual(Ticker.resolve("ftm"), "WFTM-USD")
        XCTAssertTrue(Ticker.isValid("EURUSD=X"))
        XCTAssertFalse(Ticker.isValid("../ETC"))
    }

    // MARK: Transforms

    private struct SyntheticCase: Decodable {
        let base: String
        let size: Int
        let candles: [Candle]
        let merged: [Candle]
    }

    func testSyntheticTimeframes() throws {
        for name in ["2d", "3wk", "2mo", "6h", "8h", "6mo"] {
            let data = try fixture("synthetic_\(name)", SyntheticCase.self)
            let base = try XCTUnwrap(Timeframe(rawValue: data.base))
            assertEqual(Transforms.merge(data.candles, base: base, size: data.size), data.merged, name)
        }
    }

    private struct ShiftCase: Decodable {
        struct Shift: Decodable {
            let from, to: Int
            let factor: Double
            let seed: UInt32
            let result: [Candle]
        }
        let candles: [Candle]
        let cases: [Shift]
    }

    func testPriceShift() throws {
        let data = try fixture("price_shift", ShiftCase.self)
        for shift in data.cases {
            let got = Transforms.shift(
                data.candles, from: shift.from, to: shift.to, factor: shift.factor, seed: shift.seed)
            assertEqual(got, shift.result, "seed \(shift.seed)")
        }
    }

    // MARK: Fractal

    private struct FractalCase: Decodable {
        let candles: [Candle]
        let match: FractalMatch?
        let error: String?
    }

    func testFractal() throws {
        for name in ["msft_1wk", "btc_1d", "ttd_1d", "nvda_1wk", "short"] {
            let data = try fixture("fractal_\(name)", FractalCase.self)
            guard let want = data.match else {
                XCTAssertThrowsError(try Fractal.find(data.candles), name) {
                    XCTAssertEqual($0.localizedDescription, data.error)
                }
                continue
            }
            let got = try Fractal.find(data.candles)
            XCTAssertEqual(got.small, want.small, name)
            XCTAssertEqual(got.big, want.big, name)
            assertClose(got.correlation, want.correlation, name)
            assertClose(got.priceScale, want.priceScale, name)
        }
    }

    // MARK: Explode

    private struct ExplodeCase: Decodable {
        struct Result: Decodable {
            let id: String
            let candles: [Candle]
            let indicators: [IndicatorResult]
        }
        let symbol: String
        let interval: String
        let from, to: Int
        let variation: String
        let candles: [Candle]
        let scenarios: [Result]
    }

    func testExplode() throws {
        for name in ["stock_1wk", "stock_1d", "stock_4h", "crypto_1d", "stock_3mo"] {
            let data = try fixture("explode_\(name)", ExplodeCase.self)
            let got = try Explode.candles(
                symbol: data.symbol, interval: try XCTUnwrap(Timeframe(rawValue: data.interval)),
                candles: data.candles, from: data.from, to: data.to,
                variation: try XCTUnwrap(Variation(rawValue: data.variation)))
            XCTAssertEqual(got.map(\.scenario.id), data.scenarios.map(\.id))
            for (g, w) in zip(got, data.scenarios) {
                assertEqual(g.candles, w.candles, "\(name) \(w.id)")
                assertEqual(g.indicators, w.indicators, "\(name) \(w.id)")
                XCTAssertLessThan(g.maxOHLCError, 1e-9, name)
            }
        }
    }

    // MARK: Data handling

    func testSHA1() {
        XCTAssertEqual(SHA1.hex("abc"), "a9993e364706816aba3e25717850c26c9cd0d89d")
        XCTAssertEqual(SHA1.hex(""), "da39a3ee5e6b4b0d3255bfef95601890afd80709")
        XCTAssertEqual(
            SHA1.hex(String(repeating: "a", count: 1000)), "291e9a6c66994949b57ba5e650361e98fc36b1ba")
    }

    func testYahooParsingAndFourHourBars() throws {
        // Two New York days of hourly bars, five then two, plus a row Yahoo left empty.
        let open = 1_704_205_800  // 2024-01-02 09:30 New York
        let stamps = (0..<5).map { open + $0 * 3600 } + [open + 86_400, open + 86_400 + 3600, open + 86_400 + 7200]
        let values = "[1,2,3,4,5,6,7,null]"
        let json = """
            {"chart":{"result":[{"meta":{"exchangeTimezoneName":"America/New_York"},
            "timestamp":\(stamps),"indicators":{"quote":[{"open":\(values),"high":\(values),
            "low":\(values),"close":\(values),"volume":[1,1,1,1,1,1,1,null]}]}}]}}
            """
        let bars = try YahooClient.parse(Data(json.utf8), ticker: "X", timeframe: .hour4)
        XCTAssertEqual(bars.map(\.time), [open, open + 4 * 3600, open + 86_400])
        XCTAssertEqual(bars.map(\.open), [1, 5, 6])
        XCTAssertEqual(bars.map(\.close), [4, 5, 7])
        XCTAssertEqual(bars.map(\.volume), [4, 1, 2])

        // Daily bars become midnight UTC of each date; a second row for the last date is the live quote.
        let dailyStamps = [open, open + 86_400, open + 86_400 + 3600]
        let dailyJSON = """
            {"chart":{"result":[{"meta":{"exchangeTimezoneName":"America/New_York"},
            "timestamp":\(dailyStamps),"indicators":{"quote":[{"open":[1,2,3],"high":[1,2,3],
            "low":[1,2,3],"close":[1,2,3],"volume":[1,1,1]}]}}]}}
            """
        let daily = try YahooClient.parse(Data(dailyJSON.utf8), ticker: "X", timeframe: .day1)
        XCTAssertEqual(daily.map(\.time), [1_704_153_600, 1_704_240_000])
        XCTAssertEqual(daily.map(\.close), [1, 3])
    }

    func testCryptoDaysToWeeks() {
        let monday = 1_704_067_200  // 2024-01-01
        var days: [CryptoDay] = []
        for i in 0..<9 {
            let price = Double(i)
            days.append(CryptoDay(
                time: monday + i * 86_400, open: price, high: price + 2, low: price, close: price + 1, coins: 3))
        }
        let weeks = CandleService.daysToBars(days, .week1, anchor: monday + 14 * 86_400)
        XCTAssertEqual(weeks.map(\.time), [monday, monday + 7 * 86_400])
        XCTAssertEqual(weeks[0].open, 0)
        XCTAssertEqual(weeks[0].close, 7)
        XCTAssertEqual(weeks[0].high, 8)
    }

    func testCacheAndCSVRoundTrip() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let candles = try CSVImport.candles(
            from: "time,open,high,low,close,MACD\n1540944000,2,3,1,2.5,\n1540857600,1,2,0.5,1.5,\n")
        XCTAssertEqual(candles.map(\.time), [1_540_857_600, 1_540_944_000])
        XCTAssertEqual(candles[0].adjClose, 1.5)

        let cache = CandleCache(root: root)
        try cache.save(CachedSeries(ticker: "AAA", interval: "1d", fetchedAt: CandleCache.timestamp(), candles: candles))
        XCTAssertEqual(cache.load("AAA", "1d")?.candles, candles)
        XCTAssertNil(cache.load("AAA", "1wk"))
        XCTAssertGreaterThan(cache.sizeInBytes(), 0)
        XCTAssertThrowsError(try CSVImport.candles(from: "a,b\n1,2\n"))
    }

    func testSavedViews() {
        var state = AppState()
        state.saveView(ticker: "msft", interval: "1wk", range: TimeRange(from: 1, to: 2))
        state.saveView(ticker: "TTD", interval: "1d", range: TimeRange(from: 1, to: 2))
        state.saveView(ticker: "MSFT", interval: "1wk", range: TimeRange(from: 3, to: 4))
        XCTAssertEqual(state.savedViews.map(\.ticker), ["TTD", "MSFT"])
        XCTAssertEqual(state.savedViews.map(\.from), [1, 3])
        state.reorderViews([state.savedViews[1].id])
        XCTAssertEqual(state.savedViews.map(\.ticker), ["MSFT", "TTD"])
        XCTAssertTrue(state.hasView("msft", "1wk"))
        state.deleteView(state.savedViews[0].id)
        XCTAssertEqual(state.savedViews.map(\.ticker), ["TTD"])
    }
}
