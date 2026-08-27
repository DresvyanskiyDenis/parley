import AVFoundation
import CoreAudio
import Foundation

@available(macOS 14.4, *)
class SystemCapture {
    private let onSamples: ([Int16]) -> Void

    private var tapID: AudioObjectID = kAudioObjectUnknown
    private var aggregateID: AudioObjectID = kAudioObjectUnknown
    private var ioProcID: AudioDeviceIOProcID?
    private var converter: AVAudioConverter?
    private var sourceFormat: AVAudioFormat?

    private let targetFormat = AVAudioFormat(
        commonFormat: .pcmFormatInt16,
        sampleRate: 16000,
        channels: 1,
        interleaved: true
    )!

    init(onSamples: @escaping ([Int16]) -> Void) {
        self.onSamples = onSamples
    }

    func start() async throws {
        // 1. Create a stereo system-wide tap. Exclude our own audio so any
        //    sounds the app itself emits don't loop back into the recording.
        //    The exclude list takes AudioObjectIDs (CoreAudio process objects),
        //    not POSIX PIDs — translate first; if translation fails, fall back
        //    to a permissive empty list (Schwätzle emits no audio anyway).
        var excludes: [AudioObjectID] = []
        if let selfObj = Self.audioObjectID(forPID: getpid()) {
            excludes = [selfObj]
        }
        let tapDesc = CATapDescription(stereoGlobalTapButExcludeProcesses: excludes)
        tapDesc.uuid = UUID()
        tapDesc.isPrivate = true

        var tapID: AudioObjectID = kAudioObjectUnknown
        let tapStatus = AudioHardwareCreateProcessTap(tapDesc, &tapID)
        guard tapStatus == noErr, tapID != kAudioObjectUnknown else {
            throw CaptureError.sckError("AudioHardwareCreateProcessTap failed: OSStatus \(tapStatus)")
        }
        self.tapID = tapID

        // 2. Query the tap's native stream format so we know what AVAudioConverter
        //    to build. The tap delivers Float32 non-interleaved at the system rate
        //    (typically 48000 Hz, 2 ch).
        let tapFormat = try Self.readStreamFormat(of: tapID)
        guard let sourceFormat = AVAudioFormat(streamDescription: &tapFormat.pointee) else {
            throw CaptureError.sckError("Failed to wrap tap ASBD in AVAudioFormat")
        }
        tapFormat.deallocate()
        self.sourceFormat = sourceFormat

        Log.info("Tap format: \(sourceFormat.sampleRate) Hz, \(sourceFormat.channelCount) ch")

        guard let converter = AVAudioConverter(from: sourceFormat, to: targetFormat) else {
            throw CaptureError.sckError("Failed to create AVAudioConverter for tap")
        }
        self.converter = converter

        // 3. Wrap the tap in a private aggregate device so we can read samples
        //    via an IOProc callback.
        let aggUID = "stenopad-tap-\(tapDesc.uuid.uuidString)"
        let aggDesc: [String: Any] = [
            kAudioAggregateDeviceNameKey as String: "Schwätzle System Audio Tap",
            kAudioAggregateDeviceUIDKey as String: aggUID,
            kAudioAggregateDeviceIsPrivateKey as String: true,
            kAudioAggregateDeviceIsStackedKey as String: false,
            kAudioAggregateDeviceTapAutoStartKey as String: true,
            kAudioAggregateDeviceTapListKey as String: [
                [
                    kAudioSubTapUIDKey as String: tapDesc.uuid.uuidString,
                    kAudioSubTapDriftCompensationKey as String: true,
                ]
            ],
        ]

        var aggregateID: AudioObjectID = kAudioObjectUnknown
        let aggStatus = AudioHardwareCreateAggregateDevice(aggDesc as CFDictionary, &aggregateID)
        guard aggStatus == noErr, aggregateID != kAudioObjectUnknown else {
            throw CaptureError.sckError("AudioHardwareCreateAggregateDevice failed: OSStatus \(aggStatus)")
        }
        self.aggregateID = aggregateID

        // 4. Register the IOProc — invoked from a Core Audio realtime thread.
        let selfPtr = Unmanaged.passUnretained(self).toOpaque()
        var ioProcID: AudioDeviceIOProcID?
        let procStatus = AudioDeviceCreateIOProcID(
            aggregateID,
            { _, _, inInputData, _, _, _, clientData in
                guard let clientData = clientData else { return noErr }
                let capture = Unmanaged<SystemCapture>.fromOpaque(clientData).takeUnretainedValue()
                capture.handleInputBuffers(inInputData)
                return noErr
            },
            selfPtr,
            &ioProcID
        )
        guard procStatus == noErr, let ioProcID = ioProcID else {
            throw CaptureError.sckError("AudioDeviceCreateIOProcID failed: OSStatus \(procStatus)")
        }
        self.ioProcID = ioProcID

        // 5. Start. On first call macOS prompts the user for
        //    "System Audio Recording Only" if not yet granted.
        let startStatus = AudioDeviceStart(aggregateID, ioProcID)
        guard startStatus == noErr else {
            if startStatus == 1_852_797_029 /* 'nope' kAudioHardwareNotRunningError-ish */ {
                throw CaptureError.permissionDenied
            }
            throw CaptureError.sckError("AudioDeviceStart failed: OSStatus \(startStatus)")
        }

        Log.info("System audio capture started (Core Audio tap)")
    }

