import Foundation

/// Lets every chart show the same bar's crosshair while one is being touched (ui/src/components/crosshairSync.ts).
@MainActor
public final class CrosshairBus: ObservableObject {
    @Published public private(set) var sourceId: String?
    @Published public private(set) var time: Int?

    public init() {}

    public func publish(source: String, time: Int?) {
        if time == nil && sourceId != source { return } // only the chart that set it may clear it
        sourceId = time == nil ? nil : source
        self.time = time
    }
}
