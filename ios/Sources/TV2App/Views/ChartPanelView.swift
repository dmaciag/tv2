import SwiftUI
import TV2Core

/// One chart with its toolbar (ui/src/components/ChartPanel.tsx).
struct ChartPanelView: View {
    @ObservedObject var model: ChartPanelModel

    var body: some View {
        let theme = model.theme
        VStack(spacing: 0) {
            toolbar(theme)
            legend(theme)
            if let error = model.errorMessage {
                Text(error)
                    .font(.system(size: 13))
                    .foregroundStyle(ChartTheme.down)
                    .padding(.horizontal, 12).padding(.top, 8)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            ZStack {
                PriceChartView(
                    candles: model.shownCandles,
                    indicators: model.shownIndicators,
                    view: model.loaded?.view,
                    theme: theme,
                    logScale: model.logScale,
                    resetToken: model.resetToken,
                    intraday: model.loaded?.view.chart.interval.isIntraday ?? false,
                    changeBand: model.changeBand,
                    boxes: model.fractalBoxes,
                    indicatorStretch: 2,
                    syncId: model.panelId,
                    onVisibleRangeChange: { model.visibleRangeChanged($0, $1) },
                    onPickTime: model.isPickingChangeEdge ? { model.pickChangeEdge($0) } : nil,
                    onDragPrice: model.isDraggingChange ? { model.dragChange(ratio: $0, done: $1) } : nil)
                if model.isLoading {
                    ProgressView().controlSize(.large).tint(theme.text)
                }
                if let explode = model.explode {
                    ExplodeView(model: model, state: explode)
                        .transition(.opacity)
                }
            }
        }
        .background(theme.background)
        .foregroundStyle(theme.text)
        .clipShape(RoundedRectangle(cornerRadius: 8))
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(theme.grid))
        .task { await model.start() }
    }

    // MARK: Toolbar

    private func toolbar(_ theme: ChartTheme) -> some View {
        VStack(spacing: 6) {
            HStack(spacing: 6) {
                TextField("Ticker or formula, e.g. AAPL or TTD/(AAPL^0.5*MSFT^0.5)", text: $model.tickerInput)
                    .textFieldStyle(.plain)
                    .font(.system(size: 14))
                    .autocorrectionDisabled()
                    #if os(iOS)
                    .textInputAutocapitalization(.characters)
                    .keyboardType(.asciiCapable)
                    #endif
                    .padding(.horizontal, 10)
                    .frame(height: 32)
                    .overlay(RoundedRectangle(cornerRadius: 4).stroke(theme.border))
                    .onSubmit { model.submit() }
                Button(model.isLoading ? "Loading…" : "Load") { model.submit() }
                    .buttonStyle(ToolButtonStyle(theme: theme))
                    .disabled(model.isLoading)
                Toggle("Force", isOn: $model.force)
                    .toggleStyle(.switch)
                    .controlSize(.mini)
                    .fixedSize()
                    .font(.system(size: 12))
                    .help("Re-download from yfinance instead of using the JSON cache")
            }
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 6) {
                    timeframeMenu(theme)
                    Button(saveTitle) { model.saveView() }
                        .buttonStyle(ToolButtonStyle(theme: theme))
                        .disabled(model.shownCandles.isEmpty || model.saveStatus == .saving)
                    changeButtons(theme)
                    Button("Fractal") { model.toggleFractal() }
                        .buttonStyle(ToolButtonStyle(theme: theme, active: model.isFractalOn))
                        .disabled(model.shownCandles.isEmpty)
                    explodeMenu(theme)
                    Button("Zero base") { model.toggleZeroBase() }
                        .buttonStyle(ToolButtonStyle(theme: theme, active: model.zeroFactor != nil))
                        .disabled(model.shownCandles.isEmpty)
                    Button("Log") { model.logScale.toggle() }
                        .buttonStyle(ToolButtonStyle(theme: theme, active: model.logScale))
                    Button("Reset") { model.reset() }
                        .buttonStyle(ToolButtonStyle(theme: theme))
                    Button { model.theme = model.theme.toggled } label: {
                        Image(systemName: theme == .dark ? "sun.max" : "moon")
                    }
                    .buttonStyle(ToolButtonStyle(theme: theme))
                }
            }
        }
        .padding(8)
        .overlay(alignment: .bottom) { Rectangle().fill(theme.grid).frame(height: 1) }
    }

    private var saveTitle: String {
        switch model.saveStatus {
        case .saved: "Saved ✓"
        case .failed: "Save failed"
        default: "Add"
        }
    }

    private func timeframeMenu(_ theme: ChartTheme) -> some View {
        Menu {
            Section("Timeframe") {
                ForEach(Timeframe.allCases, id: \.self) { tf in
                    timeframeItem(.real(tf))
                }
            }
            Section("Calculated on the device") {
                ForEach(SyntheticTimeframe.all, id: \.self) { tf in
                    timeframeItem(.synthetic(tf))
                }
            }
        } label: {
            ToolMenuLabel(title: model.timeframe.label, theme: theme)
        }
        .disabled(model.query == nil)
    }

    private func timeframeItem(_ tf: ChartTimeframe) -> some View {
        Button {
            model.selectTimeframe(tf)
        } label: {
            if model.timeframe == tf { Label(tf.label, systemImage: "checkmark") } else { Text(tf.label) }
        }
    }

    @ViewBuilder
    private func changeButtons(_ theme: ChartTheme) -> some View {
        Button("Change") { model.startChange() }
            .buttonStyle(ToolButtonStyle(theme: theme, active: model.change != nil))
            .disabled(model.shownCandles.isEmpty)
        if model.change != nil {
            Button("Clear") { model.clearChange() }
                .buttonStyle(ToolButtonStyle(theme: theme))
        }
    }

    private func explodeMenu(_ theme: ChartTheme) -> some View {
        Menu {
            if let first = model.explodeTarget {
                Button("1 level down (\(first.label))") { model.startExplode(levels: .one) }
                if let second = first.explodeTarget {
                    Button("2 levels down (\(second.label))") { model.startExplode(levels: .two) }
                }
            }
        } label: {
            ToolMenuLabel(title: "Explode", theme: theme, active: model.explode != nil)
        }
        .disabled(model.explodeTarget == nil || model.shownCandles.isEmpty)
    }

    // MARK: Legend

    @ViewBuilder
    private func legend(_ theme: ChartTheme) -> some View {
        if let loaded = model.loaded, let last = model.shownCandles.last {
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 12) {
                    Text(loaded.data.ticker).fontWeight(.semibold)
                    Text(loaded.query.timeframe.synthetic.map { "\($0.label) (synthetic)" } ?? loaded.data.interval.label)
                    Text(String(format: "%.2f", last.close))
                    if let change = model.lastChangePercent {
                        Text("\(change >= 0 ? "+" : "")\(String(format: "%.2f", change))%")
                            .foregroundStyle(change >= 0 ? ChartTheme.up : ChartTheme.down)
                    }
                    if let hint = model.changeHint { Text(hint).foregroundStyle(theme.accent) }
                    if let factor = model.zeroFactor {
                        Text("Zero base: 1 = \(String(format: "%.6g", 1 / factor))").foregroundStyle(theme.accent)
                    }
                    if let hint = model.fractalHint { Text(hint).foregroundStyle(theme.fractal) }
                    Text("\(loaded.data.source.label) \(loaded.data.fetchedAt.prefix(10))").opacity(0.6)
                }
                .font(.system(size: 13).monospacedDigit())
                .lineLimit(1)
                .padding(.horizontal, 12).padding(.top, 8)
            }
        }
    }
}
