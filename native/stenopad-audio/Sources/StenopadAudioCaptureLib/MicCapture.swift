import AVFoundation
import CoreAudio
import Foundation

class MicCapture {
    private let engine = AVAudioEngine()
    private var converter: AVAudioConverter?
    private let onSamples: ([Int16]) -> Void
    private let inputDeviceUID: String?

    private let targetFormat = AVAudioFormat(
        commonFormat: .pcmFormatInt16,
        sampleRate: 16000,
        channels: 1,
        interleaved: true
    )!

    init(onSamples: @escaping ([Int16]) -> Void, inputDeviceUID: String? = nil) {
        self.onSamples = onSamples
        self.inputDeviceUID = inputDeviceUID
    }

    func start() throws {
        // On macOS the input node's "default" device is decided at engine init
        // time and doesn't follow live changes to System Settings → Sound →
        // Input. Explicitly bind either the user-chosen device (by UID) or
        // the current default input device every time we start so headphone
        // mics (Bluetooth/wired) and external interfaces actually get used.
        if let uid = inputDeviceUID, !uid.isEmpty, uid != "default" {
            Self.bindInputDevice(uid: uid, to: engine)
        } else {
            Self.bindCurrentDefaultInputDevice(to: engine)
        }

        let inputNode = engine.inputNode
        let inputFormat = inputNode.outputFormat(forBus: 0)

        guard let converter = AVAudioConverter(from: inputFormat, to: targetFormat) else {
            throw CaptureError.converterFailed
        }
        self.converter = converter

        Log.info("Mic input format: \(inputFormat.sampleRate) Hz, \(inputFormat.channelCount) ch")

        inputNode.installTap(onBus: 0, bufferSize: 4096, format: inputFormat) { [weak self] buffer, _ in
            self?.processMicBuffer(buffer)
        }

        try engine.start()
        Log.info("Mic capture started")
    }

    func stop() {
        engine.stop()
        engine.inputNode.removeTap(onBus: 0)
        Log.info("Mic capture stopped")
    }

    private func processMicBuffer(_ buffer: AVAudioPCMBuffer) {
        guard let converter = self.converter else { return }

        let frameCapacity = AVAudioFrameCount(Double(buffer.frameLength) * targetFormat.sampleRate / buffer.format.sampleRate) + 1

        guard let convertedBuffer = AVAudioPCMBuffer(pcmFormat: targetFormat, frameCapacity: frameCapacity) else {
            Log.error("Failed to create converted buffer")
            return
        }

        var error: NSError?
        let inputBlock: AVAudioConverterInputBlock = { _, outStatus in
            outStatus.pointee = .haveData
            return buffer
        }

        converter.convert(to: convertedBuffer, error: &error, withInputFrom: inputBlock)

        if let error = error {
            Log.error("Mic conversion error: \(error)")
            return
        }

        guard let channelData = convertedBuffer.int16ChannelData else { return }
        let frameCount = Int(convertedBuffer.frameLength)

        let samples = Array(UnsafeBufferPointer(start: channelData[0], count: frameCount))
        onSamples(samples)
    }
}

public enum CaptureError: Error {
    case converterFailed
    case permissionDenied
    case noDisplay
    case sckError(String)
}

extension MicCapture {
    /// Bind the current default input device (as set in System Settings →
    /// Sound → Input) to the AVAudioEngine's input node. Without this call,
    /// AVAudioEngine caches whichever device was default when the engine was
    /// instantiated, so switching to a headphone mic later doesn't take effect.
    fileprivate static func bindCurrentDefaultInputDevice(to engine: AVAudioEngine) {
        var defaultDeviceID: AudioDeviceID = kAudioObjectUnknown
        var size: UInt32 = UInt32(MemoryLayout<AudioDeviceID>.size)
        var address = AudioObjectPropertyAddress(
            mSelector: kAudioHardwarePropertyDefaultInputDevice,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        let status = AudioObjectGetPropertyData(
            AudioObjectID(kAudioObjectSystemObject),
            &address, 0, nil, &size, &defaultDeviceID
        )
        guard status == noErr, defaultDeviceID != kAudioObjectUnknown else {
            Log.error("Could not query default input device: OSStatus \(status)")
            return
        }

        var name = "(unknown)"
        var nameAddress = AudioObjectPropertyAddress(
            mSelector: kAudioObjectPropertyName,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        var nameSize: UInt32 = UInt32(MemoryLayout<CFString>.size)
        var nameCF: Unmanaged<CFString>?
        if AudioObjectGetPropertyData(defaultDeviceID, &nameAddress, 0, nil, &nameSize, &nameCF) == noErr,
           let cfStr = nameCF?.takeRetainedValue() as String? {
            name = cfStr
        }

        guard let audioUnit = engine.inputNode.audioUnit else {
            Log.error("inputNode.audioUnit is nil; cannot bind mic device")
            return
        }
        var did = defaultDeviceID
        let bindStatus = AudioUnitSetProperty(
            audioUnit,
            kAudioOutputUnitProperty_CurrentDevice,
            kAudioUnitScope_Global,
            0,
            &did,
            UInt32(MemoryLayout<AudioDeviceID>.size)
        )
        if bindStatus == noErr {
            Log.info("Mic bound to '\(name)' (deviceID=\(defaultDeviceID))")
        } else {
            Log.error("AudioUnitSetProperty(CurrentDevice) failed: OSStatus \(bindStatus); using engine default")
        }
    }

    /// Bind a specific input device (looked up by UID) to the engine's
    /// input node. If the UID can't be resolved (device unplugged), falls
    /// back to the system default.
    fileprivate static func bindInputDevice(uid: String, to engine: AVAudioEngine) {
        guard let deviceID = InputDevices.deviceID(forUID: uid) else {
            Log.error("Input device with UID '\(uid)' not found; falling back to system default")
            bindCurrentDefaultInputDevice(to: engine)
            return
        }
        guard let audioUnit = engine.inputNode.audioUnit else {
            Log.error("inputNode.audioUnit is nil; cannot bind mic device")
            return
        }
        var did = deviceID
        let bindStatus = AudioUnitSetProperty(
            audioUnit,
            kAudioOutputUnitProperty_CurrentDevice,
            kAudioUnitScope_Global,
            0,
            &did,
            UInt32(MemoryLayout<AudioDeviceID>.size)
        )
        if bindStatus == noErr {
            Log.info("Mic bound to user-selected device uid='\(uid)' (deviceID=\(deviceID))")
        } else {
            Log.error("AudioUnitSetProperty(CurrentDevice) failed for uid '\(uid)': OSStatus \(bindStatus); falling back to default")
            bindCurrentDefaultInputDevice(to: engine)
        }
    }
}
