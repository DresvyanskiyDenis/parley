import XCTest
import Foundation
@testable import StenopadAudioCaptureLib

final class WAVWriterTests: XCTestCase {
    func testWAVFileCreation() throws {
        let tempDir = FileManager.default.temporaryDirectory
        let testFile = tempDir.appendingPathComponent("test_\(UUID().uuidString).wav")

        defer {
            try? FileManager.default.removeItem(at: testFile)
        }

        // Create writer
        let writer = try WAVWriter(url: testFile, channelCount: 2, sampleRate: 16000)

        // Generate 1 second of audio: mic = 440 Hz sine wave, system = silence
        let sampleRate = 16000
        let duration = 1.0
        let frequency = 440.0
        let frameCount = Int(Double(sampleRate) * duration)

        var micSamples = [Int16]()
        micSamples.reserveCapacity(frameCount)
        for i in 0..<frameCount {
            let t = Double(i) / Double(sampleRate)
            let sine = sin(2.0 * Double.pi * frequency * t)
            let micSample = Int16(sine * 16000.0)
            micSamples.append(micSample)
        }

        // Append via the buffered API (exercises the real frame-pairing/drain path)
        writer.appendMic(micSamples)
        let systemSamples = [Int16](repeating: 0, count: frameCount)
        writer.appendSystem(systemSamples)

        // Close and verify
        try writer.close()

        XCTAssertTrue(FileManager.default.fileExists(atPath: testFile.path))

        // Read back and verify header
        let data = try Data(contentsOf: testFile)

        // Minimum WAV file size: 44 bytes header + data
        XCTAssertGreaterThanOrEqual(data.count, 44)

        // Verify RIFF header
        let riffID = String(data: data[0..<4], encoding: .ascii)
        XCTAssertEqual(riffID, "RIFF")

        // Verify WAVE
        let waveID = String(data: data[8..<12], encoding: .ascii)
        XCTAssertEqual(waveID, "WAVE")

        // Verify fmt chunk
        let fmtID = String(data: data[12..<16], encoding: .ascii)
        XCTAssertEqual(fmtID, "fmt ")

        // Verify PCM format (1)
        let audioFormat = data.readUInt16LE(at: 20)
        XCTAssertEqual(audioFormat, 1)

        // Verify channel count (2)
        let channels = data.readUInt16LE(at: 22)
        XCTAssertEqual(channels, 2)

        // Verify sample rate (16000)
        let sampleRateValue = data.readUInt32LE(at: 24)
        XCTAssertEqual(sampleRateValue, 16000)

        // Verify bits per sample (16)
        let bitsPerSample = data.readUInt16LE(at: 34)
        XCTAssertEqual(bitsPerSample, 16)

        // Verify data chunk
        let dataID = String(data: data[36..<40], encoding: .ascii)
        XCTAssertEqual(dataID, "data")

        // Verify data size matches expected frame count
        let dataSize = data.readUInt32LE(at: 40)
        let expectedDataSize = UInt32(frameCount * 2 * 2) // 2 channels, 2 bytes per sample
        XCTAssertEqual(dataSize, expectedDataSize)
    }

    func testEmptyWAVFile() throws {
        let tempDir = FileManager.default.temporaryDirectory
        let testFile = tempDir.appendingPathComponent("empty_\(UUID().uuidString).wav")

        defer {
            try? FileManager.default.removeItem(at: testFile)
        }

        let writer = try WAVWriter(url: testFile, channelCount: 2, sampleRate: 16000)
        try writer.close()

        let data = try Data(contentsOf: testFile)

        // Should still have valid header
        XCTAssertEqual(data.count, 44)

        let dataSize = data.readUInt32LE(at: 40)
        XCTAssertEqual(dataSize, 0)
    }
}

extension Data {
    func readUInt16LE(at offset: Int) -> UInt16 {
        let low = UInt16(self[offset])
        let high = UInt16(self[offset + 1])
        return low | (high << 8)
    }

    func readUInt32LE(at offset: Int) -> UInt32 {
        let b0 = UInt32(self[offset])
        let b1 = UInt32(self[offset + 1])
        let b2 = UInt32(self[offset + 2])
        let b3 = UInt32(self[offset + 3])
        return b0 | (b1 << 8) | (b2 << 16) | (b3 << 24)
    }
}
