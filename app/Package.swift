// swift-tools-version:5.9
import PackageDescription

let package = Package(
    name: "Clickwheel",
    platforms: [.macOS(.v14)],
    dependencies: [
        // Updates: Sparkle (MIT), pinned; it checks every update's EdDSA signature (docs/RELEASING.md)
        .package(url: "https://github.com/sparkle-project/Sparkle", exact: "2.10.1"),
    ],
    targets: [
        .executableTarget(name: "Clickwheel",
                          dependencies: [.product(name: "Sparkle", package: "Sparkle")],
                          path: "Sources/Clickwheel")
    ]
)
