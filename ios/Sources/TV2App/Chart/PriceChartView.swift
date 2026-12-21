import SwiftUI
import TV2Core

/// Candles, volume and indicator panes, drawn with Canvas (the port of ui/src/components/PriceChart.tsx, which wraps
/// TradingView's lightweight-charts). Drag to scroll, pinch to zoom, press and hold for the crosshair.
struct PriceChartView: View {
    let candles: [Candle]
    let indicators: [IndicatorResult]
    let view: ChartView?
    let theme: ChartTheme
    let logScale: Bool
    let resetToken: Int
    var intraday = false
    var changeBand: (from: Int, to: Int?)? = nil
    var boxes: [PriceBox] = []
    var indicatorStretch: Double = 2
    var syncId: String? = nil
    var onVisibleRangeChange: (ChartRef, TimeRange) -> Void = { _, _ in }
    /// Set while "Change" is waiting for the two edge bars: a tap picks one.
    var onPickTime: ((Int) -> Void)? = nil
    /// Set while "Change" is dragging the price: gets the price ratio, and whether the finger is up.
    var onDragPrice: ((Double, Bool) -> Void)? = nil

    @EnvironmentObject private var crosshair: CrosshairBus

    // The scrolled/zoomed window in bar indexes (bar i is centred on i). nil until moved: then it follows `view`.
    @State private var windowOverride: (lo: Double, hi: Double)?
    @State private var panBase: (lo: Double, hi: Double)?
    @State private var zoomBase: (lo: Double, hi: Double)?
    @State private var touch: CGPoint?
    @State private var frozenPrice: (low: Double, high: Double)?
    @State private var priceDragStart: Double?
    @State private var viewSize: CGSize = .zero

    private static let axisWidth: CGFloat = 58
    private static let timeAxisHeight: CGFloat = 20
    private static let rightOffsetBars = 5.0
    private static let pricePaneWeight = 3.0

    private var panes: [IndicatorResult] {
        let order = ["macd", "adx"]
        func rank(_ id: String) -> Int { (order.firstIndex(of: id) ?? order.count - 1) + 1 }
        return indicators.sorted { rank($0.id) < rank($1.id) }
    }

    // MARK: Geometry

    private struct Layout {
        var plotWidth: CGFloat
        var rects: [CGRect] // price pane first, then one per indicator
        var timeAxisTop: CGFloat
    }

    private func layout(for size: CGSize) -> Layout {
        let plotWidth = max(size.width - Self.axisWidth, 1)
        let usable = max(size.height - Self.timeAxisHeight, 1)
        let weights = [Self.pricePaneWeight] + panes.map { _ in indicatorStretch }
        let total = weights.reduce(0, +)
        var y: CGFloat = 0
        let rects = weights.map { w -> CGRect in
            let h = usable * CGFloat(w / total)
            defer { y += h }
            return CGRect(x: 0, y: y, width: plotWidth, height: h)
        }
        return Layout(plotWidth: plotWidth, rects: rects, timeAxisTop: usable)
    }

    private var lo: Double {
        get { (windowOverride ?? defaultWindow).lo }
        nonmutating set { windowOverride = (newValue, hi) }
    }

    private var hi: Double {
        get { (windowOverride ?? defaultWindow).hi }
        nonmutating set { windowOverride = (lo, newValue) }
    }

    private var span: Double { max(hi - lo, 0.001) }

    private func x(_ index: Double, _ layout: Layout) -> CGFloat { CGFloat((index - lo) / span) * layout.plotWidth }
    private func index(atX x: CGFloat, _ layout: Layout) -> Double { lo + Double(x / layout.plotWidth) * span }

    /// First and last bar index (inclusive) that touch the window.
    private var visibleIndexes: ClosedRange<Int>? {
        guard !candles.isEmpty else { return nil }
        let a = max(0, Int(floor(lo + 0.5)))
        let b = min(candles.count - 1, Int(ceil(hi - 0.5)))
        return a <= b ? a...b : nil
    }

