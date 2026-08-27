import Foundation
import StenopadAudioCaptureLib

let version = "1.0.0"

@available(macOS 13.0, *)
func runMain() async {
    let args = CommandLine.arguments

    if args.contains("--version") {
        print("stenopad-audio \(version)")
        exit(0)
    }

    // One-shot subcommand: enumerate input devices and exit. Used by the
    // Rust `ipc_list_input_devices` command to populate the mic-picker
    // dropdown in the Record view. Output is a single-line JSON array on
    // stdout so the caller can parse it without an IPC framing layer.
    if args.count > 1 && args[1] == "list-input-devices" {
        let devices = InputDevices.list().map { dev -> [String: Any] in
            return [
                "id": dev.id,
                "name": dev.name,
                "isDefault": dev.isDefault,
                "isBluetooth": dev.isBluetooth,
            ]
        }
        if let data = try? JSONSerialization.data(withJSONObject: devices, options: []),
           let str = String(data: data, encoding: .utf8) {
            print(str)
        } else {
            print("[]")
        }
        exit(0)
    }

    Log.info("Schwätzle Audio Capture \(version) starting")

    IPC.emitState("ready")

    let recorder = Recorder()
    var shouldRun = true

    while shouldRun {
        guard let command = IPC.readCommand() else {
            Log.info("EOF on stdin, exiting")
            break
        }

        do {
            switch command.cmd {
            case "start":
                guard let args = command.args,
                      case .string(let path) = args["outputPath"] else {
                    IPC.emitError(code: "INVALID_ARGS", message: "Missing outputPath")
                    continue
                }

                // Optional: caller can pin a specific input device (e.g.
                // AirPods) by UID. Missing / "default" / "" → use the
                // system default input.
                let inputDeviceUID: String? = {
                    if case .some(.string(let uid)) = args["inputDeviceUID"] {
                        return uid.isEmpty ? nil : uid
                    }
                    return nil
                }()

                try await recorder.start(outputPath: path, inputDeviceUID: inputDeviceUID)

            case "pause":
                recorder.pause()

            case "resume":
                recorder.resume()

            case "stop":
                try await recorder.stop()

            case "status":
                IPC.emit(type: "status", data: ["ok": true])

            case "shutdown":
                Log.info("Shutdown requested")
                try? await recorder.stop()
                shouldRun = false

            default:
                Log.error("Unknown command: \(command.cmd)")
                IPC.emitError(code: "UNKNOWN_COMMAND", message: "Unknown command: \(command.cmd)")
            }
        } catch {
            Log.error("Command execution failed: \(error)")
            IPC.emitError(code: "EXECUTION_ERROR", message: "\(error)")
        }
    }

    Log.info("Exiting")
    exit(0)
}

if #available(macOS 13.0, *) {
    Task {
        await runMain()
    }
    RunLoop.main.run()
} else {
    fatalError("macOS 13.0 or later required")
}
