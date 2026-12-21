// swift-tools-version: 5.9
import PackageDescription

// TV2Core: models, API client and the client-side maths (ported from ui/src and the API's schemas).
// TV2App:  the SwiftUI screens and chart. The Xcode app target in project.yml only adds `@main` on top of it.
let package = Package(
    name: "TV2",
    platforms: [.iOS(.v17), .macOS(.v14)],
    products: [
        .library(name: "TV2Core", targets: ["TV2Core"]),
        .library(name: "TV2App", targets: ["TV2App"]),
    ],
    targets: [
        .target(name: "TV2Core"),
        .target(name: "TV2App", dependencies: ["TV2Core"]),
        .testTarget(name: "TV2CoreTests", dependencies: ["TV2Core"]),
    ]
)
