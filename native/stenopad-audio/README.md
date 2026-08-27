# Schwätzle Audio Capture

Swift audio-capture sidecar for Schwätzle Tauri app. Records microphone + system audio to 2-channel WAV files (16 kHz, 16-bit PCM) with real-time VU-meter levels over stdout.

## What This Is

A macOS-only executable spawned by the Tauri shell as a sidecar process. Communicates via newline-delimited JSON:

- **stdin**: Commands from Tauri (`start`, `pause`, `resume`, `stop`, `shutdown`)
- **stdout**: Events to Tauri (`state`, `level`, `complete`, `error`)
- **stderr**: Debug logs (does NOT pollute stdout)

### WAV Format

- 16 kHz sample rate
- 2 channels (interleaved)
- 16-bit PCM
- Channel 0: microphone
- Channel 1: system audio

## Requirements

- macOS 13.0+
- Swift 5.10+
- Xcode Command Line Tools
- TCC permissions:
  - **Microphone** (Privacy & Security → Microphone)
  - **Screen Recording** (Privacy & Security → Screen Recording)

## Build

```bash
cd swift-audio
swift build -c release
```

Binary outputs to `.build/release/StenopadAudioCapture`.

For Tauri sidecar integration, rename to `stenopad-audio-aarch64-apple-darwin` (or appropriate target triple) and place in the sidecar resource directory per Tauri's sidecar conventions.

## Test

```bash
swift test
```

## Manual Test

```bash
# Start recording
echo '{"cmd":"start","args":{"outputPath":"/tmp/test.wav"}}' | .build/release/StenopadAudioCapture

# In another terminal after a few seconds:
# (Note: stdin-based commands won't work from the same terminal; use programmatic control or just kill the process)
killall StenopadAudioCapture

# Play back
afplay /tmp/test.wav
```

You'll see JSON events on stdout and debug logs on stderr. The helper emits `level` events at ~30 Hz while recording.

## IPC Contract

### Commands (stdin)

```json
{"cmd": "start", "args": {"outputPath": "/absolute/path.wav"}}
{"cmd": "pause"}
{"cmd": "resume"}
{"cmd": "stop"}
{"cmd": "status"}
{"cmd": "shutdown"}
```

### Events (stdout)

```json
{"type": "state", "ts": 1747234567.89, "data": {"state": "ready"}}
{"type": "state", "ts": ..., "data": {"state": "recording"}}
{"type": "state", "ts": ..., "data": {"state": "paused"}}
{"type": "state", "ts": ..., "data": {"state": "stopped"}}
{"type": "level", "ts": ..., "data": {"mic": 0.42, "system": 0.18}}
{"type": "complete", "ts": ..., "data": {"path": "/abs/path.wav", "durationSec": 3642.5}}
{"type": "error", "ts": ..., "data": {"code": "PERMISSION_DENIED", "message": "...", "hint": "..."}}
```

VU meter levels are normalized 0..1 (linear mapping from -60 dBFS = 0, 0 dBFS = 1).

## Project Structure

```
swift-audio/
├── Package.swift
├── README.md
├── Sources/StenopadAudioCapture/
│   ├── main.swift           # Entry point, command loop
│   ├── IPC.swift            # stdin/stdout JSON protocol
│   ├── Recorder.swift       # State machine (start/pause/resume/stop)
│   ├── MicCapture.swift     # AVAudioEngine microphone tap
│   ├── SystemCapture.swift  # ScreenCaptureKit audio-only stream
│   ├── WAVWriter.swift      # 2-channel interleaved WAV writer
│   ├── AudioRing.swift      # Ring buffer for level metering
│   └── Logging.swift        # stderr-only logging
└── Tests/StenopadAudioCaptureTests/
    ├── WAVWriterTests.swift
    └── IPCTests.swift
```

## Notes

- Binary name `StenopadAudioCapture` from Swift Package Manager; Tauri expects target-triple suffix (e.g., `stenopad-audio-aarch64-apple-darwin`).
- ScreenCaptureKit requires Screen Recording permission even for audio-only capture (macOS security model).
- All log output goes to stderr; stdout is JSON-only.
- On crash or forced termination during recording, the WAV file may have an incomplete header (size fields zeroed). The helper rewrites the header on graceful `stop`.

## License

Part of the Schwätzle project.
