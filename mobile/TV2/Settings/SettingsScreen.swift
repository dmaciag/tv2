import SwiftUI
import TV2Core
import UniformTypeIdentifiers

struct SettingsScreen: View {
    @Environment(AppModel.self) private var app
    @State private var size = 0
    @State private var ticker = ""
    @State private var timeframe = Timeframe.day1
    @State private var picking = false
    @State private var confirmingClear = false
    @State private var message: String?

    var body: some View {
        NavigationStack {
            Form {
                Section("Downloaded data") {
                    LabeledContent("Cache size", value: ByteCountFormatter.string(
                        fromByteCount: Int64(size), countStyle: .file))
                    Button("Clear cache", role: .destructive) { confirmingClear = true }
                }
                Section {
                    TextField("Ticker, e.g. BTC-USD", text: $ticker)
                        .textInputAutocapitalization(.characters)
                        .autocorrectionDisabled()
                    Picker("Timeframe", selection: $timeframe) {
                        ForEach(Timeframe.allCases) { Text($0.label).tag($0) }
                    }
                    Button("Choose CSV file…") { picking = true }
                        .disabled(ticker.trimmingCharacters(in: .whitespaces).isEmpty)
                } header: {
                    Text("Import TradingView CSV")
                } footer: {
                    Text(message ?? "Replaces the cached bars for that ticker and timeframe. Force download replaces them again.")
                }
            }
            .navigationTitle("Settings")
            .onAppear { size = app.cache.sizeInBytes() }
            .confirmationDialog(
                "Clear all downloaded data? Imported CSV files are removed too.",
                isPresented: $confirmingClear, titleVisibility: .visible
            ) {
                Button("Clear cache", role: .destructive) {
                    try? app.cache.clear()
                    app.seedCache()
                    size = app.cache.sizeInBytes()
                }
            }
            .fileImporter(isPresented: $picking, allowedContentTypes: [.commaSeparatedText, .plainText]) { result in
                importFile(result)
            }
        }
    }

    private func importFile(_ result: Result<URL, Error>) {
        do {
            let url = try result.get()
            let scoped = url.startAccessingSecurityScopedResource()
            defer { if scoped { url.stopAccessingSecurityScopedResource() } }
            let symbol = Ticker.resolve(Ticker.normalize(ticker))
            guard Ticker.isValid(symbol) else { throw MarketDataError.invalidTicker(symbol) }
            let candles = try CSVImport.candles(from: String(contentsOf: url, encoding: .utf8))
            try app.cache.save(CachedSeries(
                ticker: symbol, interval: timeframe.rawValue,
                fetchedAt: CandleCache.timestamp(), candles: candles))
            size = app.cache.sizeInBytes()
            message = "Imported \(candles.count) bars into \(symbol) \(timeframe.label)."
        } catch {
            message = error.localizedDescription
        }
    }
}