    private func priceRange() -> (low: Double, high: Double)? {
        if let frozenPrice { return frozenPrice }
        guard let r = visibleIndexes else { return nil }
        var low = Double.infinity, high = -Double.infinity
        for i in r {
            low = min(low, candles[i].low)
            high = max(high, candles[i].high)
        }
        guard low.isFinite, high.isFinite else { return nil }
        if high == low { return (low * 0.99, high * 1.01 + 1e-9) }
        return (low, high)
    }

    private func priceScale(_ rect: CGRect) -> ChartMath.Scale? {
        guard let range = priceRange() else { return nil }
        return ChartMath.Scale(
            low: range.low, high: range.high, logarithmic: logScale && range.low > 0,
            top: rect.minY, height: rect.height, topMargin: 0.1, bottomMargin: 0.25)
    }

    /// Points of one line inside the visible time window.
    private func visiblePoints(_ line: IndicatorLine) -> ArraySlice<IndicatorPoint> {
        guard let r = visibleIndexes else { return [] }
        let from = candles[r.lowerBound].time, to = candles[r.upperBound].time
        var a = 0, b = line.values.count
        while a < b { let m = (a + b) / 2; if line.values[m].time < from { a = m + 1 } else { b = m } }
        let start = a
        b = line.values.count
        while a < b { let m = (a + b) / 2; if line.values[m].time <= to { a = m + 1 } else { b = m } }
        return line.values[start..<a]
    }

    private func indicatorScale(_ pane: IndicatorResult, _ rect: CGRect) -> ChartMath.Scale {
        var low = Double.infinity, high = -Double.infinity
        for line in pane.lines {
            for p in visiblePoints(line) {
                low = min(low, p.value)
                high = max(high, p.value)
            }
        }
        if !low.isFinite || !high.isFinite { low = -1; high = 1 }
        if high - low < 1e-12 { low -= 1; high += 1 }
        return ChartMath.Scale(low: low, high: high, logarithmic: false, top: rect.minY, height: rect.height,
                               topMargin: 0.08, bottomMargin: 0.08)
    }

    private func value(of line: IndicatorLine, at time: Int) -> Double? {
        var a = 0, b = line.values.count
        while a < b { let m = (a + b) / 2; if line.values[m].time < time { a = m + 1 } else { b = m } }
        return a < line.values.count && line.values[a].time == time ? line.values[a].value : nil
    }

    // MARK: Crosshair

    /// The bar whose crosshair to show: the one under a finger here, or the one another chart is pointing at.
    private func crosshairIndex(_ layout: Layout) -> Int? {
        if let touch {
            let i = Int(index(atX: touch.x, layout).rounded())
            return candles.isEmpty ? nil : i.clamped(to: 0...(candles.count - 1))
        }
        if let id = syncId, crosshair.sourceId != nil, crosshair.sourceId != id, let time = crosshair.time,
           let bar = candles.bar(at: time), let i = candles.firstIndex(atOrAfter: bar.time) as Int?,
           i < candles.count, Double(i) >= lo, Double(i) <= hi {
            return i
        }
        return nil
    }

    // MARK: Body

    var body: some View {
        GeometryReader { geo in
            let layout = layout(for: geo.size)
            ZStack(alignment: .topLeading) {
                Canvas { context, size in
                    draw(&context, size, layout)
                }
                tooltip(layout)
            }
            .contentShape(Rectangle())
            .gesture(crosshairGesture(layout))
            .simultaneousGesture(panGesture(layout), including: onDragPrice == nil ? .all : .none)
            .simultaneousGesture(zoomGesture(layout))
            .simultaneousGesture(tapGesture(layout), including: onPickTime == nil ? .none : .all)
            .simultaneousGesture(priceDragGesture(layout), including: onDragPrice == nil ? .none : .all)
            .onContinuousHover { phase in
                switch phase {
                case .active(let p): touch = p; publishCrosshair(layout)
                case .ended: touch = nil; publishCrosshair(layout)
                }
            }
            .onChange(of: geo.size, initial: true) { _, size in
                let first = viewSize == .zero
                viewSize = size
                if first { report() }
            }
        }
        .background(theme.background)
        .onChange(of: view?.token) { applyView() }
        .onChange(of: candles.count) { if view == nil, windowOverride == nil { fit() } }
        .onChange(of: resetToken) { fit(); report() }
    }

