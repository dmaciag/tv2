import SwiftUI
import TV2Core

struct SavedViewsScreen: View {
    @Environment(AppModel.self) private var app

    var body: some View {
        NavigationStack {
            List {
                ForEach(app.state.savedViews) { view in
                    Button {
                        app.open(view)
                    } label: {
                        row(view)
                    }
                    .foregroundStyle(.primary)
                }
                .onDelete { offsets in
                    let ids = offsets.map { app.state.savedViews[$0].id }
                    app.update { state in ids.forEach { state.deleteView($0) } }
                }
                .onMove { source, destination in
                    var ids = app.state.savedViews.map(\.id)
                    ids.move(fromOffsets: source, toOffset: destination)
                    app.update { $0.reorderViews(ids) }
                }
            }
            .overlay {
                if app.state.savedViews.isEmpty {
                    ContentUnavailableView(
                        "No saved views", systemImage: "star",
                        description: Text("Choose Add to Saved views on a chart to keep its ticker, timeframe and window."))
                }
            }
            .navigationTitle("Saved views")
            .toolbar { EditButton() }
        }
    }

    private func row(_ view: SavedView) -> some View {
        let timeframe = ChartTimeframe.named(view.interval)
        let intraday = timeframe?.base.isIntraday == true
        let label = timeframe.map { $0.isSynthetic ? "\($0.label) (synthetic)" : $0.label } ?? view.interval
        return VStack(alignment: .leading, spacing: 4) {
            HStack {
                Text(view.ticker).bold().lineLimit(1)
                Spacer()
                Text(label).foregroundStyle(.secondary)
            }
            Text("\(Style.date(view.from, intraday: intraday)) to \(Style.date(view.to, intraday: intraday))")
                .font(.caption)
                .foregroundStyle(.secondary)
        }
    }
}
