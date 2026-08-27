import XCTest
import Foundation
@testable import StenopadAudioCaptureLib

final class IPCTests: XCTestCase {
    func testCommandDecoding() throws {
        let json = """
        {"cmd": "start", "args": {"outputPath": "/tmp/test.wav"}}
        """

        let data = json.data(using: .utf8)!
        let decoder = JSONDecoder()
        let command = try decoder.decode(Command.self, from: data)

        XCTAssertEqual(command.cmd, "start")
        XCTAssertNotNil(command.args)

        if let args = command.args, case .string(let path) = args["outputPath"] {
            XCTAssertEqual(path, "/tmp/test.wav")
        } else {
            XCTFail("outputPath not found or wrong type")
        }
    }

    func testCommandDecodingNoArgs() throws {
        let json = """
        {"cmd": "pause"}
        """

        let data = json.data(using: .utf8)!
        let decoder = JSONDecoder()
        let command = try decoder.decode(Command.self, from: data)

        XCTAssertEqual(command.cmd, "pause")
        XCTAssertNil(command.args)
    }

    func testEventEmission() throws {
        // Redirect stdout to a pipe
        let pipe = Pipe()
        let originalStdout = dup(STDOUT_FILENO)
        dup2(pipe.fileHandleForWriting.fileDescriptor, STDOUT_FILENO)

        // Emit an event
        IPC.emit(type: "state", data: ["state": "ready"])

        // Restore stdout
        fflush(stdout)
        dup2(originalStdout, STDOUT_FILENO)
        close(originalStdout)

        // Read from pipe
        let data = pipe.fileHandleForReading.availableData
        let output = String(data: data, encoding: .utf8) ?? ""

        // Should be newline-terminated JSON
        XCTAssertTrue(output.hasSuffix("\n"))

        let trimmed = output.trimmingCharacters(in: .whitespacesAndNewlines)
        let jsonData = trimmed.data(using: .utf8)!
        let parsed = try JSONSerialization.jsonObject(with: jsonData) as! [String: Any]

        XCTAssertEqual(parsed["type"] as? String, "state")
        XCTAssertNotNil(parsed["ts"])

        let dataDict = parsed["data"] as! [String: Any]
        XCTAssertEqual(dataDict["state"] as? String, "ready")
    }

    func testAnyCodableTypes() throws {
        let json = """
        {
            "cmd": "test",
            "args": {
                "string": "hello",
                "int": 42,
                "double": 3.14,
                "bool": true
            }
        }
        """

        let data = json.data(using: .utf8)!
        let decoder = JSONDecoder()
        let command = try decoder.decode(Command.self, from: data)

        XCTAssertEqual(command.cmd, "test")

        guard let args = command.args else {
            XCTFail("args missing")
            return
        }

        if case .string(let s) = args["string"] {
            XCTAssertEqual(s, "hello")
        } else {
            XCTFail("string mismatch")
        }

        if case .int(let i) = args["int"] {
            XCTAssertEqual(i, 42)
        } else {
            XCTFail("int mismatch")
        }

        if case .double(let d) = args["double"] {
            XCTAssertEqual(d, 3.14, accuracy: 0.001)
        } else {
            XCTFail("double mismatch")
        }

        if case .bool(let b) = args["bool"] {
            XCTAssertTrue(b)
        } else {
            XCTFail("bool mismatch")
        }
    }
}