    // MARK: Showing a window

    private var fitWindow: (lo: Double, hi: Double) {
        (-0.5, Double(max(candles.count, 1)) - 0.5 + Self.rightOffsetBars)
    }

    /// The window the view asks for (its saved range), or everything.
    private var defaultWindow: (lo: Double, hi: Double) {
        if let range = view?.range, !candles.isEmpty {
            let first = candles.firstIndex(atOrAfter: range.from)
            let last = candles.firstIndex(atOrAfter: range.to + 1) - 1
            if first <= last, first < candles.count {
                return (Double(first) - 0.5, Double(last) + 0.5 + (last == candles.count - 1 ? Self.rightOffsetBars : 0))
            }
        }
        return fitWindow
    }

    private func fit() { windowOverride = fitWindow }

    private func applyView() {
        guard !candles.isEmpty else { return }
        windowOverride = nil
        report()
    }

    private func report() {
        guard let chart = view?.chart, !candles.isEmpty else { return }
        let a = Int(ceil(lo)).clamped(to: 0...(candles.count - 1))
        let b = Int(floor(hi - 0.5)).clamped(to: 0...(candles.count - 1))
        onVisibleRangeChange(chart, TimeRange(from: candles[a].time, to: candles[max(a, b)].time))
    }

    private func clampWindow() {
        let n = Double(max(candles.count, 1))
        let width = (hi - lo).clamped(to: 5...(n + 40))
        let center = (lo + hi) / 2
        var (a, b) = (center - width / 2, center + width / 2)
        // keep some data in view
        if b < 2 { a += 2 - b; b = 2 }
        if a > n - 2 { b -= a - (n - 2); a = n - 2 }
        windowOverride = (a, b)
    }

    // MARK: Gestures

    private func panGesture(_ layout: Layout) -> some Gesture {
        DragGesture(minimumDistance: 6)
            .onChanged { g in
                guard touch == nil else { return }
                let base = panBase ?? (lo, hi)
                panBase = base
                let shift = -Double(g.translation.width / layout.plotWidth) * (base.hi - base.lo)
                windowOverride = (base.lo + shift, base.hi + shift)
                clampWindow()
            }
            .onEnded { _ in
                panBase = nil
                report()
            }
    }

    private func zoomGesture(_ layout: Layout) -> some Gesture {
        MagnifyGesture()
            .onChanged { m in
                let base = zoomBase ?? (lo, hi)
                zoomBase = base
                let anchor = Double((m.startAnchor.x * viewSize.width) / layout.plotWidth).clamped(to: 0...1)
                let baseSpan = base.hi - base.lo
                let newSpan = baseSpan / max(m.magnification, 0.05)
                let pivot = base.lo + anchor * baseSpan
                windowOverride = (pivot - anchor * newSpan, pivot - anchor * newSpan + newSpan)
                clampWindow()
            }
            .onEnded { _ in
                zoomBase = nil
                report()
            }
    }

    private func crosshairGesture(_ layout: Layout) -> some Gesture {
        LongPressGesture(minimumDuration: 0.3, maximumDistance: 12)
            .sequenced(before: DragGesture(minimumDistance: 0))
            .onChanged { value in
                if case .second(true, let drag?) = value {
                    touch = drag.location
                    publishCrosshair(layout)
                }
            }
            .onEnded { _ in
                touch = nil
                publishCrosshair(layout)
            }
    }

    private func tapGesture(_ layout: Layout) -> some Gesture {
        SpatialTapGesture().onEnded { tap in
            guard let pick = onPickTime, !candles.isEmpty else { return }
            let i = Int(index(atX: tap.location.x, layout).rounded()).clamped(to: 0...(candles.count - 1))
            pick(candles[i].time)
        }
    }

