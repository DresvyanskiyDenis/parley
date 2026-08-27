import CoreAudio
import Foundation

/// Enumerate available macOS input devices via Core Audio.
///
/// Used by:
///   - `list-input-devices` CLI subcommand (printed to stdout as JSON, then exit).
///   - `MicCapture` to translate a stored device UID into an AudioDeviceID
///     and bind it via `kAudioOutputUnitProperty_CurrentDevice` at engine
///     start. Without an explicit selection, MicCapture falls back to the
///     system default (existing behaviour from §2.5 in the handoff).
public enum InputDevices {
    public struct Device {
        public let id: String      // device UID — stable across reboots
        public let name: String
        public let isDefault: Bool
        public let isBluetooth: Bool
        public let deviceID: AudioDeviceID
    }

    /// All input-capable devices on the system.
    public static func list() -> [Device] {
        let defaultID = defaultInputDeviceID()
        let allIDs = allAudioDeviceIDs()

        return allIDs.compactMap { devID -> Device? in
            guard hasInputStreams(deviceID: devID) else { return nil }
            guard let uid = stringProperty(deviceID: devID, selector: kAudioDevicePropertyDeviceUID) else {
                return nil
            }
            let name = stringProperty(deviceID: devID, selector: kAudioObjectPropertyName) ?? uid
            return Device(
                id: uid,
                name: name,
                isDefault: devID == defaultID,
                isBluetooth: transportType(deviceID: devID) == kAudioDeviceTransportTypeBluetooth
                    || transportType(deviceID: devID) == kAudioDeviceTransportTypeBluetoothLE,
                deviceID: devID
            )
        }
    }

    /// Resolve a stored device UID (e.g. "BuiltInMicrophoneDevice", an
    /// AirPods UID, etc.) into a live AudioDeviceID. Returns nil if the
    /// device is no longer connected.
    public static func deviceID(forUID uid: String) -> AudioDeviceID? {
        for devID in allAudioDeviceIDs() {
            guard hasInputStreams(deviceID: devID) else { continue }
            if stringProperty(deviceID: devID, selector: kAudioDevicePropertyDeviceUID) == uid {
                return devID
            }
        }
        return nil
    }

    // MARK: - Low-level Core Audio helpers

    private static func defaultInputDeviceID() -> AudioDeviceID {
        var deviceID: AudioDeviceID = kAudioObjectUnknown
        var size: UInt32 = UInt32(MemoryLayout<AudioDeviceID>.size)
        var address = AudioObjectPropertyAddress(
            mSelector: kAudioHardwarePropertyDefaultInputDevice,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        let status = AudioObjectGetPropertyData(
            AudioObjectID(kAudioObjectSystemObject),
            &address, 0, nil, &size, &deviceID
        )
        guard status == noErr else { return kAudioObjectUnknown }
        return deviceID
    }

    private static func allAudioDeviceIDs() -> [AudioDeviceID] {
        var address = AudioObjectPropertyAddress(
            mSelector: kAudioHardwarePropertyDevices,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        var dataSize: UInt32 = 0
        let sizeStatus = AudioObjectGetPropertyDataSize(
            AudioObjectID(kAudioObjectSystemObject),
            &address, 0, nil, &dataSize
        )
        guard sizeStatus == noErr, dataSize > 0 else { return [] }

        let count = Int(dataSize) / MemoryLayout<AudioDeviceID>.size
        var ids = [AudioDeviceID](repeating: kAudioObjectUnknown, count: count)
        let status = AudioObjectGetPropertyData(
            AudioObjectID(kAudioObjectSystemObject),
            &address, 0, nil, &dataSize, &ids
        )
        guard status == noErr else { return [] }
        return ids
    }

    /// Whether the given device has at least one input stream (i.e. can
    /// record audio). Filters out pure output devices (speakers, HDMI out).
    private static func hasInputStreams(deviceID: AudioDeviceID) -> Bool {
        var address = AudioObjectPropertyAddress(
            mSelector: kAudioDevicePropertyStreamConfiguration,
            mScope: kAudioDevicePropertyScopeInput,
            mElement: kAudioObjectPropertyElementMain
        )
        var dataSize: UInt32 = 0
        let sizeStatus = AudioObjectGetPropertyDataSize(deviceID, &address, 0, nil, &dataSize)
        guard sizeStatus == noErr, dataSize > 0 else { return false }

        let bufferList = UnsafeMutablePointer<AudioBufferList>.allocate(capacity: Int(dataSize))
        defer { bufferList.deallocate() }
        let status = AudioObjectGetPropertyData(deviceID, &address, 0, nil, &dataSize, bufferList)
        guard status == noErr else { return false }

        let abl = UnsafeMutableAudioBufferListPointer(bufferList)
        for buffer in abl {
            if buffer.mNumberChannels > 0 { return true }
        }
        return false
    }

    private static func stringProperty(deviceID: AudioDeviceID, selector: AudioObjectPropertySelector) -> String? {
        var address = AudioObjectPropertyAddress(
            mSelector: selector,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        var size: UInt32 = UInt32(MemoryLayout<CFString>.size)
        var cf: Unmanaged<CFString>?
        let status = AudioObjectGetPropertyData(deviceID, &address, 0, nil, &size, &cf)
        guard status == noErr, let value = cf?.takeRetainedValue() as String? else { return nil }
        return value
    }

    private static func transportType(deviceID: AudioDeviceID) -> UInt32 {
        var address = AudioObjectPropertyAddress(
            mSelector: kAudioDevicePropertyTransportType,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        var size: UInt32 = UInt32(MemoryLayout<UInt32>.size)
        var value: UInt32 = 0
        let status = AudioObjectGetPropertyData(deviceID, &address, 0, nil, &size, &value)
        guard status == noErr else { return 0 }
        return value
    }
}
