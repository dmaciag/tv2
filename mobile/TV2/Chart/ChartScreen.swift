import SwiftUI
import TV2Core

struct ChartScreen: View {
    @Environment(AppModel.self) private var app

    var body: some View {
        let model = app.chart!
        VStack(spacing: 4) {
            ChartToolbar(model: model)
            Legend(model: model)
            if let error = model.error {
                Text(error).font(.caption).foregroundStyle(Style.down)
            }
            GeometryReader { geometry in
                // The price pane gets 3 parts, each indicator 2.
                let parts = 3 + 2 * CGFloat(model.indicators.count)
                let unit = geometry.size.height / max(parts, 1)
                VStack(spacing: 0) {
                    PricePane(model: model).frame(height: unit * 3)
                    ForEach(model.indicators, id: \.id) { indicator in
                        Divider()
                        IndicatorPane(
                            model: model, indicator: indicator,
                            showDates: indicator.id == model.indicators.last?.id)
                            .frame(height: unit * 2 - 1)
                    }
                }
            }
            .overlay {
                if model.loading || model.exploding { ProgressView().controlSize(.large) }
            }
        }
        .foregroundStyle(Style.text)
        .background(Style.background)
        .task { model.loadIfNeeded() }
    }
}

private struct Legend: View {
    let model: ChartModel

    var body: some View {
        if let data = model.data, let last = model.candles.last {
            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 8) {
                    Text(data.ticker).bold().lineLimit(1)
                    Text(timeframeLabel(data))
                    Text(Style.price(last.close))
                    if model.candles.count > 1 {
                        let previous = model.candles[model.candles.count - 2].close
                        let percent = (last.close - previous) / previous * 100
                        Text(String(format: "%+.2f%%", percent))
                            .foregroundStyle(percent >= 0 ? Style.up : Style.down)
                    }
                    Spacer(minLength: 0)
                    Text(data.source == .cache ? "cached" : data.source == .yahoo ? "downloaded" : "computed")
                        .opacity(0.6)
                }
                if let explosion = model.explosion {
                    HStack {
                        Text("Exploded · \(explosion.scenario.name) (made-up bars)")
                            .foregroundStyle(Style.fractal)
                        Button("Back to real bars") { model.backToRealBars() }
                    }
                }
                if let error = model.explodeError {
                    Text("Explode: \(error)").foregroundStyle(Style.down)
                }
                if let hint = model.changeHint {
                    HStack {
                        Text(hint).foregroundStyle(Style.accent)
                        Button("Clear") { model.clearChange() }
                    }
                }
                if let factor = model.zeroFactor {
                    Text("Zero base: 1 = \(Style.price(1 / factor))").foregroundStyle(Style.accent)
                }
                if let hint = model.fractalHint {
                    Text(hint).foregroundStyle(Style.fractal)
                }
            }
            .font(.caption.monospacedDigit())
            .padding(.horizontal, 8)
        }
    }

    private func timeframeLabel(_ data: ChartData) -> String {
        if let explosion = model.explosion { return explosion.into.label }
        return data.timeframe.isSynthetic ? "\(data.timeframe.label) (synthetic)" : data.timeframe.label
    }
}
