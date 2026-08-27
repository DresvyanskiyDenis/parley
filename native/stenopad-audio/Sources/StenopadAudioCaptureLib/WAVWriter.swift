import Foundation

/// Writes stereo 16-bit PCM @ 16 kHz with channel 0 = mic, channel 1 = system.
///
/// Mic and system samples arrive on independent callbacks at independent rates.
/// To produce a coherent (not 2x-speed, not chaotically-interleaved) WAV we
/// buffer each stream and drain only matched pairs as stereo frames. If one
/// stream lags by more than `overflowSamples`, we flush the surplus paired
/// with silence so downstream playback / STT stays close to wall-clock time.
public class WAVWriter {
    private let url: URL
    private let channelCount: Int
    private let sampleRate: Int
    private let fileHandle: FileHandle
    private var frameCount: Int64 = 0

    private let lock = NSLock()
    private var micBuf: [Int16] = []
    private var sysBuf: [Int16] = []
    private var closed = false

    // ~0.5 s at 16 kHz. When one stream is silent (e.g. nothing is playing
    // back so the system tap produces no samples) we still need to flush the
    // other stream eventually so the recording stays in real time.
    private let overflowSamples = 8000

    public init(url: URL, channelCount: Int = 2, sampleRate: Int = 16000) throws {
        self.url = url
        self.channelCount = channelCount
        self.sampleRate = sampleRate

        if !FileManager.default.fileExists(atPath: url.path) {
            FileManager.default.createFile(atPath: url.path, contents: nil)
        }

        self.fileHandle = try FileHandle(forWritingTo: url)
        try writePlaceholderHeader()
    }

    private func writePlaceholderHeader() throws {
        var header = Data(count: 44)
        header[0..<4] = "RIFF".data(using: .ascii)!
        header.writeUInt32LE(at: 4, value: 0)
        header[8..<12] = "WAVE".data(using: .ascii)!
        header[12..<16] = "fmt ".data(using: .ascii)!
        header.writeUInt32LE(at: 16, value: 16)
        header.writeUInt16LE(at: 20, value: 1)
        header.writeUInt16LE(at: 22, value: UInt16(channelCount))
        header.writeUInt32LE(at: 24, value: UInt32(sampleRate))
        let byteRate = sampleRate * channelCount * 2
        header.writeUInt32LE(at: 28, value: UInt32(byteRate))
        let blockAlign = channelCount * 2
        header.writeUInt16LE(at: 32, value: UInt16(blockAlign))
        header.writeUInt16LE(at: 34, value: 16)
        header[36..<40] = "data".data(using: .ascii)!
        header.writeUInt32LE(at: 40, value: 0)
        fileHandle.write(header)
    }

    /// Append mic samples (mono Int16 @ 16 kHz). Thread-safe.
    public func appendMic(_ samples: [Int16]) {
        lock.lock()
        if closed {
            lock.unlock()
            return
        }
        micBuf.append(contentsOf: samples)
        drainLocked()
        lock.unlock()
    }

    /// Append system samples (mono Int16 @ 16 kHz). Thread-safe.
    public func appendSystem(_ samples: [Int16]) {
        lock.lock()
        if closed {
            lock.unlock()
            return
        }
        sysBuf.append(contentsOf: samples)
        drainLocked()
        lock.unlock()
    }

    /// Drain whatever pairs are available, plus overflow on whichever stream
    /// is too far ahead of the other. Caller must hold `lock`.
    private func drainLocked() {
        let pairs = min(micBuf.count, sysBuf.count)
        if pairs > 0 {
            writeFramesLocked(mics: Array(micBuf.prefix(pairs)), syss: Array(sysBuf.prefix(pairs)))
            micBuf.removeFirst(pairs)
            sysBuf.removeFirst(pairs)
        }
        if micBuf.count > overflowSamples {
            let mics = micBuf
            let syss = [Int16](repeating: 0, count: mics.count)
            writeFramesLocked(mics: mics, syss: syss)
            micBuf.removeAll(keepingCapacity: true)
        } else if sysBuf.count > overflowSamples {
            let syss = sysBuf
            let mics = [Int16](repeating: 0, count: syss.count)
            writeFramesLocked(mics: mics, syss: syss)
            sysBuf.removeAll(keepingCapacity: true)
        }
    }

