// swift-tools-version:5.10
import PackageDescription

let package = Package(
    name: "StenopadAudioCapture",
    platforms: [.macOS("14.4")],
    products: [
        .executable(name: "StenopadAudioCapture", targets: ["StenopadAudioCapture"])
    ],
    targets: [
        .target(
            name: "StenopadAudioCaptureLib",
            path: "Sources/StenopadAudioCaptureLib"
        ),
        .executableTarget(
            name: "StenopadAudioCapture",
            dependencies: ["StenopadAudioCaptureLib"],
            path: "Sources/StenopadAudioCapture"
        ),
        .testTarget(
            name: "StenopadAudioCaptureTests",
            dependencies: ["StenopadAudioCaptureLib"],
            path: "Tests/StenopadAudioCaptureTests"
        ),
    ]
)
