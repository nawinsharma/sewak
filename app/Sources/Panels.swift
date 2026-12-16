import AppKit
import SwiftUI

/// Where you type. Takes the keyboard without making Sewak the active app, so the app you
/// were using stays the one Sewak works in.
final class AskPanel: NSPanel {
    var onClose: (() -> Void)?
    override var canBecomeKey: Bool { true }
    override func cancelOperation(_ sender: Any?) { onClose?() }
}

/// Progress and questions. Never takes the keyboard: Sewak's typing must reach your app.
final class ProgressPanel: NSPanel {
    override var canBecomeKey: Bool { false }
}

/// Buttons must work on the first click, in a window that is never active.
final class FirstClickView<Content: View>: NSHostingView<Content> {
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
}

extension NSPanel {
    func setUp(_ view: NSView) {
        isFloatingPanel = true
        level = .statusBar
        collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        isOpaque = false
        backgroundColor = .clear
        hasShadow = true
        hidesOnDeactivate = false
        isReleasedWhenClosed = false
        #if !DEBUG
        sharingType = .none  // keep Sewak out of its own screenshots
        #endif
        contentView = view
    }
}

struct AskView: View {
    @ObservedObject var session: Session
    let submit: () -> Void
    @FocusState private var focused: Bool

    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: "cursorarrow.rays").font(.title2).foregroundStyle(.tint)
            TextField("What should Sewak do?", text: $session.draft)
                .textFieldStyle(.plain)
                .font(.title2)
                .focused($focused)
                .onSubmit(submit)
        }
        .padding(.horizontal, 18)
        .frame(width: 560, height: 60)
        .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 16))
        .onAppear { focused = true }
    }
}

struct StatusView: View {
    @ObservedObject var session: Session
    let close: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .firstTextBaseline) {
                Text(session.request).font(.headline).lineLimit(2)
                Spacer()
                if session.working {
                    Button("Stop", action: session.stop).controlSize(.small).help("Or press Esc twice")
                } else {
                    Button(action: close) { Image(systemName: "xmark") }
                        .buttonStyle(.plain).foregroundStyle(.secondary).accessibilityLabel("Close")
                }
            }
            ForEach(session.lines.suffix(6)) { LineView(line: $0) }
            if let question = session.question {
                VStack(alignment: .leading, spacing: 8) {
                    Text(question.text).fixedSize(horizontal: false, vertical: true)
                    HStack {
                        Button("Don't allow") { session.answer(false) }
                        Button("Allow") { session.answer(true) }.buttonStyle(.borderedProminent)
                    }
                }
                .padding(10)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(.orange.opacity(0.15), in: RoundedRectangle(cornerRadius: 10))
            } else if session.working {
                HStack(spacing: 6) {
                    ProgressView().controlSize(.small)
                    Text("Working…").foregroundStyle(.secondary)
                }
            }
            if session.preview {
                Label("Preview: nothing is clicked. Turn on “Control my Mac” in Sewak's menu.", systemImage: "eye")
                    .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(14)
        .frame(width: 340, alignment: .leading)
        .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 14))
    }
}

struct LineView: View {
    let line: Session.Line

    var body: some View {
        Label {
            Text(line.text).lineLimit(line.kind == "reply" ? 8 : 2).textSelection(.disabled)
        } icon: {
            switch line.kind {
            case "reply": Image(systemName: "text.bubble.fill").foregroundStyle(.tint)
            case "step": Image(systemName: "cursorarrow.click").foregroundStyle(.secondary)
            case "error": Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(.orange)
            default: Image(systemName: "info.circle").foregroundStyle(.secondary)
            }
        }
        .font(line.kind == "reply" ? .body : .callout)
    }
}