    func stop() async throws {
        if aggregateID != kAudioObjectUnknown, let procID = ioProcID {
            AudioDeviceStop(aggregateID, procID)
            AudioDeviceDestroyIOProcID(aggregateID, procID)
            ioProcID = nil
        }
        if aggregateID != kAudioObjectUnknown {
            AudioHardwareDestroyAggregateDevice(aggregateID)
            aggregateID = kAudioObjectUnknown
        }
        if tapID != kAudioObjectUnknown {
            AudioHardwareDestroyProcessTap(tapID)
            tapID = kAudioObjectUnknown
        }
        converter = nil
        sourceFormat = nil
        Log.info("System audio capture stopped")
    }

    // MARK: - Format probing

    private static func audioObjectID(forPID pid: pid_t) -> AudioObjectID? {
        var address = AudioObjectPropertyAddress(
            mSelector: kAudioHardwarePropertyTranslatePIDToProcessObject,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        var inputPID = pid
        var outID: AudioObjectID = kAudioObjectUnknown
        var outSize: UInt32 = UInt32(MemoryLayout<AudioObjectID>.size)
        let status = withUnsafePointer(to: &inputPID) { qualifier -> OSStatus in
            AudioObjectGetPropertyData(
                AudioObjectID(kAudioObjectSystemObject),
                &address,
                UInt32(MemoryLayout<pid_t>.size),
                qualifier,
                &outSize,
                &outID
            )
        }
        guard status == noErr, outID != kAudioObjectUnknown else { return nil }
        return outID
    }

    private static func readStreamFormat(of objectID: AudioObjectID) throws -> UnsafeMutablePointer<AudioStreamBasicDescription> {
        var address = AudioObjectPropertyAddress(
            mSelector: kAudioTapPropertyFormat,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        var size: UInt32 = UInt32(MemoryLayout<AudioStreamBasicDescription>.size)
        let asbdPtr = UnsafeMutablePointer<AudioStreamBasicDescription>.allocate(capacity: 1)
        let status = AudioObjectGetPropertyData(objectID, &address, 0, nil, &size, asbdPtr)
        guard status == noErr else {
            asbdPtr.deallocate()
            throw CaptureError.sckError("AudioObjectGetPropertyData(kAudioTapPropertyFormat) failed: OSStatus \(status)")
        }
        return asbdPtr
    }

    // MARK: - Realtime callback (runs off the main thread)

    private func handleInputBuffers(_ inInputData: UnsafePointer<AudioBufferList>) {
        guard let converter = self.converter,
              let sourceFormat = self.sourceFormat else { return }

        let abl = UnsafeMutableAudioBufferListPointer(UnsafeMutablePointer(mutating: inInputData))
        guard abl.count > 0 else { return }

        let bytesPerFrame = max(1, Int(sourceFormat.streamDescription.pointee.mBytesPerFrame))
        let frameCount = Int(abl[0].mDataByteSize) / max(1, bytesPerFrame)
        guard frameCount > 0 else { return }

        // Wrap the incoming AudioBufferList in an AVAudioPCMBuffer (zero-copy view).
        guard let sourceBuffer = AVAudioPCMBuffer(
            pcmFormat: sourceFormat,
            bufferListNoCopy: inInputData,
            deallocator: nil
        ) else { return }

        let outFrameCapacity = AVAudioFrameCount(
            Double(frameCount) * targetFormat.sampleRate / sourceFormat.sampleRate
        ) + 1
        guard let convertedBuffer = AVAudioPCMBuffer(
            pcmFormat: targetFormat,
            frameCapacity: outFrameCapacity
        ) else { return }

        var error: NSError?
        var consumed = false
        let inputBlock: AVAudioConverterInputBlock = { _, outStatus in
            if consumed {
                outStatus.pointee = .noDataNow
                return nil
            }
            consumed = true
            outStatus.pointee = .haveData
            return sourceBuffer
        }
        converter.convert(to: convertedBuffer, error: &error, withInputFrom: inputBlock)

        if let error = error {
            Log.error("System tap conversion error: \(error)")
            return
        }

        guard let channelData = convertedBuffer.int16ChannelData else { return }
        let samples = Array(UnsafeBufferPointer(start: channelData[0], count: Int(convertedBuffer.frameLength)))
        onSamples(samples)
    }
}
