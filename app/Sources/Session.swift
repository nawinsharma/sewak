import Foundation

/// What the panels show: one request at a time, from typing it to its result.
@MainActor
final class Session: ObservableObject {
    struct Line: Identifiable {
        let id = UUID()
        let kind: String
        let text: String
    }

    struct Question {
        let id: Int
        let text: String
    }

    @Published var draft = ""
    @Published private(set) var request = ""
    @Published private(set) var lines: [Line] = []
    @Published private(set) var question: Question?
    @Published private(set) var working = false
    @Published private(set) var preview = false

    let brain = Brain()
    var onFinish: (() -> Void)?

    init() {
        brain.onEvent = { [weak self] in self?.handle($0) }
    }

    func submit(_ text: String) {
        let text = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, !working else { return }
        draft = ""
        request = text
        lines = []
        question = nil
        working = true
        preview = !Settings.live
        brain.send(["type": "task", "text": text, "live": Settings.live, "model": Settings.model,
                    "speak": Settings.speak])
    }

    func answer(_ ok: Bool) {
        guard let question else { return }
        self.question = nil
        brain.send(["type": "answer", "id": question.id, "ok": ok])
    }

    func stop() {
        question = nil
        brain.send(["type": "stop"])
    }

    private func handle(_ event: Brain.Event) {
        switch event {
        case let .line(kind, text):
            // Turn numbers, timings and log paths are for the terminal.
            if kind != "info" || text.hasPrefix("paused") || text == "stopped" || text.hasPrefix("Enter would")
                || text.hasPrefix("paste would") {
                lines.append(Line(kind: kind, text: text))
            }
        case let .ask(id, text):
            question = Question(id: id, text: text)
        case .finished:
            finish()
        case let .died(reason):
            guard working else { return }
            lines.append(Line(kind: "error", text: reason))
            finish()
        }
    }

    private func finish() {
        working = false
        question = nil
        onFinish?()
    }
}

enum Settings {
    private static let store = UserDefaults.standard

    /// Off until you turn it on: Sewak then only shows what it would do.
    static var live: Bool {
        get { store.bool(forKey: "live") }
        set { store.set(newValue, forKey: "live") }
    }

    static var speak: Bool {
        get { store.bool(forKey: "speak") }
        set { store.set(newValue, forKey: "speak") }
    }

    static var model: String {
        get { store.string(forKey: "model") ?? models[0].id }
        set { store.set(newValue, forKey: "model") }
    }

    static let models: [(id: String, name: String)] = [
        ("claude-code:opus", "Claude Code: Opus (smartest)"),
        ("claude-code:sonnet", "Claude Code: Sonnet"),
        ("claude-code:haiku", "Claude Code: Haiku (fastest)"),
        ("ollama:qwen2.5vl:3b", "On this Mac: Qwen 2.5 VL 3B"),
    ]
}
