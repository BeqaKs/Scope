// swift-tools-version: 5.9
import PackageDescription

let package = Package(
    name: "ScopeBar",
    platforms: [
        .macOS(.v13),
    ],
    products: [
        .library(name: "ScopeBarCore", targets: ["ScopeBarCore"]),
        .executable(name: "ScopeBar", targets: ["ScopeBar"]),
    ],
    targets: [
        .target(
            name: "ScopeBarCore",
            path: "Sources/ScopeBarCore"
        ),
        .executableTarget(
            name: "ScopeBar",
            dependencies: ["ScopeBarCore"],
            path: "Sources/ScopeBar",
            resources: [.copy("Resources/Fonts")]
        ),
        .testTarget(
            name: "ScopeBarTests",
            dependencies: ["ScopeBarCore"],
            path: "Tests/ScopeBarTests"
        ),
    ]
)
