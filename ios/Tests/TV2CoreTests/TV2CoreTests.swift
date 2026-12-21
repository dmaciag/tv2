import Foundation
import XCTest
@testable import TV2Core

/// The expected numbers for the ported maths come from running the original TypeScript (ui/src/types/*.ts) on the
/// same input, so these fail if the Swift port drifts from the web version.
final class LogicTests: XCTestCase {
    static func fixture(_ n: Int, step: Int, start: Int) -> [Candle] {
        (0..<n).map { i in
            let x = Double(i)
            let base: Double = 100 + 20 * sin(x / 5) + x * 0.3
            let c: Double = base + 3 * cos(x / 2)
            return Candle(time: start + i * step, open: base, high: max(base, c) + 1.5, low: min(base, c) - 1.2,
                          close: c, adjClose: c * 0.9, volume: 1000 + i * 10)
        }
    }

    static let day0 = 1_600_000_000 - 1_600_000_000 % 86_400

    func testPriceShiftMatchesWeb() {
        let weekly = Self.fixture(60, step: 7 * 86_400, start: Self.day0)
        let shifted = PriceShift(from: weekly[10].time, to: weekly[40].time, factor: 1.3, seed: 12345).apply(to: weekly)
        XCTAssertEqual(shifted[10].open, 121.185949, accuracy: 1e-5)
        XCTAssertEqual(shifted[10].close, 120.913972, accuracy: 1e-5)
        XCTAssertEqual(shifted[11].high, 156.201773, accuracy: 1e-5)
        XCTAssertEqual(shifted[13].high, 154.230650, accuracy: 1e-5)
        XCTAssertEqual(shifted[0], weekly[0]) // outside the span: untouched
        XCTAssertEqual(PriceShift(from: weekly[10].time, to: weekly[40].time, factor: 1, seed: 1).apply(to: weekly), weekly)
    }

    func testMergeMatchesWeb() {
        let weekly = Self.fixture(60, step: 7 * 86_400, start: Self.day0)
        let threeWeeks = Synthetic.merge(weekly, base: .w1, size: 3)
        XCTAssertEqual(threeWeeks[0].time, 1_599_955_200)
        XCTAssertEqual(threeWeeks[0].high, 104.5, accuracy: 1e-9)
        XCTAssertEqual(threeWeeks[0].volume, 1000)
        XCTAssertEqual(threeWeeks[1].open, 104.273387, accuracy: 1e-5)
        XCTAssertEqual(threeWeeks[1].volume, 3060)

        let hourly = Self.fixture(80, step: 3600, start: Self.day0 + 13 * 3600)
        let twoHours = Synthetic.merge(hourly, base: .h1, size: 2)
        XCTAssertEqual(twoHours[0].time, 1_600_002_000)
        XCTAssertEqual(twoHours[0].close, 106.906134, accuracy: 1e-5)
        XCTAssertEqual(twoHours[1].volume, 2050)
    }

    func testZeroBase() {
        let bars = Self.fixture(60, step: 7 * 86_400, start: Self.day0)
        let factor = ZeroBase.factor(for: bars)!
        XCTAssertEqual(factor, 0.01165145647687807, accuracy: 1e-12)
        XCTAssertEqual(ZeroBase.scale(bars, by: factor).map(\.low).min()!, 1, accuracy: 1e-9)
        XCTAssertNil(ZeroBase.factor(for: []))
    }

    func testTickerInput() {
        XCTAssertEqual(Ticker.normalize("nasdaq:aapl"), "AAPL")
        XCTAssertEqual(Ticker.normalize("crypto:btcusd"), "BTC-USD")
        XCTAssertEqual(Ticker.normalize(" ttd / (aapl^0.5 * msft^0.5)"), "TTD/(AAPL^0.5*MSFT^0.5)")
        XCTAssertTrue(Ticker.isFormula("A^2"))
        XCTAssertFalse(Ticker.isFormula("^GSPC"))
        XCTAssertFalse(Ticker.isFormula("BTC-USD"))
    }

    func testTimeframes() {
        XCTAssertEqual(ChartTimeframe(rawValue: "1wk"), .real(.w1))
        XCTAssertEqual(ChartTimeframe(rawValue: "2wk")?.base, .w1)
        XCTAssertNil(ChartTimeframe(rawValue: "5y"))
        XCTAssertEqual(Timeframe.w1.explodeTarget?.explodeTarget, .h4)
        XCTAssertNil(Timeframe.m1.explodeTarget)
    }
}

final class APIClientTests: XCTestCase {
    struct Stub: HTTPTransport {
        var status = 200
        var body: String
        var seen: @Sendable (URLRequest) -> Void = { _ in }

        func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
            seen(request)
            let response = HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: nil, headerFields: nil)!
            return (Data(body.utf8), response)
        }
    }

    func testDecodesChartAndSendsFormulaToArithmeticEndpoint() async throws {
        let json = """
        {"ticker":"AAPL","interval":"1wk","source":"cache","fetched_at":"2026-01-01T00:00:00Z",
         "candles":[{"time":1,"open":1,"high":2,"low":0.5,"close":1.5,"adj_close":1.4,"volume":10}],
         "indicators":[{"id":"macd","name":"MACD","params":{"fast":12},"lines":[{"key":"macd","label":"MACD","values":[{"time":1,"value":0.1}]}]}]}
        """
        final class Box: @unchecked Sendable { var url: URL? }
        let box = Box()
        let api = APIClient(transport: Stub(body: json, seen: { box.url = $0.url }))
        let chart = try await api.chart("TTD/(AAPL^0.5)", interval: .w1, force: true)
        XCTAssertEqual(chart.candles[0].adjClose, 1.4)
        XCTAssertEqual(chart.indicators[0].lines[0].values[0].value, 0.1)
        XCTAssertTrue(box.url!.path.hasSuffix("/api/arithmetic/chart"))
        XCTAssertTrue(box.url!.absoluteString.contains("formula=TTD%2F(AAPL%5E0.5)"))
        XCTAssertTrue(box.url!.absoluteString.contains("force=true"))
    }

    func testErrorCarriesTheAPIsDetail() async {
        let api = APIClient(transport: Stub(status: 400, body: #"{"detail":"Explode isn't available for 1mo"}"#))
        do {
            _ = try await api.explode("AAPL", interval: .m1, range: TimeRange(from: 1, to: 2), variation: .realistic)
            XCTFail("should have thrown")
        } catch let error as HTTPError {
            XCTAssertEqual(error.status, 400)
            XCTAssertEqual(error.message, "Explode isn't available for 1mo")
        } catch {
            XCTFail("wrong error \(error)")
        }
    }

    func testNotFoundMeansNoSavedState() async throws {
        let api = APIClient(transport: Stub(status: 404, body: #"{"detail":"No chart opened in that panel yet"}"#))
        let panel = try await api.panel("left")
        XCTAssertNil(panel)
    }

    func testEncodesSnakeCaseBody() throws {
        let body = ExplodeCandlesRequest(symbol: "A", interval: .d1, candles: [], fromTime: 1, toTime: 2, scenarios: ["x"], variation: .strong)
        let json = String(decoding: try APIClient.encoder.encode(body), as: UTF8.self)
        XCTAssertTrue(json.contains("\"from_time\":1"))
        XCTAssertTrue(json.contains("\"variation\":\"strong\""))
    }
}
