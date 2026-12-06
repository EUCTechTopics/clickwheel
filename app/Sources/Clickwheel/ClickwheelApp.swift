import SwiftUI

@main
struct ClickwheelApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var delegate
    @State private var state = AppState()
    @State private var updater = Updater()

    var body: some Scene {
        Window("Clickwheel", id: "main") {
            MainView()
                .environment(state)
                .environment(updater)
                .frame(minWidth: 860, minHeight: 600)
                .task { await Snapshotter.runIfRequested(state) }
                .task { updater.isBusy = { [state] in state.working } }
        }
        .windowToolbarStyle(.unified)
        .defaultSize(width: 940, height: 680)
        .commands {
            CommandGroup(after: .appInfo) {
                Button("Check for Updates…") { updater.checkForUpdates() }
                    .disabled(!updater.canCheck)
            }
            CommandGroup(replacing: .newItem) {
                Button("Open Firmware File…") { openFirmwareFile(state) }
                    .keyboardShortcut("o")
                Button("Close Firmware File") { state.closeFirmwareFile() }
                    .disabled(state.firmwareFile == nil)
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
                OpenWindowButton(title: "Back Up an iPod on Another Mac…", id: "backup-help")
                Button("Copy Diagnostics") { state.copyDiagnostics() }
                Link("Report a Problem…", destination: AppState.issuesURL)
                Divider()
                if let notices = Bundle.main.url(forResource: "THIRD_PARTY_NOTICES", withExtension: "txt") {
                    Button("Acknowledgements") { NSWorkspace.shared.open(notices) }
                }
            }
        }
        Settings {
            MixSettings().environment(state).environment(updater)
        }
        Window("Back Up an iPod on Another Mac", id: "backup-help") {
            BackupHelpView()
        }
        .windowResizability(.contentSize)
        Window("Clickwheel Details", id: "details") {
            DetailsView()
                .environment(state)
        }
        .defaultSize(width: 720, height: 680)
    }
}

/// File ▸ Open Firmware File…: a firmware partition read on another Mac.
@MainActor private func openFirmwareFile(_ state: AppState) {
    let panel = NSOpenPanel()
    panel.title = "Open Firmware File"
    panel.message = "The firmware partition of an iPod, read on the Mac it connects to (Help ▸ Back Up an iPod on Another Mac…)."
    panel.allowsMultipleSelection = false
    panel.canChooseDirectories = false
    guard panel.runModal() == .OK, let url = panel.url else { return }
    Task { await state.openFirmwareFile(url) }
}

private struct OpenWindowButton: View {
    @Environment(\.openWindow) private var openWindow
    var title: String
    var id: String
    var body: some View { Button(title) { openWindow(id: id) } }
}

