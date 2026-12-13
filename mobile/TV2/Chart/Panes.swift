import Charts
import SwiftUI
import TV2Core

private let axisWidth: CGFloat = 58

/// The axes every pane shares, so their plot areas line up.
private struct PaneAxes: ViewModifier {
    let model: ChartModel
    let showDates: Bool

    func body(content: Content) -> some View {
        content
            .chartXScale(domain: model.window.lo...model.window.hi)
            .chartXAxis {
                AxisMarks(values: PaneData.ticks(model)) { value in
                    AxisGridLine().foregroundStyle(Style.grid)
                    if showDates {
                        AxisValueLabel {
                            if let x = value.as(Double.self), model.candles.indices.contains(Int(x)) {
                                Text(Style.date(
                                    model.candles[Int(x)].time,
                                    intraday: model.data?.timeframe.base.isIntraday == true))
                            }
                        }
                    }
                }
            }
            .chartYAxis {
                AxisMarks(position: .trailing, values: .automatic(desiredCount: 5)) { value in
                    AxisGridLine().foregroundStyle(Style.grid)
                    AxisValueLabel {
                        if let y = value.as(Double.self) {
                            Text(Style.price(y))
                                .lineLimit(1)
                                .minimumScaleFactor(0.6)
                                .frame(width: axisWidth, alignment: .leading)
                        }
                    }
                }
            }
            .chartLegend(.hidden)
            .chartPlotStyle { $0.clipped() }
    }
}

private struct AutoButton: View {
    let model: ChartModel
    let pane: String
    let domain: ClosedRange<Double>

    var body: some View {
        let auto = !model.manualPanes.contains(pane)
        Button("Auto") { model.setAuto(pane, !auto, current: domain) }
            .font(.caption2)
            .foregroundStyle(auto ? Style.accent : Style.text)
            .buttonStyle(.bordered)
            .controlSize(.mini)
    }
}

private struct CrosshairLine: ChartContent {
    let index: Int?

    var body: some ChartContent {
        if let index {
            RuleMark(x: .value("Bar", Double(index)))
                .foregroundStyle(Style.text)
                .lineStyle(StrokeStyle(lineWidth: 1, dash: [2, 3]))
        }
    }
}

struct PricePane: View {
    let model: ChartModel

    private var shownIndex: Int? { model.crosshair ?? model.visibleIndices?.upperBound }

    var body: some View {
        let low = model.visibleIndices.map { model.candles[$0].map(\.low).min() ?? 0 } ?? 0
        let log = model.logScale && low > 0
        let domain = PaneData.priceDomain(model, log: log)
        VStack(spacing: 0) {
            HStack(spacing: 8) {
                if let i = shownIndex, model.candles.indices.contains(i) {
                    let bar = model.candles[i]
                    Text(Style.date(bar.time, intraday: model.data?.timeframe.base.isIntraday == true))
                        .opacity(0.7)
                    Text("O \(Style.price(bar.open))  H \(Style.price(bar.high))  L \(Style.price(bar.low))  C \(Style.price(bar.close))")
                        .foregroundStyle(bar.isUp ? Style.up : Style.down)
                }
                Spacer(minLength: 0)
                AutoButton(model: model, pane: ChartModel.pricePane, domain: domain)
            }
            .font(.caption2.monospacedDigit())
            .lineLimit(1)
            .minimumScaleFactor(0.7)
            .padding(.horizontal, 6)
            chart(domain: domain, log: log)
        }
    }

    private func chart(domain: ClosedRange<Double>, log: Bool) -> some View {
        Chart {
            if let band = model.changeBand,
               let from = model.candles.firstIndex(where: { $0.time >= band.from }),
               let to = model.candles.lastIndex(where: { $0.time <= band.to }) {
                RectangleMark(
                    xStart: .value("From", Double(from) - 0.5), xEnd: .value("To", Double(to) + 0.5),
                    yStart: .value("Low", domain.lowerBound), yEnd: .value("High", domain.upperBound))
                    .foregroundStyle(Style.accent.opacity(0.14))
            }

            candleMarks

            if let match = model.fractal {
                box(match.small, "Small")
                box(match.big, String(
                    format: "Big · %.1f× longer · %.1f× the move", match.timeScale, match.priceScale))
            }

            CrosshairLine(index: model.crosshair)
        }
        .chartYScale(domain: domain, type: log ? .log : .linear)
        .modifier(PaneAxes(model: model, showDates: false))
        .modifier(ChartGestures(model: model, pane: ChartModel.pricePane, domain: domain, log: log))
    }