    /// "Change": drag up or down on the price pane to scale the picked span; the axis holds still meanwhile.
    private func priceDragGesture(_ layout: Layout) -> some Gesture {
        DragGesture(minimumDistance: 0)
            .onChanged { g in
                guard let rect = layout.rects.first, let range = priceRange() else { return }
                if frozenPrice == nil { frozenPrice = range }
                guard let scale = priceScale(rect) else { return }
                if priceDragStart == nil {
                    let p = scale.value(atY: g.startLocation.y)
                    guard rect.contains(g.startLocation), p > 0 else { return }
                    priceDragStart = p
                }
                let price = scale.value(atY: g.location.y)
                if let start = priceDragStart, price > 0 { onDragPrice?(price / start, false) }
            }
            .onEnded { g in
                defer { frozenPrice = nil; priceDragStart = nil }
                guard let rect = layout.rects.first, let start = priceDragStart, let scale = priceScale(rect) else { return }
                let price = scale.value(atY: g.location.y)
                if price > 0 { onDragPrice?(price / start, true) }
            }
    }

    private func publishCrosshair(_ layout: Layout) {
        guard let id = syncId else { return }
        if touch != nil, let i = crosshairIndex(layout) {
            crosshair.publish(source: id, time: candles[i].time)
        } else {
            crosshair.publish(source: id, time: nil)
        }
    }

    // MARK: Tooltip

    @ViewBuilder
    private func tooltip(_ layout: Layout) -> some View {
        if let i = crosshairIndex(layout) {
            let c = candles[i]
            let up = c.close >= c.open
            let range = priceRange()
            let decimals = range.map { ChartMath.priceDecimals(low: $0.low, high: $0.high) } ?? 2
            VStack(alignment: .trailing, spacing: 1) {
                Text(ChartMath.barLabel(time: c.time, intraday: intraday)).opacity(0.7)
                row("O", c.open, decimals, up)
                row("H", c.high, decimals, up)
                row("L", c.low, decimals, up)
                row("C", c.close, decimals, up)
            }
            .font(.system(size: 11).monospacedDigit())
            .foregroundStyle(theme.text)
            .padding(.horizontal, 8).padding(.vertical, 5)
            .background(theme.background.opacity(0.85), in: RoundedRectangle(cornerRadius: 4))
            .overlay(RoundedRectangle(cornerRadius: 4).stroke(theme.border))
            .padding(6)
            .allowsHitTesting(false)
        }
    }

    private func row(_ label: String, _ value: Double, _ decimals: Int, _ up: Bool) -> some View {
        HStack(spacing: 8) {
            Text(label).opacity(0.6)
            Text(ChartMath.formatPrice(value, decimals: decimals)).foregroundStyle(up ? ChartTheme.up : ChartTheme.down)
        }
    }

    // MARK: Drawing

    private func text(_ ctx: inout GraphicsContext, _ s: String, at p: CGPoint, anchor: UnitPoint,
                      color: Color? = nil, size: CGFloat = 10, weight: Font.Weight = .regular) {
        ctx.draw(Text(s).font(.system(size: size, weight: weight).monospacedDigit()).foregroundStyle(color ?? theme.text),
                 at: p, anchor: anchor)
    }

    private func tag(_ ctx: inout GraphicsContext, _ s: String, y: CGFloat, fill: Color, textColor: Color = .white,
                     _ layout: Layout) {
        let rect = CGRect(x: layout.plotWidth, y: y - 8, width: Self.axisWidth, height: 16)
        ctx.fill(Path(rect), with: .color(fill))
        text(&ctx, s, at: CGPoint(x: rect.midX, y: rect.midY), anchor: .center, color: textColor, size: 10, weight: .medium)
    }

