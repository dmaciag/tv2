import Foundation

/// Every call the web UI makes to the FastAPI backend (ui/src/api/*.ts), as async Swift.
/// The backend does the work that needs Python (yfinance, indicators, formulas, Explode, Fractal);
/// the device only draws and does the light client-side maths in `Logic/`.
public struct APIClient: Sendable {
    public static let defaultBaseURL = URL(string: "http://localhost:8174")!

    public var baseURL: URL
    private let transport: HTTPTransport

    public init(baseURL: URL = APIClient.defaultBaseURL, transport: HTTPTransport = URLSession.shared) {
        self.baseURL = baseURL
        self.transport = transport
    }

    // MARK: Charts (symbolApi, indicatorApi)

    /// Bars plus ADX and MACD for a ticker, or for a formula such as `TTD/(AAPL^0.5*MSFT^0.5)`.
    public func chart(_ tickerOrFormula: String, interval: Timeframe, force: Bool) async throws -> ChartData {
        if Ticker.isFormula(tickerOrFormula) {
            return try await get("/api/arithmetic/chart", query([
                "formula": tickerOrFormula, "interval": interval.rawValue, "force": String(force),
            ]))
        }
        return try await get("/api/symbols/\(encodeComponent(tickerOrFormula))/chart", query([
            "interval": interval.rawValue, "force": String(force),
        ]))
    }

    public func indicators(for candles: [Candle], ids: [String]) async throws -> [IndicatorResult] {
        struct Body: Encodable { var candles: [Candle]; var indicators: [String] }
        return try await send("POST", "/api/indicators", body: Body(candles: candles, indicators: ids))
    }

    public func fractal(in candles: [Candle]) async throws -> FractalMatch {
        struct Body: Encodable { var candles: [Candle] }
        return try await send("POST", "/api/fractal", body: Body(candles: candles))
    }

    // MARK: Explode (explodeApi)

    public func explode(_ symbol: String, interval: Timeframe, range: TimeRange, variation: Variation) async throws
        -> ExplodeResult
    {
        try await get("/api/explode", query([
            "symbol": symbol, "interval": interval.rawValue,
            "from_time": String(range.from), "to_time": String(range.to), "variation": variation.rawValue,
        ]))
    }

    public func explodeCandles(_ body: ExplodeCandlesRequest) async throws -> ExplodeResult {
        try await send("POST", "/api/explode/candles", body: body)
    }

    // MARK: Chart state (chartStateApi): what each panel last showed and where it was scrolled

    /// `nil` when nothing was saved yet (the API answers 404).
    public func panel(_ panel: String) async throws -> ChartRef? {
        try await orNil { try await get("/api/chart-state/panels/\(encodeComponent(panel))") }
    }

    public func setPanel(_ panel: String, to ref: ChartRef) async throws {
        let _: ChartRef = try await send("PUT", "/api/chart-state/panels/\(encodeComponent(panel))", body: ref)
    }

    public func savedRange(ticker: String, interval: Timeframe) async throws -> TimeRange? {
        try await orNil {
            try await get("/api/chart-state/views", query(["ticker": ticker, "interval": interval.rawValue]))
        }
    }

    public func saveRange(ticker: String, interval: Timeframe, range: TimeRange) async throws {
        let _: TimeRange = try await send(
            "PUT", "/api/chart-state/views", query: query(["ticker": ticker, "interval": interval.rawValue]),
            body: range)
    }

    // MARK: Saved views (savedViewApi)

    public func savedViews() async throws -> [SavedView] { try await get("/api/saved-views") }

    public func save(_ view: SavedViewInput) async throws -> SavedView {
        try await send("PUT", "/api/saved-views", body: view)
    }

    public func reorderSavedViews(_ ids: [Int]) async throws -> [SavedView] {
        struct Body: Encodable { var ids: [Int] }
        return try await send("PUT", "/api/saved-views/order", body: Body(ids: ids))
    }

    public func deleteSavedView(_ id: Int) async throws {
        _ = try await raw("DELETE", "/api/saved-views/\(id)")
    }

    // MARK: Symbols (symbolApi)

    public func symbols() async throws -> [SymbolRecord] { try await get("/api/symbols") }

    public func createSymbol(_ data: SymbolCreate) async throws -> SymbolRecord {
        try await send("POST", "/api/symbols", body: data)
    }

    public func updateSymbol(_ id: Int, _ data: SymbolUpdate) async throws -> SymbolRecord {
        try await send("PATCH", "/api/symbols/\(id)", body: data)
    }

    public func deleteSymbol(_ id: Int) async throws {
        _ = try await raw("DELETE", "/api/symbols/\(id)")
    }

    // MARK: Plumbing (request.ts)

    private func orNil<T>(_ call: () async throws -> T) async throws -> T? {
        do { return try await call() } catch let error as HTTPError where error.status == 404 { return nil }
    }

    private func get<T: Decodable>(_ path: String, _ query: String? = nil) async throws -> T {
        try decode(try await raw("GET", path, query: query))
    }

    private func send<T: Decodable, B: Encodable>(
        _ method: String, _ path: String, query: String? = nil, body: B
    ) async throws -> T {
        try decode(try await raw(method, path, query: query, body: try Self.encoder.encode(body)))
    }

    private func raw(_ method: String, _ path: String, query: String? = nil, body: Data? = nil) async throws -> Data {
        guard let url = URL(string: baseURL.absoluteString.trimmingSuffix("/") + path + (query.map { "?\($0)" } ?? ""))
        else { throw URLError(.badURL) }
        var request = URLRequest(url: url)
        request.httpMethod = method
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = body
        request.timeoutInterval = 120 // the first download of a long history is slow
        let (data, response) = try await transport.send(request)
        guard (200..<300).contains(response.statusCode) else {
            let detail = (try? JSONSerialization.jsonObject(with: data) as? [String: Any])?["detail"] as? String
            throw HTTPError(status: response.statusCode, message: detail ?? "Request failed (\(response.statusCode))")
        }
        return data
    }

    private func decode<T: Decodable>(_ data: Data) throws -> T {
        try Self.decoder.decode(T.self, from: data)
    }

    static let decoder: JSONDecoder = {
        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return decoder
    }()

    static let encoder: JSONEncoder = {
        let encoder = JSONEncoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase
        return encoder
    }()
}

private extension String {
    func trimmingSuffix(_ suffix: String) -> String {
        hasSuffix(suffix) ? String(dropLast(suffix.count)) : self
    }
}
