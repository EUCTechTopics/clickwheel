import SwiftUI

@main
struct ClickwheelApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var delegate
    @State private var state = AppState()

    var body: some Scene {
        Window("Clickwheel", id: "main") {
            MainView()
                .environment(state)
                .frame(minWidth: 860, minHeight: 600)
                .task { await Snapshotter.runIfRequested(state) }
        }
        .windowToolbarStyle(.unified)
        .defaultSize(width: 940, height: 680)
        .commands {
            CommandGroup(after: .appInfo) {
                Button("Use Development Scripts…") { state.chooseRepo() }
                if state.usingDevelopmentScripts {
                    Button("Use the App's Own Scripts") { state.useBundledScripts() }
                }
            }
            CommandGroup(after: .toolbar) {
                Button("Look for iPods Again") { Task { await state.scan(quiet: false) } }
                    .keyboardShortcut("r")
            }
            CommandGroup(after: .windowList) {
                OpenDetailsButton()
            }
            CommandGroup(replacing: .help) {
                OpenDetailsButton(title: "If Something Goes Wrong…", shortcut: false)
                Button("Copy Diagnostics") { state.copyDiagnostics() }
                Link("Report a Problem…", destination: AppState.issuesURL)
                Divider()
                if let notices = Bundle.main.url(forResource: "THIRD_PARTY_NOTICES", withExtension: "txt") {
                    Button("Acknowledgements") { NSWorkspace.shared.open(notices) }
                }
            }
        }
        Window("Clickwheel Details", id: "details") {
            DetailsView()
                .environment(state)
        }
        .defaultSize(width: 720, height: 680)
    }
}