    private func draw(_ ctx: inout GraphicsContext, _ size: CGSize, _ layout: Layout) {
        ctx.fill(Path(CGRect(origin: .zero, size: size)), with: .color(theme.background))
        guard let visible = visibleIndexes, let priceRect = layout.rects.first else {
            text(&ctx, "No data", at: CGPoint(x: size.width / 2, y: size.height / 2), anchor: .center)
            return
        }
        let hoverIndex = crosshairIndex(layout)

        drawTimeAxis(&ctx, layout, visible)
        for (n, rect) in layout.rects.enumerated() where n > 0 {
            ctx.fill(Path(CGRect(x: 0, y: rect.minY, width: size.width, height: 1)), with: .color(theme.border))
        }

        if let scale = priceScale(priceRect) {
            drawPricePane(&ctx, layout, priceRect, scale, visible, hoverIndex)
        }
        for (n, pane) in panes.enumerated() {
            drawIndicatorPane(&ctx, layout, pane, layout.rects[n + 1], hoverIndex)
        }
        drawChangeBand(&ctx, layout)

        if let i = hoverIndex {
            let cx = x(Double(i), layout)
            var line = Path()
            line.move(to: CGPoint(x: cx, y: 0))
            line.addLine(to: CGPoint(x: cx, y: layout.timeAxisTop))
            ctx.stroke(line, with: .color(theme.text.opacity(0.5)), style: StrokeStyle(lineWidth: 1, dash: [2, 3]))
        }
        if let touch, touch.y < layout.timeAxisTop {
            var line = Path()
            line.move(to: CGPoint(x: 0, y: touch.y))
            line.addLine(to: CGPoint(x: layout.plotWidth, y: touch.y))
            ctx.stroke(line, with: .color(theme.text.opacity(0.5)), style: StrokeStyle(lineWidth: 1, dash: [2, 3]))
            if let pane = layout.rects.firstIndex(where: { $0.contains(CGPoint(x: 1, y: touch.y)) }) {
                if pane == 0, let scale = priceScale(priceRect), let range = priceRange() {
                    let d = ChartMath.priceDecimals(low: range.low, high: range.high)
                    tag(&ctx, ChartMath.formatPrice(scale.value(atY: touch.y), decimals: d), y: touch.y,
                        fill: theme.border, textColor: theme.text, layout)
                } else if pane > 0 {
                    let s = indicatorScale(panes[pane - 1], layout.rects[pane])
                    tag(&ctx, ChartMath.formatPrice(s.value(atY: touch.y), decimals: 2), y: touch.y,
                        fill: theme.border, textColor: theme.text, layout)
                }
            }
        }
    }

    private func drawTimeAxis(_ ctx: inout GraphicsContext, _ layout: Layout, _ visible: ClosedRange<Int>) {
        ctx.fill(Path(CGRect(x: 0, y: layout.timeAxisTop, width: layout.plotWidth + Self.axisWidth, height: 1)),
                 with: .color(theme.border))
        let count = visible.count
        let step = max(1, count / 4)
        let seconds = Double(candles[visible.upperBound].time - candles[visible.lowerBound].time)
        var i = visible.lowerBound + step / 2
        while i <= visible.upperBound {
            let px = x(Double(i), layout)
            if px > 20 && px < layout.plotWidth - 20 {
                var grid = Path()
                grid.move(to: CGPoint(x: px, y: 0))
                grid.addLine(to: CGPoint(x: px, y: layout.timeAxisTop))
                ctx.stroke(grid, with: .color(theme.grid), lineWidth: 1)
                text(&ctx, ChartMath.axisLabel(time: candles[i].time, visibleSeconds: seconds, intraday: intraday),
                     at: CGPoint(x: px, y: layout.timeAxisTop + Self.timeAxisHeight / 2), anchor: .center)
            }
            i += step
        }
    }

    private func drawAxisTicks(_ ctx: inout GraphicsContext, _ layout: Layout, _ rect: CGRect, _ scale: ChartMath.Scale) {
        let ticks = scale.logarithmic
            ? ChartMath.logTicks(low: scale.value(atY: rect.maxY - rect.height * scale.bottomMargin),
                                 high: scale.value(atY: rect.minY + rect.height * scale.topMargin), count: 5)
            : ChartMath.linearTicks(low: scale.value(atY: rect.maxY - rect.height * scale.bottomMargin),
                                    high: scale.value(atY: rect.minY + rect.height * scale.topMargin), count: 4)
        let step = ticks.count > 1 ? abs(ticks[1] - ticks[0]) : abs(scale.high - scale.low) / 4
        let decimals = scale.logarithmic ? ChartMath.priceDecimals(low: scale.low, high: scale.high) : ChartMath.decimals(for: step)
        for t in ticks {
            let y = scale.y(t)
            guard y > rect.minY + 6, y < rect.maxY - 6 else { continue }
            var grid = Path()
            grid.move(to: CGPoint(x: 0, y: y))
            grid.addLine(to: CGPoint(x: layout.plotWidth, y: y))
            ctx.stroke(grid, with: .color(theme.grid), lineWidth: 1)
            text(&ctx, ChartMath.formatPrice(t, decimals: decimals), at: CGPoint(x: layout.plotWidth + 6, y: y), anchor: .leading)
        }
    }

