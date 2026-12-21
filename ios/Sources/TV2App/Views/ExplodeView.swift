import SwiftUI
import TV2Core

/// Explode, shown in place of the chart it came from: one scenario at a time, one or two levels down
/// (ui/src/components/ExplodeModal.tsx). The panel's own chart stays underneath and keeps its zoom.
struct ExplodeView: View {
    @ObservedObject var model: ChartPanelModel
    let state: ExplodeState
    @State private var scenarioId: String?

    private let exactTolerance = 1e-9

    var body: some View {
        let theme = model.theme
        VStack(spacing: 0) {
            header(theme)
            switch state {
            case .failed(_, let message):
                Text(message).foregroundStyle(ChartTheme.down).font(.system(size: 13)).padding(12)
                    .frame(maxWidth: .infinity, alignment: .leading)
                Spacer()
            case .loading(let label):
                Spacer()
                ProgressView(label)
                Spacer()
            case .done(let result):
                if let scenario = result.scenarios.first(where: { $0.id == scenarioId }) ?? result.scenarios.first {
                    let levels = result.subInterval.explodeTarget == nil ? ExplodeLevels.one : model.explodeLevels
                    ScenarioChartView(
                        parent: result, scenario: scenario, levels: levels, theme: theme, logScale: model.logScale,
                        client: model.client)
                        .id("\(result.variation.rawValue):\(scenario.id):\(levels.rawValue)")
                }
            }
        }
        .background(theme.background)
        .foregroundStyle(theme.text)
    }

    private func header(_ theme: ChartTheme) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(title).fontWeight(.semibold)
                    if case .done(let result) = state {
                        Text("\(date(result.fromTime)) – \(date(result.toTime)) · \(result.parentBars) \(result.interval.label) bars exploded")
                            .font(.system(size: 12)).opacity(0.7)
                    }
                }
                Spacer(minLength: 8)
                Button { model.closeExplode() } label: {
                    Image(systemName: "xmark").foregroundStyle(.white).frame(width: 32, height: 32).background(Color(hex: 0xE53935))
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Close")
                .keyboardShortcut(.escape, modifiers: [])
            }
            if case .done(let result) = state {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 8) {
                        if let second = result.subInterval.explodeTarget {
                            Picker("Depth", selection: $model.explodeLevels) {
                                Text("1 level down (\(result.subInterval.label))").tag(ExplodeLevels.one)
                                Text("2 levels down (\(second.label))").tag(ExplodeLevels.two)
                            }
                            .pickerStyle(.menu)
                        }
                        Picker("Scenario", selection: Binding(
                            get: { scenarioId ?? result.scenarios.first?.id ?? "" },
                            set: { scenarioId = $0 })) {
                            ForEach(result.scenarios) { Text($0.name).tag($0.id) }
                        }
                        .pickerStyle(.menu)
                    }
                }
            }
            HStack(spacing: 4) {
                Text("Variation").font(.system(size: 12)).opacity(0.7)
                ForEach(Variation.allCases, id: \.self) { v in
                    Button(v.label) { if v != model.explodeVariation { model.changeExplodeVariation(v) } }
                        .buttonStyle(ToolButtonStyle(theme: theme, active: v == model.explodeVariation))
                        .disabled({ if case .loading = state { true } else { false } }())
                }
            }
        }
        .padding(10)
        .overlay(alignment: .bottom) { Rectangle().fill(theme.grid).frame(height: 1) }
    }

    private var title: String {
        switch state {
        case .loading(let label): "Exploding \(label)…"
        case .failed(let label, _): label
        case .done(let r):
            "\(r.ticker) · \(r.interval.label) → \(r.subInterval.label)"
                + (model.explodeLevels == .two ? (r.subInterval.explodeTarget.map { " → \($0.label)" } ?? "") : "")
        }
    }

    private func date(_ time: Int) -> String {
        ChartMath.barLabel(time: time, intraday: false)
    }
}

/// The one scenario's chart. Two levels down explodes this scenario's bars again.
struct ScenarioChartView: View {
    enum Deeper {
        case loading
        case done(ExplodeResult, ChartView)
        case failed(String)
    }

    let parent: ExplodeResult
    let scenario: ExplodeScenario
    let levels: ExplodeLevels
    let theme: ChartTheme
    let logScale: Bool
    let client: APIClient

    @State private var ownView: ChartView
    @State private var deeper: Deeper = .loading

    init(parent: ExplodeResult, scenario: ExplodeScenario, levels: ExplodeLevels, theme: ChartTheme, logScale: Bool,
         client: APIClient) {
        self.parent = parent
        self.scenario = scenario
        self.levels = levels
        self.theme = theme
        self.logScale = logScale
        self.client = client
        let end = scenario.candles.last?.time ?? parent.toTime
        _ownView = State(initialValue: ChartView(
            chart: ChartRef(ticker: parent.ticker, interval: parent.subInterval),
            range: TimeRange(from: parent.fromTime, to: end)))
    }

    var body: some View {
        switch (levels, deeper) {
        case (.two, .loading):
            VStack { Spacer(); ProgressView("Exploding the second level…"); Spacer() }
                .frame(maxWidth: .infinity)
                .task { await loadDeeper() }
        case (.two, .failed(let message)):
            Text(message).foregroundStyle(ChartTheme.down).font(.system(size: 13)).padding(12)
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        case (.two, .done(let result, let view)):
            card(result.scenarios[0], interval: result.subInterval, matches: result.interval, view: view)
        case (.one, _):
            card(scenario, interval: parent.subInterval, matches: parent.interval, view: ownView)
        }
    }

    private func card(_ shown: ExplodeScenario, interval: Timeframe, matches: Timeframe, view: ChartView) -> some View {
        let exact = shown.maxOhlcError <= 1e-9
        return VStack(alignment: .leading, spacing: 0) {
            VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: 8) {
                    Text(scenario.name).fontWeight(.semibold)
                    Text(interval.label).font(.system(size: 11)).padding(.horizontal, 6)
                        .background(Color(hex: 0x7E57C2), in: RoundedRectangle(cornerRadius: 3)).foregroundStyle(.white)
                    Text(exact ? "✓ matches \(matches.label)"
                         : "≈ \(matches.label) (max diff \(String(format: "%.2g", shown.maxOhlcError)))")
                        .font(.system(size: 12)).foregroundStyle(exact ? ChartTheme.up : Color(hex: 0xFF9800))
                }
                Text(scenario.description).font(.system(size: 12)).opacity(0.7)
            }
            .padding(.horizontal, 10).padding(.vertical, 6)
            PriceChartView(
                candles: shown.candles, indicators: shown.indicators, view: view, theme: theme, logScale: logScale,
                resetToken: 0, intraday: interval.isIntraday)
        }
    }

    private func loadDeeper() async {
        guard let range = ownView.range else { return }
        do {
            let result = try await client.explodeCandles(ExplodeCandlesRequest(
                symbol: parent.ticker, interval: parent.subInterval, candles: scenario.candles,
                fromTime: range.from, toTime: range.to, scenarios: [scenario.id], variation: parent.variation))
            let child = result.scenarios[0]
            let view = ChartView(
                chart: ChartRef(ticker: result.ticker, interval: result.subInterval),
                range: TimeRange(from: result.fromTime, to: child.candles.last?.time ?? result.toTime))
            deeper = .done(result, view)
        } catch is CancellationError {
            return
        } catch {
            deeper = .failed(error.localizedDescription)
        }
    }
}
