import AVFoundation
import Foundation

public enum RecorderState {
    case idle
    case recording
    case paused
    case stopped
}

@available(macOS 14.4, *)
public class Recorder {
    private var state: RecorderState = .idle
    private var micCapture: MicCapture?
    private var systemCapture: SystemCapture?
    private var fixtureSource: FixtureAudioSource?
    private var wavWriter: WAVWriter?
    private var outputPath: String?

    private let micRing = AudioRing(maxSamples: 1024)
    private let systemRing = AudioRing(maxSamples: 1024)

    private var levelTask: Task<Void, Never>?

    private let stateQueue = DispatchQueue(label: "recorder-state")

    private func checkState(_ allowed: [RecorderState]) -> Bool {
        return stateQueue.sync { allowed.contains(state) }
    }

    private func setState(_ newState: RecorderState) {
        stateQueue.sync { state = newState }
    }

    private func getState() -> RecorderState {
        return stateQueue.sync { state }
    }

    public init() {}

    public func start(outputPath: String, inputDeviceUID: String? = nil) async throws {
        guard checkState([.idle]) else {
            throw RecorderError.invalidState
        }

        // Test-only fixture-replay mode. When SCHWAETZLE_TEST_AUDIO_FIXTURE
        // is set, skip ALL CoreAudio init (no mic permission prompt, no
        // system tap, no permission-denied flows) and replay a WAV file
        // through the WAVWriter as if it were live capture. Used by Playwright
        // E2E to exercise the full STT/summary pipeline without a real mic.
        // Production behaviour with the env var unset is unchanged.
        let fixtureEnv = ProcessInfo.processInfo.environment["SCHWAETZLE_TEST_AUDIO_FIXTURE"]
        if let fixturePath = fixtureEnv, !fixturePath.isEmpty {
            try startFixtureMode(outputPath: outputPath, fixturePath: fixturePath)
            return
        }

        // Request microphone permission. The System Audio Recording Only
        // prompt is triggered later by SystemCapture's AudioDeviceStart call.
        let micGranted = await AVCaptureDevice.requestAccess(for: .audio)
        guard micGranted else {
            IPC.emitError(
                code: "PERMISSION_DENIED",
                message: "Microphone permission required",
                hint: "Open System Settings → Privacy & Security → Microphone"
            )
            throw CaptureError.permissionDenied
        }

        self.outputPath = outputPath

        // Initialize WAV writer
        let url = URL(fileURLWithPath: outputPath)
        let writer = try WAVWriter(url: url, channelCount: 2, sampleRate: 16000)
        self.wavWriter = writer

        // Initialize captures. inputDeviceUID is forwarded to MicCapture
        // so AirPods / external interfaces / specific built-in mics can be
        // selected via Settings instead of relying on macOS's "default input"
        // (which BT devices don't always honour). nil/"default"/"" means use
        // the current OS default input — backward-compatible.
        let micCapture = MicCapture(onSamples: { [weak self] samples in
            self?.handleMicSamples(samples)
        }, inputDeviceUID: inputDeviceUID)

        let systemCapture = SystemCapture { [weak self] samples in
            self?.handleSystemSamples(samples)
        }

        self.micCapture = micCapture
        self.systemCapture = systemCapture

        // Start both pipelines
        do {
            try micCapture.start()
        } catch {
            // Mic start failed; clean up the writer before rethrowing.
            try? self.wavWriter?.close()
            self.wavWriter = nil
            self.outputPath = nil
            throw error
        }

        do {
            try await systemCapture.start()
        } catch CaptureError.permissionDenied {
            micCapture.stop()
            self.micCapture = nil
            self.systemCapture = nil
            try? self.wavWriter?.close()
            self.wavWriter = nil
            self.outputPath = nil
            IPC.emitError(
                code: "PERMISSION_DENIED",
                message: "System Audio Recording permission required",
                hint: "Open System Settings → Privacy & Security → System Audio Recording Only and enable Schwätzle"
            )
            throw CaptureError.permissionDenied
        } catch {
            micCapture.stop()
            self.micCapture = nil
            self.systemCapture = nil
            try? self.wavWriter?.close()
            self.wavWriter = nil
            self.outputPath = nil
            throw error
        }

        setState(.recording)
        IPC.emitState("recording")

        // Start level monitoring
        startLevelMonitoring()
    }

    /// Test-only fixture-replay entry point. Skips all CoreAudio init and
    /// streams a pre-recorded WAV through the WAVWriter in real time.
    private func startFixtureMode(outputPath: String, fixturePath: String) throws {
        Log.info("Starting in FIXTURE mode: replaying \(fixturePath) -> \(outputPath)")

        self.outputPath = outputPath

        let url = URL(fileURLWithPath: outputPath)
        let writer = try WAVWriter(url: url, channelCount: 2, sampleRate: 16000)
        self.wavWriter = writer

        let source = FixtureAudioSource(
            fixturePath: fixturePath,
            wavWriter: writer,
            stateProvider: { [weak self] in self?.getState() ?? .stopped }
        )
        self.fixtureSource = source
        try source.start()

        setState(.recording)
        IPC.emitState("recording")
        // No separate level-monitoring task in fixture mode — the fixture
        // source emits `audio:level` events directly from its replay loop.
    }

    public func pause() {
        guard checkState([.recording]) else { return }
        setState(.paused)
        IPC.emitState("paused")
    }

    public func resume() {
        guard checkState([.paused]) else { return }
        setState(.recording)
        IPC.emitState("recording")
    }

    public func stop() async throws {
        guard checkState([.recording, .paused]) else { return }
        setState(.stopped)

        // Stop level monitoring
        levelTask?.cancel()
        levelTask = nil

        // Stop captures (real or fixture).
        micCapture?.stop()
        if let systemCapture = systemCapture {
            try await systemCapture.stop()
        }
        fixtureSource?.stop()
        fixtureSource = nil

        // Close WAV file
        if let writer = wavWriter {
            try writer.close()
            let duration = writer.getDurationSeconds()

            if let path = outputPath {
                IPC.emitComplete(path: path, durationSec: duration)
            }
        }

        IPC.emitState("stopped")
        setState(.idle)
    }

    private func handleMicSamples(_ samples: [Int16]) {
        micRing.append(samples)
        guard getState() == .recording else { return }
        wavWriter?.appendMic(samples)
    }

    private func handleSystemSamples(_ samples: [Int16]) {
        systemRing.append(samples)
        guard getState() == .recording else { return }
        wavWriter?.appendSystem(samples)
    }

    private func startLevelMonitoring() {
        levelTask = Task { [weak self] in
            while !Task.isCancelled {
                guard let self = self else { return }

                let currentState = self.getState()
                guard currentState == .recording || currentState == .paused else { return }

                let micLevel = self.micRing.computeLevel()
                let systemLevel = self.systemRing.computeLevel()

                IPC.emitLevel(mic: micLevel, system: systemLevel)

                try? await Task.sleep(nanoseconds: 33_333_333) // ~30 Hz
            }
        }
    }
}

public enum RecorderError: Error {
    case invalidState
}
