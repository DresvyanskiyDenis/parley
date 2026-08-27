import Foundation

// Simple type-erased wrapper for heterogeneous JSON values
public enum AnyCodable: Decodable {
    case string(String)
    case int(Int)
    case double(Double)
    case bool(Bool)

    public init(from decoder: Decoder) throws {
        let container = try decoder.singleValueContainer()
        if let s = try? container.decode(String.self) {
            self = .string(s)
        } else if let i = try? container.decode(Int.self) {
            self = .int(i)
        } else if let d = try? container.decode(Double.self) {
            self = .double(d)
        } else if let b = try? container.decode(Bool.self) {
            self = .bool(b)
        } else {
            throw DecodingError.dataCorrupted(
                DecodingError.Context(codingPath: decoder.codingPath, debugDescription: "Unsupported type")
            )
        }
    }

    public var stringValue: String? {
        if case .string(let s) = self { return s }
        return nil
    }
}

public struct Command: Decodable {
    public let cmd: String
    public let args: [String: AnyCodable]?
}

public enum IPC {
    private static let encoder: JSONEncoder = {
        let enc = JSONEncoder()
        enc.outputFormatting = .sortedKeys
        return enc
    }()

    private static let decoder = JSONDecoder()

    public static func readCommand() -> Command? {
        guard let line = readLine(strippingNewline: true), !line.isEmpty else {
            return nil
        }

        Log.debug("Received command: \(line)")

        guard let data = line.data(using: .utf8) else {
            Log.error("Failed to convert line to UTF-8")
            return nil
        }

        do {
            return try decoder.decode(Command.self, from: data)
        } catch {
            Log.error("Failed to decode command: \(error)")
            return nil
        }
    }

    public static func emit(type: String, data: [String: Any]) {
        let ts = Date().timeIntervalSince1970
        let payload: [String: Any] = [
            "type": type,
            "ts": ts,
            "data": data
        ]

        do {
            let jsonData = try JSONSerialization.data(withJSONObject: payload, options: .sortedKeys)
            if let jsonString = String(data: jsonData, encoding: .utf8) {
                print(jsonString)
                fflush(stdout)
            }
        } catch {
            Log.error("Failed to encode event: \(error)")
        }
    }

    public static func emitState(_ state: String) {
        emit(type: "state", data: ["state": state])
    }

    public static func emitLevel(mic: Double, system: Double) {
        emit(type: "level", data: ["mic": mic, "system": system])
    }

    public static func emitComplete(path: String, durationSec: Double) {
        emit(type: "complete", data: ["path": path, "durationSec": durationSec])
    }

    public static func emitError(code: String, message: String, hint: String? = nil) {
        var data: [String: Any] = [
            "code": code,
            "message": message
        ]
        if let hint = hint {
            data["hint"] = hint
        }
        emit(type: "error", data: data)
    }
}
