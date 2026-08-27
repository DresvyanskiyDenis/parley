import Foundation

class AudioRing {
    private let lock = NSLock()
    private var buffer: [Int16]
    private let maxSamples: Int
    private var writePos = 0

    init(maxSamples: Int = 1024) {
        self.maxSamples = maxSamples
        self.buffer = [Int16](repeating: 0, count: maxSamples)
    }

    func append(_ samples: [Int16]) {
        lock.lock()
        defer { lock.unlock() }

        for sample in samples {
            buffer[writePos] = sample
            writePos = (writePos + 1) % maxSamples
        }
    }

    func computeLevel() -> Double {
        lock.lock()
        defer { lock.unlock() }

        let samples = buffer
        guard !samples.isEmpty else { return 0.0 }

        let sumSquares = samples.reduce(0.0) { acc, sample in
            let val = Double(sample)
            return acc + (val * val)
        }

        let rms = sqrt(sumSquares / Double(samples.count))
        let dBFS = 20.0 * log10(max(rms, 1.0) / 32768.0)

        // Map -60 dBFS to 0, 0 dBFS to 1
        return max(0.0, min(1.0, (dBFS + 60.0) / 60.0))
    }
}
