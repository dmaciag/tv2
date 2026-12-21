import Foundation

/// A failed request. `message` is the API's `detail` when it sent one (ui/src/api/request.ts `HttpError`).
public struct HTTPError: Error, LocalizedError, Equatable {
    public let status: Int
    public let message: String

    public init(status: Int, message: String) {
        self.status = status
        self.message = message
    }

    public var errorDescription: String? { message }
}

/// Where requests go. `URLSession` is the real one; tests pass a stub.
public protocol HTTPTransport: Sendable {
    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse)
}

extension URLSession: HTTPTransport {
    public func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        let (data, response) = try await data(for: request)
        guard let http = response as? HTTPURLResponse else { throw URLError(.badServerResponse) }
        return (data, http)
    }
}

/// `encodeURIComponent`: what a path segment or query value may keep unescaped.
func encodeComponent(_ value: String) -> String {
    let allowed = CharacterSet(charactersIn: "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.!~*'()")
    return value.addingPercentEncoding(withAllowedCharacters: allowed) ?? value
}

func query(_ items: KeyValuePairs<String, String>) -> String {
    items.map { "\($0.key)=\(encodeComponent($0.value))" }.joined(separator: "&")
}
