import SwiftUI
import TV2Core

/// The saved views list (ui/src/components/SavedViewsGrid.tsx): open one into a chart, drag to reorder, swipe to delete.
struct SavedViewsView: View {
    @ObservedObject var app: AppModel
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            List {
                ForEach(app.views) { view in
                    VStack(alignment: .leading, spacing: 6) {
                        HStack {
                            Text(view.ticker).fontWeight(.semibold)
                            Text(timeframe(view)).foregroundStyle(.secondary)
                            Spacer()
                            Menu("Open") {
                                ForEach(app.shownPanels) { panel in
                                    Button(panel.label) { app.open(view, in: panel); dismiss() }
                                }
                            }
                        }
                        Text("\(format(view.from, clock: hasClock(view))) – \(format(view.to, clock: hasClock(view)))")
                            .font(.footnote).foregroundStyle(.secondary)
                        Text("Saved \(view.updatedAt.prefix(16).replacingOccurrences(of: "T", with: " "))")
                            .font(.caption2).foregroundStyle(.tertiary)
                    }
                    .swipeActions { Button("Delete", role: .destructive) { app.delete(view) } }
                }
                .onMove { app.move(from: $0, to: $1) }
            }
            .overlay {
                if app.views.isEmpty {
                    ContentUnavailableView("No saved views yet", systemImage: "bookmark",
                                           description: Text("Press Add on a chart to save its ticker, timeframe and window."))
                }
            }
            .navigationTitle("Saved views")
            .toolbar {
                ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } }
                #if os(iOS)
                ToolbarItem(placement: .topBarLeading) { EditButton() }
                #endif
            }
            .task { await app.refreshViews() }
        }
    }

    private func timeframe(_ view: SavedView) -> String {
        view.interval.synthetic.map { "\($0.label) (synthetic)" } ?? view.interval.label
    }

    private func hasClock(_ view: SavedView) -> Bool { view.interval.base.isIntraday }

    private func format(_ time: Int, clock: Bool) -> String { ChartMath.barLabel(time: time, intraday: clock) }
}
