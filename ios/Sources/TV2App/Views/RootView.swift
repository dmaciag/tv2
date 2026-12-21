import SwiftUI
import TV2Core

/// The whole screen (ui/src/App.tsx): the layout bar and the charts. Wide screens put the charts side by side,
/// four across by default; a phone shows one at a time and you swipe between them.
public struct RootView: View {
    @StateObject private var app = AppModel()
    @Environment(\.horizontalSizeClass) private var sizeClass
    @Environment(\.scenePhase) private var scenePhase
    @State private var showSettings = false
    /// Position of the chart being shown on a phone, where one page is visible at a time.
    @State private var page = 0

    public init() {}

    public var body: some View {
        VStack(spacing: 0) {
            layoutBar
            charts
        }
        .background(Color(hex: 0x16171D).ignoresSafeArea())
        .environmentObject(app.crosshair)
        .preferredColorScheme(.dark)
        .sheet(isPresented: $app.showViews) { SavedViewsView(app: app) }
        .sheet(isPresented: $showSettings) { SettingsView(backend: app.backend) }
        .task { await app.refreshViews() }
        .onChange(of: scenePhase) { _, phase in if phase != .active { app.flushAll() } }
    }

    private var layoutBar: some View {
        HStack(spacing: 12) {
            if sizeClass != .regular {
                Text("Chart \(currentPage + 1)/\(app.shownPanels.count)")
                    .font(.system(size: 13, weight: .semibold).monospacedDigit())
            }
            Button { showSettings = true } label: { Image(systemName: "gearshape") }
            Spacer()
            Button(app.views.isEmpty ? "Saved views" : "Saved views (\(app.views.count))") { app.showViews = true }
                .font(.system(size: 12))
            Picker("Layout", selection: $app.chartCount) {
                ForEach(1...app.panels.count, id: \.self) { n in
                    Text("\(n) \(n == 1 ? "chart" : "charts")").tag(n)
                }
            }
            .pickerStyle(.menu)
            .fixedSize()
        }
        .font(.system(size: 13))
        .padding(.horizontal, 16).padding(.vertical, 4)
    }

    /// `page`, kept in range when the layout drops to fewer charts.
    private var currentPage: Int { min(page, app.shownPanels.count - 1) }

    @ViewBuilder
    private var charts: some View {
        if sizeClass == .regular {
            HStack(spacing: 12) {
                ForEach(app.shownPanels) { panel in ChartPanelView(model: panel) }
            }
            .padding(.horizontal, 12).padding(.bottom, 8)
        } else {
            TabView(selection: Binding(get: { currentPage }, set: { page = $0 })) {
                ForEach(Array(app.shownPanels.enumerated()), id: \.element.id) { index, panel in
                    ChartPanelView(model: panel)
                        .padding(.horizontal, 8).padding(.bottom, 24)
                        .tag(index)
                }
            }
            #if os(iOS)
            .tabViewStyle(.page(indexDisplayMode: app.chartCount > 1 ? .always : .never))
            #endif
        }
    }
}
