import Foundation
import TV2Core

/// The API address, kept in UserDefaults so a phone can point at the Mac running `uvicorn` (Settings screen).
@MainActor
public final class Backend: ObservableObject {
    private static let key = "apiBaseURL"

    @Published public var baseURLString: String {
        didSet { UserDefaults.standard.set(baseURLString, forKey: Self.key) }
    }

    public init() {
        baseURLString = UserDefaults.standard.string(forKey: Self.key) ?? APIClient.defaultBaseURL.absoluteString
    }

    public var client: APIClient {
        APIClient(baseURL: URL(string: baseURLString.trimmingCharacters(in: .whitespaces)) ?? APIClient.defaultBaseURL)
    }
}