    @ChartContentBuilder
    private var candleMarks: some ChartContent {
        ForEach(PaneData.bars(model)) { bar in
            candle(bar)
        }
    }

    @ChartContentBuilder
    private func candle(_ bar: DrawnBar) -> some ChartContent {
        let color: Color = bar.close >= bar.open ? Style.up : Style.down
        let left = bar.x - bar.halfWidth
        let right = bar.x + bar.halfWidth
        RuleMark(x: .value("Bar", bar.x), yStart: .value("Low", bar.low), yEnd: .value("High", bar.high))
            .foregroundStyle(color)
            .lineStyle(StrokeStyle(lineWidth: 1))
        if bar.open == bar.close {
            RuleMark(xStart: .value("Left", left), xEnd: .value("Right", right), y: .value("Price", bar.open))
                .foregroundStyle(color)
        } else {
            RectangleMark(
                xStart: .value("Left", left), xEnd: .value("Right", right),
                yStart: .value("Open", bar.open), yEnd: .value("Close", bar.close))
                .foregroundStyle(color)
        }
    }

    @ChartContentBuilder
    private func box(_ box: FractalBox, _ label: String) -> some ChartContent {
        if let first = model.candles.firstIndex(where: { $0.time >= box.start }),
           let last = model.candles.lastIndex(where: { $0.time <= box.end }) {
            let left = Double(first) - 0.5, right = Double(last) + 0.5
            RectangleMark(
                xStart: .value("Start", left), xEnd: .value("End", right),
                yStart: .value("Low", box.low), yEnd: .value("High", box.high))
                .foregroundStyle(Style.fractal.opacity(0.12))
            RuleMark(xStart: .value("Start", left), xEnd: .value("End", right), y: .value("High", box.high))
                .foregroundStyle(Style.fractal)
                .annotation(position: .top, alignment: .leading) {
                    Text(label).font(.caption2).foregroundStyle(Style.fractal)
                }
            RuleMark(xStart: .value("Start", left), xEnd: .value("End", right), y: .value("Low", box.low))
                .foregroundStyle(Style.fractal)
            RuleMark(x: .value("Start", left), yStart: .value("Low", box.low), yEnd: .value("High", box.high))
                .foregroundStyle(Style.fractal)
            RuleMark(x: .value("End", right), yStart: .value("Low", box.low), yEnd: .value("High", box.high))
                .foregroundStyle(Style.fractal)
        }
    }
}

struct IndicatorPane: View {
    let model: ChartModel
    let indicator: IndicatorResult
    let showDates: Bool

    var body: some View {
        let domain = PaneData.indicatorDomain(model, indicator)
        VStack(spacing: 0) {
            HStack(spacing: 8) {
                Text(indicator.name).opacity(0.7)
                ForEach(indicator.lines, id: \.key) { line in
                    if let text = value(line) {
                        Text("\(line.label) \(text)")
                            .foregroundStyle(Style.lines["\(indicator.id).\(line.key)"] ?? Style.fallback)
                    }
                }
                Spacer(minLength: 0)
                AutoButton(model: model, pane: indicator.id, domain: domain)
            }
            .font(.caption2.monospacedDigit())
            .lineLimit(1)
            .minimumScaleFactor(0.7)
            .padding(.horizontal, 6)

            Chart {
                if indicator.id == "macd" {
                    RuleMark(y: .value("Zero", 0))
                        .foregroundStyle(Style.fallback)
                        .lineStyle(StrokeStyle(lineWidth: 1, dash: [5, 4]))
                }
                ForEach(PaneData.points(model, indicator)) { point in
                    LineMark(
                        x: .value("Bar", point.x), y: .value("Value", point.value),
                        series: .value("Line", point.series))
                        .foregroundStyle(Style.lines[point.series] ?? Style.fallback)
                        .lineStyle(StrokeStyle(lineWidth: 1))
                }
                CrosshairLine(index: model.crosshair)
            }
            .chartYScale(domain: domain)
            .modifier(PaneAxes(model: model, showDates: showDates))
            .modifier(ChartGestures(model: model, pane: indicator.id, domain: domain, log: false))
        }
    }

    private func value(_ line: IndicatorLine) -> String? {
        guard let i = model.crosshair ?? model.visibleIndices?.upperBound,
              let values = model.lines["\(indicator.id).\(line.key)"], values.indices.contains(i), !values[i].isNaN
        else { return nil }
        return Style.price(values[i])
    }
}