    private func writeFramesLocked(mics: [Int16], syss: [Int16]) {
        precondition(mics.count == syss.count)
        if mics.isEmpty { return }
        var data = Data(capacity: mics.count * 4)
        for i in 0..<mics.count {
            let m = UInt16(bitPattern: mics[i])
            let s = UInt16(bitPattern: syss[i])
            data.append(UInt8(m & 0xFF))
            data.append(UInt8((m >> 8) & 0xFF))
            data.append(UInt8(s & 0xFF))
            data.append(UInt8((s >> 8) & 0xFF))
        }
        fileHandle.write(data)
        frameCount += Int64(mics.count)
    }

    public func close() throws {
        lock.lock()
        defer { lock.unlock() }

        // Already closed; no-op to make close() idempotent.
        if closed {
            return
        }
        closed = true

        // Drain any remainder. If one buffer never received samples, the
        // other ends paired with silence so duration stays accurate.
        if !micBuf.isEmpty {
            let zeros = [Int16](repeating: 0, count: micBuf.count)
            writeFramesLocked(mics: micBuf, syss: zeros)
            micBuf.removeAll()
        }
        if !sysBuf.isEmpty {
            let zeros = [Int16](repeating: 0, count: sysBuf.count)
            writeFramesLocked(mics: zeros, syss: sysBuf)
            sysBuf.removeAll()
        }

        try fileHandle.seek(toOffset: 0)

        let dataSize = UInt32(frameCount * Int64(channelCount * 2))
        let chunkSize = dataSize + 36

        var header = Data(count: 44)
        header[0..<4] = "RIFF".data(using: .ascii)!
        header.writeUInt32LE(at: 4, value: chunkSize)
        header[8..<12] = "WAVE".data(using: .ascii)!
        header[12..<16] = "fmt ".data(using: .ascii)!
        header.writeUInt32LE(at: 16, value: 16)
        header.writeUInt16LE(at: 20, value: 1)
        header.writeUInt16LE(at: 22, value: UInt16(channelCount))
        header.writeUInt32LE(at: 24, value: UInt32(sampleRate))
        let byteRate = sampleRate * channelCount * 2
        header.writeUInt32LE(at: 28, value: UInt32(byteRate))
        let blockAlign = channelCount * 2
        header.writeUInt16LE(at: 32, value: UInt16(blockAlign))
        header.writeUInt16LE(at: 34, value: 16)
        header[36..<40] = "data".data(using: .ascii)!
        header.writeUInt32LE(at: 40, value: dataSize)

        fileHandle.write(header)
        try fileHandle.close()

        Log.info("WAV file closed: \(frameCount) frames written")
    }

    public func getDurationSeconds() -> Double {
        return Double(frameCount) / Double(sampleRate)
    }
}

// Data extension helpers for WAV writing
extension Data {
    mutating func writeUInt16LE(at offset: Int, value: UInt16) {
        self[offset] = UInt8(value & 0xFF)
        self[offset + 1] = UInt8((value >> 8) & 0xFF)
    }

    mutating func writeUInt32LE(at offset: Int, value: UInt32) {
        self[offset] = UInt8(value & 0xFF)
        self[offset + 1] = UInt8((value >> 8) & 0xFF)
        self[offset + 2] = UInt8((value >> 16) & 0xFF)
        self[offset + 3] = UInt8((value >> 24) & 0xFF)
    }

    mutating func writeInt16LE(at offset: Int, value: Int16) {
        let uval = UInt16(bitPattern: value)
        writeUInt16LE(at: offset, value: uval)
    }
}
