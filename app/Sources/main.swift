import AppKit
import ApplicationServices
import Carbon.HIToolbox
import Combine
import SwiftUI

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate, NSMenuDelegate {
    private let session = Session()
    private let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
    private lazy var askPanel = AskPanel(contentRect: .zero, styleMask: [.borderless, .nonactivatingPanel],
                                         backing: .buffered, defer: true)
    private lazy var progressPanel = ProgressPanel(contentRect: .zero, styleMask: [.borderless, .nonactivatingPanel],
                                                   backing: .buffered, defer: true)
    private var hideLater: DispatchWorkItem?
    private var changes: AnyCancellable?

    func applicationDidFinishLaunching(_ notification: Notification) {
        item.button?.image = NSImage(systemSymbolName: "cursorarrow.rays", accessibilityDescription: "Sewak")
        let menu = NSMenu()
        menu.delegate = self
        item.menu = menu

        askPanel.setUp(FirstClickView(rootView: AskView(session: session) { [weak self] in self?.submit() }))
        askPanel.onClose = { [weak self] in self?.askPanel.orderOut(nil) }
        progressPanel.setUp(FirstClickView(rootView: StatusView(session: session) { [weak self] in
            self?.progressPanel.orderOut(nil)
        }))
        changes = session.objectWillChange.sink { [weak self] in
            DispatchQueue.main.async { self?.placeProgress() }
        }
        session.onFinish = { [weak self] in self?.hideSoon() }

        HotKey.register { [weak self] in self?.toggleAsk() }
        session.brain.start()
        #if DEBUG
        if CommandLine.arguments.contains("--ask") { toggleAsk() }
        if let i = CommandLine.arguments.firstIndex(of: "--task"), i + 1 < CommandLine.arguments.count {
            show(CommandLine.arguments[i + 1])
        }
        #endif
    }

    // MARK: Panels

    @objc private func toggleAsk() {
        if askPanel.isVisible { return askPanel.orderOut(nil) }
        guard let screen = NSScreen.main?.visibleFrame else { return }
        askPanel.setContentSize(askPanel.contentView?.fittingSize ?? .init(width: 560, height: 60))
        askPanel.setFrameOrigin(.init(x: screen.midX - askPanel.frame.width / 2, y: screen.minY + screen.height * 0.7))
        askPanel.makeKeyAndOrderFront(nil)
    }

    private func submit() {
        let text = session.draft
        guard !text.trimmingCharacters(in: .whitespaces).isEmpty, !session.working else { return }
        askPanel.orderOut(nil)  // gives the keyboard back to your app before Sewak types
        show(text)
    }

    private func show(_ text: String) {
        hideLater?.cancel()
        session.submit(text)
        placeProgress()
        progressPanel.orderFrontRegardless()
    }

    /// Top right, growing downwards as lines arrive.
    private func placeProgress() {
        guard let screen = NSScreen.main?.visibleFrame, let size = progressPanel.contentView?.fittingSize else { return }
        progressPanel.setFrame(.init(x: screen.maxX - size.width - 16, y: screen.maxY - size.height - 12,
                                     width: size.width, height: size.height), display: true)
    }

    private func hideSoon() {
        let work = DispatchWorkItem { [weak self] in self?.progressPanel.orderOut(nil) }
        hideLater = work
        DispatchQueue.main.asyncAfter(deadline: .now() + 15, execute: work)
    }

    // MARK: Menu

    func menuNeedsUpdate(_ menu: NSMenu) {
        menu.removeAllItems()
        func add(_ title: String, _ action: Selector?, on: Bool = false, value: Any? = nil, to parent: NSMenu) {
            let entry = NSMenuItem(title: title, action: action, keyEquivalent: "")
            entry.target = self
            entry.state = on ? .on : .off
            entry.representedObject = value
            parent.addItem(entry)
        }
        add("Ask Sewak…   ⌃⌥Space", #selector(toggleAsk), to: menu)
        if session.working { add("Stop   Esc Esc", #selector(stop), to: menu) }
        menu.addItem(.separator())
        add("Control my Mac", #selector(toggleLive), on: Settings.live, to: menu)
        add("Speak replies", #selector(toggleSpeak), on: Settings.speak, to: menu)

        let models = NSMenu()
        for model in Settings.models {
            add(model.name, #selector(pickModel), on: model.id == Settings.model, value: model.id, to: models)
        }
        if !Settings.models.contains(where: { $0.id == Settings.model }) {
            add(Settings.model, #selector(pickModel), on: true, value: Settings.model, to: models)
        }
        models.addItem(.separator())
        add("Other…", #selector(otherModel), to: models)
        let modelItem = NSMenuItem(title: "Model", action: nil, keyEquivalent: "")
        modelItem.submenu = models
        menu.addItem(modelItem)

        let permissions = NSMenu()
        for permission in Permission.allCases {
            add(permission.title, #selector(askPermission), on: permission.granted, value: permission.rawValue, to: permissions)
        }
        let missing = Permission.allCases.filter { !$0.granted }.count
        let permissionItem = NSMenuItem(title: missing == 0 ? "Permissions" : "Permissions (\(missing) missing)",
                                        action: nil, keyEquivalent: "")
        permissionItem.submenu = permissions
        menu.addItem(permissionItem)
        menu.addItem(.separator())
        add("Quit Sewak", #selector(quit), to: menu)
    }

    @objc private func stop() { session.stop() }
    @objc private func toggleLive() { Settings.live.toggle() }
    @objc private func toggleSpeak() { Settings.speak.toggle() }
    @objc private func quit() { NSApp.terminate(nil) }

    @objc private func pickModel(_ sender: NSMenuItem) {
        if let id = sender.representedObject as? String { Settings.model = id }
    }

    @objc private func otherModel() {
        let alert = NSAlert(), field = NSTextField(frame: .init(x: 0, y: 0, width: 280, height: 24))
        alert.messageText = "Model"
        alert.informativeText = "For example ollama:qwen2.5vl:7b or claude-code:opus. Local models need Ollama running."
        field.stringValue = Settings.model
        alert.accessoryView = field
        alert.addButton(withTitle: "Use")
        alert.addButton(withTitle: "Cancel")
        NSApp.activate(ignoringOtherApps: true)
        let name = { field.stringValue.trimmingCharacters(in: .whitespaces) }
        if alert.runModal() == .alertFirstButtonReturn, !name().isEmpty { Settings.model = name() }
    }

    @objc private func askPermission(_ sender: NSMenuItem) {
        if let raw = sender.representedObject as? String { Permission(rawValue: raw)?.request() }
    }
}

/// macOS gives these to Sewak.app, and the brain it starts uses them too.
enum Permission: String, CaseIterable {
    case screen, accessibility, input

    var title: String {
        switch self {
        case .screen: "Screen Recording: see the screen"
        case .accessibility: "Accessibility: click and type"
        case .input: "Input Monitoring: Esc twice, pause when you touch"
        }
    }

    var granted: Bool {
        switch self {
        case .screen: CGPreflightScreenCaptureAccess()
        case .accessibility: AXIsProcessTrusted()
        case .input: CGPreflightListenEventAccess()
        }
    }

    func request() {
        switch self {
        case .screen: _ = CGRequestScreenCaptureAccess()
        case .accessibility: _ = AXIsProcessTrustedWithOptions(["AXTrustedCheckOptionPrompt": true] as CFDictionary)
        case .input: _ = CGRequestListenEventAccess()
        }
        let pane = ["screen": "Privacy_ScreenCapture", "accessibility": "Privacy_Accessibility", "input": "Privacy_ListenEvent"]
        if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?\(pane[rawValue]!)") {
            NSWorkspace.shared.open(url)
        }
    }
}

/// ⌃⌥Space anywhere. Carbon hot keys need no permission.
@MainActor
enum HotKey {
    private static var action: (() -> Void)?

    static func register(_ action: @escaping () -> Void) {
        self.action = action
        var event = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
        InstallEventHandler(GetApplicationEventTarget(), { _, _, _ in
            MainActor.assumeIsolated { HotKey.action?() }
            return noErr
        }, 1, &event, nil, nil)
        var key: EventHotKeyRef?
        RegisterEventHotKey(UInt32(kVK_Space), UInt32(controlKey | optionKey),
                            EventHotKeyID(signature: 0x5345_574B, id: 1), GetApplicationEventTarget(), 0, &key)
    }
}

signal(SIGPIPE, SIG_IGN)  // a brain that went away must not take the app with it
MainActor.assumeIsolated {
    let app = NSApplication.shared
    let delegate = AppDelegate()
    app.delegate = delegate  // weak: run() below keeps `delegate` alive until the app quits
    app.setActivationPolicy(.accessory)
    withExtendedLifetime(delegate) { app.run() }
}
