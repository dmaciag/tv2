import Foundation
import SwiftUI
import TV2Core

/// The whole screen: the four chart panels, the layout and the saved views (ui/src/App.tsx).
@MainActor
public final class AppModel: ObservableObject {
    public static let defaultChartCount = 4

    public let backend = Backend()
    public let crosshair = CrosshairBus()

    @Published public private(set) var panels: [ChartPanelModel] = []
    @Published public var chartCount = AppModel.defaultChartCount
    @Published public private(set) var views: [SavedView] = []
    @Published public var showViews = false

    public init() {
        let defaults: [(String, String, ChartRef)] = [
            ("left", "Open 1", ChartRef(ticker: "MSFT", interval: .w1)),
            ("right", "Open 2", ChartRef(ticker: "AAPL", interval: .w1)),
            ("third", "Open 3", ChartRef(ticker: "NVDA", interval: .w1)),
            ("fourth", "Open 4", ChartRef(ticker: "GOOGL", interval: .w1)),
        ]
        panels = defaults.map { id, label, chart in
            ChartPanelModel(panelId: id, label: label, defaultChart: chart, backend: backend) { [weak self] view in
                try await self?.saveView(view)
            }
        }
    }

    public var shownPanels: [ChartPanelModel] { Array(panels.prefix(chartCount)) }

    public func refreshViews() async {
        if let list = try? await backend.client.savedViews() { views = list }
    }

    func saveView(_ view: SavedViewInput) async throws {
        _ = try await backend.client.save(view)
        await refreshViews()
    }

    public func open(_ view: SavedView, in panel: ChartPanelModel) {
        panel.open(view)
        showViews = false
    }

    public func delete(_ view: SavedView) {
        views.removeAll { $0.id == view.id }
        let client = backend.client
        Task {
            do { try await client.deleteSavedView(view.id) } catch { await refreshViews() }
        }
    }

    public func move(from source: IndexSet, to destination: Int) {
        views.move(fromOffsets: source, toOffset: destination)
        let ids = views.map(\.id)
        let client = backend.client
        Task {
            do { views = try await client.reorderSavedViews(ids) } catch { await refreshViews() }
        }
    }

    public func flushAll() { panels.forEach { $0.flushViewSave() } }
}
