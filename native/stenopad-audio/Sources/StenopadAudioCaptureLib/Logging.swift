import Foundation

public enum Log {
    public static func info(_ msg: String) {
        let line = "[INFO] \(msg)\n"
        if let data = line.data(using: .utf8) {
            FileHandle.standardError.write(data)
        }
    }

    public static func error(_ msg: String) {
        let line = "[ERROR] \(msg)\n"
        if let data = line.data(using: .utf8) {
            FileHandle.standardError.write(data)
        }
    }

    public static func debug(_ msg: String) {
        let line = "[DEBUG] \(msg)\n"
        if let data = line.data(using: .utf8) {
            FileHandle.standardError.write(data)
        }
    }
}
