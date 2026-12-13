// swift-tools-version:5.10
import PackageDescription

var targets: [Target] = []
var coreDependencies: [Target.Dependency] = []

// Apple platforms ship an SQLite3 module; Linux (used to run the tests) needs this shim.
#if os(Linux)
targets.append(.systemLibrary(name: "CSQLite"))
coreDependencies.append("CSQLite")
#endif

targets += [
    .target(name: "TV2Core", dependencies: coreDependencies),
    .testTarget(name: "TV2CoreTests", dependencies: ["TV2Core"], resources: [.copy("Fixtures")]),
]

let package = Package(
    name: "TV2Core",
    platforms: [.iOS(.v17), .macOS(.v14)],
    products: [.library(name: "TV2Core", targets: ["TV2Core"])],
    targets: targets
)