    private func drawPricePane(_ ctx: inout GraphicsContext, _ layout: Layout, _ rect: CGRect,
                               _ scale: ChartMath.Scale, _ visible: ClosedRange<Int>, _ hover: Int?) {
        drawAxisTicks(&ctx, layout, rect, scale)

        let barWidth = max(layout.plotWidth / CGFloat(span) * 0.7, 1)
        let maxVolume = Double(visible.map { candles[$0].volume }.max() ?? 0)
        var clipped = ctx
        clipped.clip(to: Path(CGRect(x: 0, y: rect.minY, width: layout.plotWidth, height: rect.height)))

        if maxVolume > 0 {
            for i in visible {
                let c = candles[i]
                let h = rect.height * 0.2 * CGFloat(Double(c.volume) / maxVolume)
                let color = (c.close >= c.open ? ChartTheme.up : ChartTheme.down).opacity(0.4)
                clipped.fill(Path(CGRect(x: x(Double(i), layout) - barWidth / 2, y: rect.maxY - h, width: barWidth, height: h)),
                             with: .color(color))
            }
        }

        for box in boxes { drawBox(&clipped, layout, box, scale) }

        var up = Path(), down = Path(), upWick = Path(), downWick = Path()
        for i in visible {
            let c = candles[i]
            let cx = x(Double(i), layout)
            let top = scale.y(max(c.open, c.close)), bottom = scale.y(min(c.open, c.close))
            let body = CGRect(x: cx - barWidth / 2, y: top, width: barWidth, height: max(bottom - top, 1))
            var wick = Path()
            wick.move(to: CGPoint(x: cx, y: scale.y(c.high)))
            wick.addLine(to: CGPoint(x: cx, y: scale.y(c.low)))
            if c.close >= c.open { up.addRect(body); upWick.addPath(wick) } else { down.addRect(body); downWick.addPath(wick) }
        }
        clipped.stroke(upWick, with: .color(ChartTheme.up), lineWidth: 1)
        clipped.stroke(downWick, with: .color(ChartTheme.down), lineWidth: 1)
        clipped.fill(up, with: .color(ChartTheme.up))
        clipped.fill(down, with: .color(ChartTheme.down))

        if let last = candles.last, Double(candles.count - 1) <= hi {
            let y = scale.y(last.close)
            if y > rect.minY && y < rect.maxY {
                var line = Path()
                line.move(to: CGPoint(x: 0, y: y))
                line.addLine(to: CGPoint(x: layout.plotWidth, y: y))
                let color = last.close >= last.open ? ChartTheme.up : ChartTheme.down
                ctx.stroke(line, with: .color(color.opacity(0.7)), style: StrokeStyle(lineWidth: 1, dash: [1, 3]))
                tag(&ctx, ChartMath.formatPrice(last.close, decimals: ChartMath.priceDecimals(low: scale.low, high: scale.high)),
                    y: y, fill: color, layout)
            }
        }
    }

