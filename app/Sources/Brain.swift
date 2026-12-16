import Foundation

/// The Python brain (`sewak.serve`), run as a child process. JSON lines over its stdin and stdout;
/// no network port. It exits by itself when this app goes away, because its stdin closes.
@MainActor
final class Brain {
    enum Event {
        case line(kind: String, text: String)
        case ask(id: Int, text: String)
        case finished
        case died(String)
    }

    var onEvent: ((Event) -> Void)?
    private var process: Process?
    private var input: FileHandle?

    func send(_ message: [String: Any]) {
        guard start(), let data = try? JSONSerialization.data(withJSONObject: message) else { return }
        try? input?.write(contentsOf: data + Data("\n".utf8))
    }

    /// Starts the brain if it is not running. Reports and returns false when it cannot.
    @discardableResult
    func start() -> Bool {
        if process?.isRunning == true { return true }
        guard let python = Bundle.main.object(forInfoDictionaryKey: "SewakPython") as? String,
              FileManager.default.isExecutableFile(atPath: python) else {
            onEvent?(.died("Sewak's Python part is missing. Run app/build.sh again."))
            return false
        }
        let child = Process(), stdin = Pipe(), stdout = Pipe()
        child.executableURL = URL(fileURLWithPath: python)
        child.arguments = ["-m", "sewak.serve"]
        child.currentDirectoryURL = FileManager.default.homeDirectoryForCurrentUser
        child.standardInput = stdin
        child.standardOutput = stdout
        child.standardError = Self.log()
        child.terminationHandler = { ended in
            Task { @MainActor [weak self] in
                guard let self, self.process === ended else { return }
                self.process = nil
                self.onEvent?(.died("Sewak's Python part stopped. Details: ~/Library/Logs/Sewak.log"))
            }
        }
        do { try child.run() } catch {
            onEvent?(.died("Could not start: \(error.localizedDescription)"))
            return false
        }
        process = child
        input = stdin.fileHandleForWriting
        let lines = stdout.fileHandleForReading.bytes.lines
        Task { [weak self] in
            do {
                for try await line in lines { self?.receive(line) }
            } catch {}  // the pipe closed: terminationHandler reports it
        }
        return true
    }

    private func receive(_ line: String) {
        guard let event = try? JSONSerialization.jsonObject(with: Data(line.utf8)) as? [String: Any] else { return }
        let text = event["text"] as? String ?? ""
        switch event["type"] as? String {
        case "line": onEvent?(.line(kind: event["kind"] as? String ?? "info", text: text))
        case "ask": onEvent?(.ask(id: event["id"] as? Int ?? 0, text: text))
        case "finished": onEvent?(.finished)
        default: break
        }
    }

    private static func log() -> FileHandle {
        let url = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs/Sewak.log")
        FileManager.default.createFile(atPath: url.path, contents: nil, attributes: [.posixPermissions: 0o600])
        return (try? FileHandle(forWritingTo: url)) ?? .nullDevice
    }
}