private struct OpenDetailsButton: View {
    @Environment(\.openWindow) private var openWindow
    var title = "Details & Log"
    var shortcut = true
    var body: some View {
        if shortcut {
            Button(title) { openWindow(id: "details") }.keyboardShortcut("i")
        } else {
            Button(title) { openWindow(id: "details") }
        }
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    func applicationDidFinishLaunching(_ notification: Notification) {
        // Launched from `swift run` there's no bundle: still behave as a regular app.
        NSApp.setActivationPolicy(.regular)
        if let a = ProcessInfo.processInfo.environment["CLICKWHEEL_APPEARANCE"] {
            NSApp.appearance = NSAppearance(named: a == "light" ? .aqua : .darkAqua)
        }
        NSApp.activate(ignoringOtherApps: true)
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}

/// Developer aid: `CLICKWHEEL_SNAPSHOT=/some/dir open Clickwheel.app` renders every page of the
/// main window to PNGs in that directory and quits. Used to review the UI without screen recording.
@MainActor
enum Snapshotter {
    static func runIfRequested(_ state: AppState) async {
        guard let dir = ProcessInfo.processInfo.environment["CLICKWHEEL_SNAPSHOT"] else { return }
        if let n = ProcessInfo.processInfo.environment["CLICKWHEEL_FRAMES"].flatMap(Int.init) {
            // Record the first moments after launch as numbered frames (to debug launch-time motion).
            for i in 0..<n {
                if let win = NSApp.windows.first(where: { $0.isVisible }), let view = win.contentView?.superview,
                   let rep = view.bitmapImageRepForCachingDisplay(in: view.bounds) {
                    view.cacheDisplay(in: view.bounds, to: rep)
                    try? rep.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: dir).appendingPathComponent(String(format: "frame%02d.png", i)))
                }
                try? await Task.sleep(for: .milliseconds(150))
            }
            NSApp.terminate(nil)
            return
        }
        try? await Task.sleep(for: .seconds(3))
        func shot(_ name: String, sheet: Bool = false) {
            guard let main = NSApp.windows.first(where: { $0.isVisible && $0.sheetParent == nil }) else { return }
            let win = sheet ? (main.attachedSheet ?? main) : main
            if ProcessInfo.processInfo.environment["CLICKWHEEL_SCREENCAPTURE"] != nil {
                // A real capture of the window on screen (corners, shadow, active controls). Needs
                // Screen Recording permission for whatever launched the app (e.g. Terminal).
                let p = Process()
                p.executableURL = URL(fileURLWithPath: "/usr/sbin/screencapture")
                p.arguments = ["-x", "-l\(win.windowNumber)", URL(fileURLWithPath: dir).appendingPathComponent("\(name).png").path]
                try? p.run(); p.waitUntilExit()
                return
            }
            guard let view = win.contentView?.superview, let rep = view.bitmapImageRepForCachingDisplay(in: view.bounds) else { return }
            view.cacheDisplay(in: view.bounds, to: rep)
            try? rep.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: dir).appendingPathComponent("\(name).png"))
        }
        if ProcessInfo.processInfo.environment["CLICKWHEEL_DEMO"] != nil {
            state.demoPatches = ["labels": "applied", "composers": "applied", "producers": "applied"]
            state.selected = [.labels, .composers, .producers]
            try? await Task.sleep(for: .seconds(1))
        }
        shot("main")
        let demoName = state.device?.volumeName
        if ProcessInfo.processInfo.environment["CLICKWHEEL_DEMO"] != nil {
            // the redaction case from a real report: an iPod simply named "iPod"
            state.device?.volumeName = "iPod"
            state.info("found iPod on /dev/disk4: mounted at /Volumes/iPod; Volume iPod on disk4s3 unmounted; serial DEMO0000")
        }
        try? state.diagnostics().write(to: URL(fileURLWithPath: dir).appendingPathComponent("diagnostics.txt"), atomically: true, encoding: .utf8)
        // The guide shown before the first Apply, rendered on its own.
        let guide = ImageRenderer(content: RecoveryGuideSheet(model: state.model) { _ in }.background(Color(nsColor: .windowBackgroundColor)))
        guide.scale = 2
        if let img = guide.nsImage, let tiff = img.tiffRepresentation, let rep = NSBitmapImageRep(data: tiff) {
            try? rep.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: dir).appendingPathComponent("guide.png"))
        }
        guard ProcessInfo.processInfo.environment["CLICKWHEEL_DEMO"] != nil else { NSApp.terminate(nil); return }
        state.device?.volumeName = demoName ?? "Demo's iPod"   // the screenshots show the demo iPod's own name
        // a little taller, so the list fits with every switch on (and the extra picture row)
        let mainWindow = NSApp.windows.first(where: { $0.isVisible && $0.sheetParent == nil })
        let savedFrame = mainWindow?.frame      // put back before quitting: macOS remembers the size
        if let w = mainWindow, let saved = savedFrame {
            w.setContentSize(NSSize(width: 940, height: 730))
            w.setFrameTopLeftPoint(NSPoint(x: saved.minX, y: saved.maxY))
        }
        // a stock iPod, nothing chosen yet (the README's first screenshot)
        state.demoPatches = Dictionary(uniqueKeysWithValues: PatchID.allCases.map { ($0.rawValue, "original") })
        state.selected = []
        state.schedulePlan()
        try? await Task.sleep(for: .seconds(1.5))
        shot("off")
        state.selected = [.labels, .composers]
        state.schedulePlan()
        try? await Task.sleep(for: .seconds(1.5))
        shot("changed")
        // every switch on; the "Do not disconnect" switch needs a 100×100 BMP (CLICKWHEEL_DEMO_DND)
        state.selected = Set(PatchID.allCases.filter { $0.available(on: state.model) })
        if let dnd = ProcessInfo.processInfo.environment["CLICKWHEEL_DEMO_DND"] {
            state.customPictures[.dnd] = URL(fileURLWithPath: dnd)
        } else {
            state.selected.remove(.dnd)
        }
        state.schedulePlan()
        try? await Task.sleep(for: .seconds(2))
        shot("all")
        state.stages = [.prepare, .install, .verify]
        state.stage = .install
        state.progress = 0.62
        state.busy = "Writing to your iPod"
        try? await Task.sleep(for: .seconds(0.8))
        shot("working")
        state.stages = []; state.stage = nil; state.progress = nil; state.busy = nil
        state.demoPatches = Dictionary(uniqueKeysWithValues: PatchID.allCases.map { ($0.rawValue, state.selected.contains($0) ? "applied" : "original") })
        state.flashed = URL(fileURLWithPath: "/tmp/demo.bin")
        try? await Task.sleep(for: .seconds(1.2))
        shot("done")
        state.flashed = nil
        if let w = mainWindow, let saved = savedFrame { w.setFrame(saved, display: false) }
        NSApp.terminate(nil)
    }
}
