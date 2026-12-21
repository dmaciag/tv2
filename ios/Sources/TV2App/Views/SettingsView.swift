import SwiftUI
import TV2Core

/// Where the API lives. The simulator can use localhost; a real phone needs the Mac's address on the same Wi-Fi.
struct SettingsView: View {
    @ObservedObject var backend: Backend
    @Environment(\.dismiss) private var dismiss
    @State private var status: String?

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    TextField("http://192.168.1.20:8174", text: $backend.baseURLString)
                        .autocorrectionDisabled()
                        #if os(iOS)
                        .textInputAutocapitalization(.never)
                        .keyboardType(.URL)
                        #endif
                } header: {
                    Text("API address")
                } footer: {
                    Text("Start the API with `uvicorn app.main:app --host 0.0.0.0 --port 8174`. In the simulator, http://localhost:8174 works; on a phone use your Mac's address.")
                }
                Section {
                    Button("Test connection") { Task { await test() } }
                    if let status { Text(status).font(.footnote) }
                    Button("Reset to default") { backend.baseURLString = APIClient.defaultBaseURL.absoluteString }
                }
            }
            .navigationTitle("Settings")
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } } }
        }
    }

    private func test() async {
        status = "Testing…"
        do {
            let views = try await backend.client.savedViews()
            status = "Connected ✓ (\(views.count) saved views)"
        } catch {
            status = "Failed: \(error.localizedDescription)"
        }
    }
}