    private func drawBox(_ ctx: inout GraphicsContext, _ layout: Layout, _ box: PriceBox, _ scale: ChartMath.Scale) {
        guard let a = candles.firstIndex(where: { $0.time >= box.start }),
              let b = candles.lastIndex(where: { $0.time <= box.end }) else { return }
        let left = x(Double(a) - 0.5, layout), right = x(Double(b) + 0.5, layout)
        let top = scale.y(box.high), bottom = scale.y(box.low)
        let rect = CGRect(x: left, y: top, width: max(right - left, 2), height: max(bottom - top, 2))
        ctx.fill(Path(rect), with: .color(theme.fractal.opacity(0.08)))
        ctx.stroke(Path(rect), with: .color(theme.fractal), lineWidth: 1.5)
        text(&ctx, box.label, at: CGPoint(x: rect.minX + 4, y: rect.minY + 8), anchor: .leading, color: theme.fractal, size: 10, weight: .semibold)
    }

    private func drawIndicatorPane(_ ctx: inout GraphicsContext, _ layout: Layout, _ pane: IndicatorResult,
                                   _ rect: CGRect, _ hover: Int?) {
        let scale = indicatorScale(pane, rect)
        drawAxisTicks(&ctx, layout, rect, scale)
        var clipped = ctx
        clipped.clip(to: Path(CGRect(x: 0, y: rect.minY, width: layout.plotWidth, height: rect.height)))

        if pane.id == "macd", scale.low < 0, scale.high > 0 {
            var zero = Path()
            zero.move(to: CGPoint(x: 0, y: scale.y(0)))
            zero.addLine(to: CGPoint(x: layout.plotWidth, y: scale.y(0)))
            clipped.stroke(zero, with: .color(Color(hex: 0xB2B5BC)), style: StrokeStyle(lineWidth: 1, dash: [4, 3]))
        }

        var legendX: CGFloat = 6
        text(&ctx, pane.name, at: CGPoint(x: legendX, y: rect.minY + 8), anchor: .leading, size: 10, weight: .semibold)
        legendX += CGFloat(pane.name.count) * 6.5 + 10

        for line in pane.lines {
            let color = theme.lineColor("\(pane.id).\(line.key)")
            var path = Path()
            var started = false
            for p in visiblePoints(line) {
                guard let i = candles.firstIndex(atOrAfter: p.time) as Int?, i < candles.count, candles[i].time == p.time else { continue }
                let pt = CGPoint(x: x(Double(i), layout), y: scale.y(p.value))
                if started { path.addLine(to: pt) } else { path.move(to: pt); started = true }
            }
            clipped.stroke(path, with: .color(color), lineWidth: 1)

            let shown: Double? = hover.flatMap { value(of: line, at: candles[$0].time) } ?? visiblePoints(line).last?.value
            if let shown {
                text(&ctx, "\(line.label) \(ChartMath.formatPrice(shown))", at: CGPoint(x: legendX, y: rect.minY + 8),
                     anchor: .leading, color: color, size: 10)
                legendX += CGFloat(line.label.count + 8) * 6 + 6
                if hover == nil {
                    let y = scale.y(shown)
                    if y > rect.minY + 8, y < rect.maxY - 8 {
                        tag(&ctx, ChartMath.formatPrice(shown), y: y, fill: color,
                            textColor: color == .white ? .black : .white, layout)
                    }
                }
            }
        }
    }

    private func drawChangeBand(_ ctx: inout GraphicsContext, _ layout: Layout) {
        guard let band = changeBand,
              let a = candles.firstIndex(atOrAfter: band.from) as Int?, a < candles.count else { return }
        let b = band.to.map { candles.firstIndex(atOrAfter: $0 + 1) - 1 } ?? a
        let left = max(0, x(Double(a) - 0.5, layout)), right = min(layout.plotWidth, x(Double(b) + 0.5, layout))
        let rect = CGRect(x: left, y: 0, width: max(right - left, 2), height: layout.timeAxisTop)
        ctx.fill(Path(rect), with: .color(theme.accent.opacity(0.12)))
        var edges = Path()
        edges.move(to: CGPoint(x: rect.minX, y: 0)); edges.addLine(to: CGPoint(x: rect.minX, y: rect.maxY))
        edges.move(to: CGPoint(x: rect.maxX, y: 0)); edges.addLine(to: CGPoint(x: rect.maxX, y: rect.maxY))
        ctx.stroke(edges, with: .color(theme.accent.opacity(0.6)), lineWidth: 1)
    }
}
