import Charts
import SwiftUI

/// One finger pans, two fingers zoom (right edge fixed), long-press shows the crosshair.
struct ChartGestures: ViewModifier {
    let model: ChartModel
    let pane: String
    let domain: ClosedRange<Double>
    let log: Bool

    private struct DragStart {
        let location: CGPoint
        let window: ChartWindow
        let domain: ClosedRange<Double>
    }

    @State private var dragStart: DragStart?
    @State private var pinchStart: ChartWindow?

    func body(content: Content) -> some View {
        content.chartOverlay { proxy in
            GeometryReader { geometry in
                if let anchor = proxy.plotFrame {
                    let plot = geometry[anchor]
                    Rectangle()
                        .fill(.clear)
                        .contentShape(Rectangle())
                        .gesture(crosshair(proxy, plot).exclusively(before: pan(plot)))
                        .simultaneousGesture(pinch)
                        .onTapGesture { location in
                            if let i = index(at: location, proxy, plot) { model.tap(index: i) }
                        }
                }
            }
        }
    }

    private func index(at location: CGPoint, _ proxy: ChartProxy, _ plot: CGRect) -> Int? {
        guard !model.candles.isEmpty,
              let x = proxy.value(atX: location.x - plot.minX, as: Double.self), x.isFinite
        else { return nil }
        return min(max(Int(x.rounded()), 0), model.candles.count - 1)
    }

    private func crosshair(_ proxy: ChartProxy, _ plot: CGRect) -> some Gesture {
        LongPressGesture(minimumDuration: 0.25)
            .sequenced(before: DragGesture(minimumDistance: 0))
            .onChanged { value in
                if case .second(true, let drag?) = value {
                    model.crosshair = index(at: drag.location, proxy, plot)
                }
            }
            .onEnded { _ in model.crosshair = nil }
    }

    private func pan(_ plot: CGRect) -> some Gesture {
        DragGesture(minimumDistance: 8)
            .onChanged { value in
                guard pinchStart == nil, plot.width > 0, plot.height > 0 else { return }
                // A drag that was cancelled never ended, so a new start point means a new drag.
                var start = dragStart
                if start?.location != value.startLocation {
                    start = DragStart(location: value.startLocation, window: model.window, domain: domain)
                    dragStart = start
                    if model.isChangeDragging && pane == ChartModel.pricePane {
                        model.setAuto(pane, false, current: domain)
                    }
                }
                guard let start else { return }
                if model.isChangeDragging && pane == ChartModel.pricePane {
                    model.dragChange(ratio: ratio(value, start, plot), done: false)
                    return
                }
                let bars = Double(value.translation.width / plot.width) * start.window.span
                model.window = model.clamped(ChartWindow(lo: start.window.lo - bars, hi: start.window.hi - bars))
                if model.manualPanes.contains(pane) {
                    model.domains[pane] = shifted(start.domain, by: Double(value.translation.height / plot.height))
                }
            }
            .onEnded { value in
                if let start = dragStart, model.isChangeDragging, pane == ChartModel.pricePane {
                    model.dragChange(ratio: ratio(value, start, plot), done: true)
                } else {
                    model.rememberWindow()
                }
                dragStart = nil
            }
    }

    private var pinch: some Gesture {
        MagnifyGesture()
            .onChanged { value in
                let start = pinchStart ?? model.window
                pinchStart = start
                let span = start.span / max(Double(value.magnification), 0.01)
                model.window = model.clamped(ChartWindow(lo: start.hi - span, hi: start.hi))
            }
            .onEnded { _ in
                pinchStart = nil
                dragStart = nil
                model.rememberWindow()
            }
    }

    private var usesLog: Bool { log && pane == ChartModel.pricePane }

    private func shifted(_ range: ClosedRange<Double>, by share: Double) -> ClosedRange<Double> {
        let lo = range.lowerBound, hi = range.upperBound
        if usesLog && lo > 0 {
            let factor = pow(hi / lo, share)
            return (lo * factor)...(hi * factor)
        }
        let shift = (hi - lo) * share
        return (lo + shift)...(hi + shift)
    }

    private func ratio(_ value: DragGesture.Value, _ start: DragStart, _ plot: CGRect) -> Double {
        let lo = start.domain.lowerBound, hi = start.domain.upperBound
        func price(_ y: CGFloat) -> Double {
            let share = Double((plot.maxY - y) / plot.height)
            return usesLog && lo > 0 ? lo * pow(hi / lo, share) : lo + (hi - lo) * share
        }
        let begin = price(value.startLocation.y), now = price(value.location.y)
        return begin > 0 && now > 0 ? now / begin : 1
    }
}