/// Help ▸ Back Up an iPod on Another Mac…: the read-only commands for the Mac the iPod connects to.
private struct BackupHelpView: View {
    private let find = "diskutil list"
    private let read = #"sudo dd if=/dev/rdisk3s2 of="$HOME/Desktop/ipod-firmware.bin" bs=1m"#
    private let check1 = "sudo dd if=/dev/rdisk3s2 bs=1m | shasum -a 256"
    private let check2 = #"shasum -a 256 "$HOME/Desktop/ipod-firmware.bin""#

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("For an iPod that doesn't connect to this Mac (an older Mac, FireWire): read its firmware there, change it here, put it back there.")
                .fixedSize(horizontal: false, vertical: true)
            step(1, "Connect the iPod to that Mac and find its firmware partition (type Apple_MDFW, usually the second one, e.g. disk3s2):", find)
            step(2, "Read it to a file (only reads; use your partition in place of disk3s2):", read)
            step(3, "Read it again and compare: both codes must be the same.", check1 + "\n" + check2)
            Text("4. Copy ipod-firmware.bin to this Mac and open it with File ▸ Open Firmware File…. Choose your changes and click Save for Another Mac…: you get a folder with write.sh and restore.sh to run on that Mac.")
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(22)
        .frame(width: 560)
    }

    private func step(_ n: Int, _ text: String, _ command: String) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("\(n). \(text)").fixedSize(horizontal: false, vertical: true)
            HStack(alignment: .top) {
                Text(command).font(.system(.callout, design: .monospaced)).textSelection(.enabled)
                    .padding(8).frame(maxWidth: .infinity, alignment: .leading)
                    .background(.quaternary.opacity(0.5), in: RoundedRectangle(cornerRadius: 6))
                Button("Copy") {
                    NSPasteboard.general.clearContents()
                    NSPasteboard.general.setString(command, forType: .string)
                }
                .controlSize(.small)
            }
        }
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
        if let dir = ProcessInfo.processInfo.environment["CLICKWHEEL_STILLS"] { stills(to: URL(fileURLWithPath: dir)); NSApp.terminate(nil); return }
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
            for pair in (ProcessInfo.processInfo.environment["CLICKWHEEL_DEMO_NAMES"] ?? "").split(separator: ",") {
                let kv = pair.split(separator: "=", maxSplits: 1).map(String.init)
                if kv.count == 2, let p = PatchID(rawValue: kv[0]) { state.demoNames[p] = kv[1] }
            }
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
            w.setContentSize(NSSize(width: 940, height: Double(ProcessInfo.processInfo.environment["CLICKWHEEL_SNAPSHOT_HEIGHT"] ?? "") ?? 730))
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
        if state.selected.contains(.albums) { state.selected.remove(.composers) }   // these two exclude each other
        if let dnd = ProcessInfo.processInfo.environment["CLICKWHEEL_DEMO_DND"] {
            state.customPictures[.dnd] = URL(fileURLWithPath: dnd)
            state.ownPicture.insert(.dnd)
        }                                     // (without it: Clickwheel's own picture)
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

    /// Developer aid: `CLICKWHEEL_STILLS=/some/dir` renders single screens of the iPod preview as PNGs
    /// with a transparent background (for posts and the website), then quits. The music comes from
    /// `CLICKWHEEL_STILLS_LIBRARY` (the JSON of `scripts/library.py --json`), else the examples.
    static func stills(to dir: URL) {
        let env = ProcessInfo.processInfo.environment
        let lib = env["CLICKWHEEL_STILLS_LIBRARY"].flatMap { try? Data(contentsOf: URL(fileURLWithPath: $0)) }
            .flatMap { try? JSONDecoder().decode(LibraryReport.self, from: $0) }
        let genres = lib?.genres, songs = lib?.songs
        let mixes = env["CLICKWHEEL_STILLS_MIXSCAN"].flatMap { try? Data(contentsOf: URL(fileURLWithPath: $0)) }   // mixes.py scan --json
            .flatMap { try? JSONDecoder().decode(AppState.MixScan.self, from: $0) }?.series
        let labels = IPodPreview.sorted((genres ?? []).map(\.name))
        func label(_ name: String) -> Int { (labels.firstIndex(of: name) ?? 0) + 1 }
        let order = ["playlists", "podcasts", "artists", "composers", "albums", "genres", "compilations", "songs", "radio", "audiobooks"]
        typealias N = IPodPreview.Node
        let afterlife = env["CLICKWHEEL_STILLS_LABEL"] ?? "Afterlife Records"
        let shots: [(String, Set<PatchID>, IPodPreview.Still)] = [
            ("1-artists-collabs", [], .init(path: [.root, .music, .people(composers: false)], select: [2: env["CLICKWHEEL_STILLS_ARTIST_COLLAB"] ?? ""])),
            ("2-producers", [.labels, .producers, .musicorder], .init(path: [.root, .music, .people(composers: true)], select: [2: env["CLICKWHEEL_STILLS_ARTIST"] ?? ""])),
            ("3-music-menu", [.labels, .producers, .musicorder], .init(path: [.root, .music], select: [1: "Labels"])),
            ("6-mixes-menu", [.labels, .producers, .musicorder, .mixes], .init(path: [.root, .music], select: [1: env["CLICKWHEEL_STILLS_MIXES"] ?? "Mixes"])),
            ("6b-mixes-series", [.labels, .producers, .musicorder, .mixes], .init(path: [.root, .music, .mixies])),
            ("6c-mixes-episodes", [.labels, .producers, .musicorder, .mixes], .init(path: [.root, .music, .mixies, .mixSeries(0)])),
            ("3b-labels", [.labels, .producers, .albums, .catalog], .init(path: [.root, .music, .labels], select: [2: afterlife])),
            ("4-label-albums", [.labels, .producers, .albums, .catalog], .init(path: [.root, .music, .labels, .albums(label: label(afterlife), composers: false, person: 0)])),
            ("5-now-playing-menu", [.labels, .producers], .init(path: [.list(title: "Now Playing", items: ["Browse Album", "Browse Artist", "Browse Producer", "Browse Label", "Shuffle", "Repeat", "Sleep Timer", "Add to On-The-Go"])], select: [0: "Browse Label"])),
        ]
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        for (name, patches, still) in shots {
            let view = IPodPreview(model: .g5, patches: patches, patched: true, music: genres, songs: songs,
                                   mixiesName: patches.contains(.mixes) ? (env["CLICKWHEEL_STILLS_MIXES"] ?? "Mixes") : "Podcasts",
                                   musicOrder: patches.contains(.musicorder) ? order : AppState.musicRowIDs, mixies: mixes, still: still)
                .padding(.vertical, 30)                        // room for the shadow
                .frame(width: Double(env["CLICKWHEEL_STILLS_WIDTH"] ?? "") ?? 800)   // wide (2:1), so posts show it smaller
            let r = ImageRenderer(content: view)
            r.scale = 3
            r.isOpaque = false
            guard let cg = r.cgImage else { continue }
            let rep = NSBitmapImageRep(cgImage: cg)
            try? rep.representation(using: .png, properties: [:])?.write(to: dir.appendingPathComponent(name + ".png"))
        }
    }
}
