import AVFoundation
import Foundation

/// Test-only audio source that replays a WAV file into a `WAVWriter` as if it
/// were live CoreAudio mic + system input. Activated via the
/// `SCHWAETZLE_TEST_AUDIO_FIXTURE` env var so the same shipped binary supports
/// both real-mic and fixture-replay modes — no separate compile flag.
///
/// Behaviour:
/// - Reads the fixture WAV (any sample rate / channel count) and converts to
///   the recorder's canonical 16 kHz mono Int16. The same mono buffer is sent
///   to both `appendMic` and `appendSystem` so the resulting paired stereo WAV
///   matches what `WAVWriter` would write from a real recording where mic and
///   system audio carried identical content.
/// - Streams in 100 ms chunks (1600 samples @ 16 kHz) with real-time pacing
///   via `Task.sleep`, so a 7 s fixture takes ~7 s to play through. Tests can
///   therefore exercise the live-transcription path at realistic timing.
/// - Honours pause via a `stateProvider` closure that returns the recorder's
///   current state — paused frames are dropped (not buffered) so a long pause
///   doesn't blast a backlog when resumed. The fixture clock keeps advancing.
/// - Loops on EOF so a slow test doesn't hit unexpected silence. Logs a
///   warning the first time it loops.
/// - Emits `audio:level` events at ~30 Hz computed from the chunk being sent,
///   mirroring `Recorder.startLevelMonitoring()`'s cadence.
@available(macOS 13.0, *)
public class FixtureAudioSource {
    private let fixturePath: String
    private weak var wavWriter: WAVWriter?
    private let stateProvider: () -> RecorderState
    private var streamTask: Task<Void, Never>?
    private var loopWarned = false

    // 100 ms @ 16 kHz mono.
    private let chunkSamples = 1600
    private let targetSampleRate: Double = 16000

    public init(
        fixturePath: String,
        wavWriter: WAVWriter,
        stateProvider: @escaping () -> RecorderState
    ) {
        self.fixturePath = fixturePath
        self.wavWriter = wavWriter
        self.stateProvider = stateProvider
    }

    /// Decode the fixture into a single contiguous Int16 mono @ 16 kHz buffer.
    /// Doing this once up front avoids re-decoding on every loop iteration.
    private func loadFixtureSamples() throws -> [Int16] {
        let url = URL(fileURLWithPath: fixturePath)
        let file = try AVAudioFile(forReading: url)
        let srcFormat = file.processingFormat
        let frameCount = AVAudioFrameCount(file.length)

        guard let srcBuffer = AVAudioPCMBuffer(
            pcmFormat: srcFormat,
            frameCapacity: frameCount
        ) else {
            throw NSError(
                domain: "FixtureAudioSource", code: 1,
                userInfo: [NSLocalizedDescriptionKey: "Failed to allocate source PCM buffer"]
            )
        }
        try file.read(into: srcBuffer)

        guard let targetFormat = AVAudioFormat(
            commonFormat: .pcmFormatInt16,
            sampleRate: targetSampleRate,
            channels: 1,
            interleaved: true
        ) else {
            throw NSError(
                domain: "FixtureAudioSource", code: 2,
                userInfo: [NSLocalizedDescriptionKey: "Failed to construct target format"]
            )
        }

        guard let converter = AVAudioConverter(from: srcFormat, to: targetFormat) else {
            throw NSError(
                domain: "FixtureAudioSource", code: 3,
                userInfo: [NSLocalizedDescriptionKey: "Failed to create AVAudioConverter"]
            )
        }

        let outCapacity = AVAudioFrameCount(
            Double(srcBuffer.frameLength) * targetSampleRate / srcFormat.sampleRate
        ) + 1024
        guard let outBuffer = AVAudioPCMBuffer(pcmFormat: targetFormat, frameCapacity: outCapacity) else {
            throw NSError(
                domain: "FixtureAudioSource", code: 4,
                userInfo: [NSLocalizedDescriptionKey: "Failed to allocate target PCM buffer"]
            )
        }

        var consumed = false
        var error: NSError?
        let inputBlock: AVAudioConverterInputBlock = { _, outStatus in
            if consumed {
                outStatus.pointee = .endOfStream
                return nil
            }
            consumed = true
            outStatus.pointee = .haveData
            return srcBuffer
        }
        converter.convert(to: outBuffer, error: &error, withInputFrom: inputBlock)
        if let error = error {
            throw error
        }

        guard let channelData = outBuffer.int16ChannelData else {
            return []
        }
        let count = Int(outBuffer.frameLength)
        return Array(UnsafeBufferPointer(start: channelData[0], count: count))
    }

    public func start() throws {
        let samples = try loadFixtureSamples()
        guard !samples.isEmpty else {
            Log.error("Fixture WAV decoded to 0 samples: \(fixturePath)")
            return
        }
        Log.info("Fixture loaded: \(samples.count) samples @ 16 kHz mono (\(Double(samples.count) / targetSampleRate)s) from \(fixturePath)")

        let chunkSamples = self.chunkSamples
        let allSamples = samples

        streamTask = Task.detached(priority: .userInitiated) { [weak self] in
            var cursor = 0
            // Real-time pacing: schedule each chunk against a monotonic clock
            // rather than `sleep(chunkDuration)` so converter / IO jitter
            // doesn't accumulate.
            let chunkNanos: UInt64 = 100_000_000 // 100 ms
            var nextDeadline = DispatchTime.now().uptimeNanoseconds

            while !Task.isCancelled {
                guard let self = self else { return }
                let state = self.stateProvider()
                if state == .stopped {
                    return
                }

                // Advance the fixture clock even while paused so resume picks
                // up at the current wall-clock position, not where pause hit.
                let chunkEnd = min(cursor + chunkSamples, allSamples.count)
                let chunk = Array(allSamples[cursor..<chunkEnd])
                cursor = chunkEnd
                if cursor >= allSamples.count {
                    if !self.loopWarned {
                        Log.info("WARNING: fixture EOF reached, looping playback (\(self.fixturePath))")
                        self.loopWarned = true
                    }
                    cursor = 0
                }

                if state == .recording, let writer = self.wavWriter {
                    // Send the same mono buffer to both channels. WAVWriter
                    // pairs them frame-for-frame, producing identical stereo.
                    writer.appendMic(chunk)
                    writer.appendSystem(chunk)

                    let level = Self.computeLevel(chunk)
                    IPC.emitLevel(mic: level, system: level)
                }

                nextDeadline = nextDeadline &+ chunkNanos
                let now = DispatchTime.now().uptimeNanoseconds
                if nextDeadline > now {
                    let sleepNanos = nextDeadline - now
                    try? await Task.sleep(nanoseconds: sleepNanos)
                } else {
                    // Fell behind real-time; reset deadline to now so we don't
                    // burst-write to catch up.
                    nextDeadline = DispatchTime.now().uptimeNanoseconds
                }
            }
        }
    }

    public func stop() {
        streamTask?.cancel()
        streamTask = nil
    }

    private static func computeLevel(_ samples: [Int16]) -> Double {
        guard !samples.isEmpty else { return 0.0 }
        let sumSquares = samples.reduce(0.0) { acc, sample in
            let v = Double(sample)
            return acc + (v * v)
        }
        let rms = sqrt(sumSquares / Double(samples.count))
        let dBFS = 20.0 * log10(max(rms, 1.0) / 32768.0)
        return max(0.0, min(1.0, (dBFS + 60.0) / 60.0))
    }
}
