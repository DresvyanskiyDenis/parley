// swift-tools-version:5.10
import PackageDescription

let package = Package(
    name: "ParleyAudioCapture",
    platforms: [.macOS("14.4")],
    products: [
        .executable(name: "ParleyAudioCapture", targets: ["ParleyAudioCapture"])
    ],
    targets: [
        .target(
            name: "ParleyAudioCaptureLib",
            path: "Sources/ParleyAudioCaptureLib"
        ),
        .executableTarget(
            name: "ParleyAudioCapture",
            dependencies: ["ParleyAudioCaptureLib"],
            path: "Sources/ParleyAudioCapture"
        ),
        .testTarget(
            name: "ParleyAudioCaptureTests",
            dependencies: ["ParleyAudioCaptureLib"],
            path: "Tests/ParleyAudioCaptureTests"
        ),
    ]
)
