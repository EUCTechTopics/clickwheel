import Foundation
import Observation
import AppKit
import SwiftUI
import CryptoKit

/// What the main window shows. Derived from the app state, never set directly.
enum Phase: Equatable {
    case searching, connect
    case unsupported(String)
    /// Several iPods Clickwheel can change are connected and none is chosen yet.
    case choose
    case ready
}

struct LogLine: Identifiable {
    enum Kind { case cmd, out, ok, err, info }
    let id = UUID()
    let time = Date()
    let kind: Kind
    let text: String
}

@MainActor
@Observable
final class AppState {
    var repo: URL?
    var device: Device?
    var cachedSysInfo: [String: [String: String]] = [:]   // per session, survives the unmount done by the scripts
    var log: [LogLine] = []
    var busy: String?
    /// patch.py --check of the iPod's firmware as Clickwheel last read or wrote it (Library copy).
    var check: PatchReport?
    /// The switches. All off until Clickwheel knows what's on the iPod; then they follow the iPod.
    var selected: Set<PatchID> = []
    /// Picture files chosen for picture changes (e.g. the "Do not disconnect" picture), not yet on the iPod.
    var customPictures: [PatchID: URL] = [:]
    /// Changes switched on with your own picture (Option-click), as opposed to their normal effect.
    var ownPicture: Set<PatchID> = []
    /// Easter egg (Command-click on the boot logo switch): Apple's logo mirrored left-right, not yet on the iPod.
    var mirrored: Set<PatchID> = []
    /// A new picture (a chosen file or the mirror) waits to be written.
    func newPicture(_ p: PatchID) -> Bool { customPictures[p] != nil || mirrored.contains(p) }
    var plan: PatchReport?
    /// The boot logo and DnD picture as they will be after Apply (from the plan), for the preview.
    var previewPictures: [PatchID: NSImage] = [:]
    var previewMode: PreviewMode = .menus
    /// The iPod's own music (read-only from its iTunesDB), so the preview shows the user's labels.
    var music: [LibraryReport.Genre]?
    var songs: [LibraryReport.Song]?
    private var musicFrom: String?
    var built: PatchReport?
    /// The image just written and verified; nil again once the user changes a switch.
    var flashed: URL?
    var alert: AlertInfo?

    /// An iPod Clickwheel can't change: set up for Windows (no Apple_MDFW firmware partition), or a
    /// Mac-formatted one without one. Found by its iPod_Control folder; shown so the user isn't told
    /// to "connect an iPod" while one is connected.
    struct OtherIPod: Equatable {
        var disk: String
        var volumeName: String?
        var windows: Bool
    }
    var otherIPods: [OtherIPod] = []
    /// Mac-formatted iPods found (Clickwheel only works when exactly one iPod is connected).
    var macIPodCount = 0
    /// Every connected iPod Clickwheel can change (Mac-formatted, with a firmware partition).
    var connectedIPods: [Device] = []
    /// The iPod chosen when several are connected (its identity, else its disk); Clickwheel works on
    /// that one only, and doesn't switch while it's reading or writing.
    var chosenIPod: String?
    static func choiceKey(_ d: Device) -> String { d.identity ?? d.disk }
    /// iPods (by disk) that Finder is syncing now: its lock file iPod_Control/iTunes/iTunesLock exists.
    var syncingDisks: Set<String> = []
    /// Finder is syncing this iPod: Clickwheel doesn't read it, Apply (which unmounts it) and Mixes (which
    /// write its music database) wait until the sync is done.
    var deviceSyncing: Bool { device.map { syncingDisks.contains($0.disk) } ?? false }
    private var saidSyncing: String?

    /// Finder's sync lock on a mounted iPod, off the main thread.
    nonisolated static func finderSyncing(_ mount: String) async -> Bool {
        await Task.detached(priority: .userInitiated) {
            FileManager.default.fileExists(atPath: mount + "/iPod_Control/iTunes/iTunesLock")
        }.value
    }

    /// Use this iPod (when several are connected). Not while Clickwheel is busy with the current one.
    func choose(_ d: Device) {
        guard !working else { return }
        chosenIPod = Self.choiceKey(d)
        Task { await scan(quiet: true) }
    }

    struct AlertInfo: Identifiable {
        let id = UUID()
        let title: String
        let message: String
        var critical = false
        /// Offer a button to System Settings ▸ Privacy & Security ▸ Full Disk Access.
        var fullDiskAccess = false
    }

    static func openFullDiskAccessSettings() {
        NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles")!)
    }

    private var timer: Timer?

    /// 0.9.0 used the bundle identifier io.github.clickwheel; carry its settings over once.
    private static func migratePreferences() {
        let d = UserDefaults.standard
        guard !d.bool(forKey: "migratedOldPreferences"), let old = UserDefaults(suiteName: "io.github.clickwheel") else { return }
        for key in ["recoveryGuideSeen"] where d.object(forKey: key) == nil {
            if let v = old.object(forKey: key) { d.set(v, forKey: key) }
        }
        d.set(true, forKey: "migratedOldPreferences")
    }

    init() {
        Self.migratePreferences()
        UserDefaults.standard.removeObject(forKey: "repoPath")   // from the removed "Use Development Scripts…"
        repo = Self.locateRepo()
        if let repo { info("scripts: \(repo.path), python: \(Self.python)") }
        else { err("Clickwheel's scripts are missing from the app; please download it again") }
        if let other = ProcessInfo.processInfo.environment["CLICKWHEEL_DEMO_OTHER"] {
            // Developer aid for UI review: windows | several, no device access at all.
            info("demo mode: \(other)")
            otherIPods = [OtherIPod(disk: "disk5", volumeName: "Demo's iPod", windows: other == "windows")]
            if other == "several" { otherIPods.append(OtherIPod(disk: "disk6", volumeName: "Another iPod", windows: true)) }
            scannedOnce = true
            return
        }
        if let demo = ProcessInfo.processInfo.environment["CLICKWHEEL_DEMO"] {
            // Developer aid for UI review: a simulated iPod photo, no device access at all. The folder
            // stands in for the Library folder and holds ipod.bin.
            info("demo mode: simulated iPod, firmware folder \(demo)")
            demoLibrary = URL(fileURLWithPath: demo)
            // CLICKWHEEL_DEMO_SCREEN=Startup|Connected opens that preview screen (for screenshots)
            if let m = ProcessInfo.processInfo.environment["CLICKWHEEL_DEMO_SCREEN"].flatMap(PreviewMode.init(rawValue:)) { previewMode = m }
            // CLICKWHEEL_DEMO_MODEL=5g simulates an iPod Video instead (its ipod.bin must be a 5G copy)
            if ProcessInfo.processInfo.environment["CLICKWHEEL_DEMO_MODEL"] == "5g" {
                device = Device(disk: "disk4", partition: "disk4s2", partitionSize: 67_108_864, volumeName: "Demo's iPod", mountPoint: "/Volumes/iPod",
                                sysInfo: [:], capacity: 128_035_676_160)
            } else {
            device = Device(disk: "disk4", partition: "disk4s2", partitionSize: 33_554_432, volumeName: "Demo's iPod", mountPoint: "/Volumes/iPod",
                            sysInfo: ["BoardHwName": "iPod P98", "ModelNumStr": "MA079", "pszSerialNumber": "DEMO0000",
                                      "buildID": "0x04218000 (4.2.1)", "visibleBuildID": "0x01218000 (1.2.1)"],
                            capacity: 60_011_642_880)
            }
            scannedOnce = true
            Task { await refreshFiles() }
            return
        }
        if let f = ProcessInfo.processInfo.environment["CLICKWHEEL_OPEN_FILE"] {
            // Developer aid (UI review): open this firmware file at launch, as File ▸ Open Firmware File… does.
            Task { await openFirmwareFile(URL(fileURLWithPath: f)) }
        }
        timer = Timer.scheduledTimer(withTimeInterval: 3, repeats: true) { [weak self] _ in
            Task { @MainActor in await self?.scan(quiet: true) }
        }
        Task { await scan(quiet: false) }
    }

    // MARK: repo

    /// Where the scripts come from: the copy inside the app (Contents/Resources/scripts).
    static func locateRepo() -> URL? {
        let fm = FileManager.default
        func isRepo(_ u: URL) -> Bool { fm.fileExists(atPath: u.appendingPathComponent("scripts/patch.py").path) }
        if let res = Bundle.main.resourceURL, isRepo(res) { return res }
        // `swift run` during development: the repository the package sits in.
        let cwd = URL(fileURLWithPath: fm.currentDirectoryPath)
        for c in [cwd, cwd.deletingLastPathComponent()] where isRepo(c) { return c }
        return nil
    }

    /// The Python that runs the scripts: the one inside the app (Contents/Resources/python), so the
    /// user needs no developer tools; Apple's /usr/bin/python3 only for a development build without it.
    static let python: String = {
        if let res = Bundle.main.resourceURL {
            let p = res.appendingPathComponent("python/bin/python3").path
            if FileManager.default.isExecutableFile(atPath: p) { return p }
        }
        return "/usr/bin/python3"
    }()

    var model: IPodModel? { device?.model }
    /// The changes offered for the connected iPod.
    /// (The Mixes rename stays listed while it's on the iPod, so turning Mixes off can undo it with Apply.)
    var patchIDs: [PatchID] {
        // (and only what patch.py has for this firmware: e.g. the 1st generation has just Labels and Producers)
        PatchID.displayOrder.filter { $0.available(on: model) && ($0 != .mixes || mixesEnabled || nameOnIPod(.mixes) != nil)
            && (check?.patches == nil || check?.patches?[$0.rawValue] != nil) }
    }

    // MARK: log

    /// Everything in the console is also appended to ~/Library/Logs/Clickwheel.log.
    static let logFile: URL = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs/Clickwheel.log")

    private func append(_ l: LogLine) {
        log.append(l)
        let tag: String = switch l.kind { case .cmd: "$"; case .ok: "+"; case .err: "!"; case .info: "."; case .out: " " }
        let line = "\(ISO8601DateFormatter().string(from: l.time)) \(tag) \(l.text)\n"
        if let h = try? FileHandle(forWritingTo: Self.logFile) {
            h.seekToEndOfFile(); h.write(Data(line.utf8)); try? h.close()
        } else {
            try? line.write(to: Self.logFile, atomically: true, encoding: .utf8)
        }
    }

    func info(_ s: String) { append(LogLine(kind: .info, text: s)) }
    func err(_ s: String) { append(LogLine(kind: .err, text: s)) }
    func ok(_ s: String) { append(LogLine(kind: .ok, text: s)) }
    func cmd(_ s: String) { append(LogLine(kind: .cmd, text: s)) }
    func out(_ s: String) {
        for l in s.split(separator: "\n", omittingEmptySubsequences: true) {
            let t = String(l)
            let kind: LogLine.Kind = t.hasPrefix("OK") ? .ok
                : (t.hasPrefix("ABORT") || t.hasPrefix("ERROR") || t.contains("MISMATCH") || t.contains("FAILED") || t.contains("execution error")) ? .err : .out
            append(LogLine(kind: kind, text: t))
        }
    }

    // MARK: device detection (read-only: diskutil and SysInfo)

    private var scanning = false
    /// False until the first diskutil scan has finished (so the UI doesn't flash "no iPod").
    var scannedOnce = false
    private var lastIdentity: String?
    private var lastModel: IPodModel?

    /// Reads SysInfo off the main thread: the first read of a removable volume can wait on a
    /// macOS privacy prompt, and the UI must not hang meanwhile.
    nonisolated static func readSysInfo(_ mount: String) async -> [String: String] {
        await Task.detached(priority: .userInitiated) {
            var sys: [String: String] = [:]
            guard let text = try? String(contentsOfFile: mount + "/iPod_Control/Device/SysInfo", encoding: .utf8) else { return sys }
            for line in text.split(separator: "\n") {
                let kv = line.split(separator: ":", maxSplits: 1)
                if kv.count == 2 { sys[String(kv[0]).trimmingCharacters(in: .whitespaces)] = String(kv[1]).trimmingCharacters(in: .whitespaces) }
            }
            return sys
        }.value
    }

    struct USBInfo: Equatable { var product: Int?; var serial: String? }
    /// USB product ID (same lookup as scripts/usb_product.py) and USB serial number of the iPod behind
    /// a disk, off the main thread.
    nonisolated static func usbInfo(disk: String) async -> USBInfo? {
        await Task.detached(priority: .userInitiated) {
            let r = await Runner.run("/usr/sbin/ioreg", ["-a", "-r", "-c", "IOUSBHostDevice", "-l"])
            guard r.ok, let roots = try? PropertyListSerialization.propertyList(from: Data(r.stdout.utf8), format: nil) as? [[String: Any]]
            else { return nil }
            func holds(_ n: [String: Any]) -> Bool {
                if n["BSD Name"] as? String == disk { return true }
                return ((n["IORegistryEntryChildren"] as? [[String: Any]]) ?? []).contains(where: holds)
            }
            // The deepest Apple USB device that holds the disk, not a hub: an iPod is often behind an Apple
            // hub or USB-C adapter, which hold the disk too (as scripts/usb_product.py).
            var best: [String: Any]?
            func walk(_ n: [String: Any]) {
                guard holds(n) else { return }
                if ((n["IOObjectClass"] as? String) ?? "IOUSBHostDevice") == "IOUSBHostDevice",
                   (n["idVendor"] as? Int) == 1452, (n["bDeviceClass"] as? Int) != 9, n["idProduct"] != nil { best = n }
                for c in (n["IORegistryEntryChildren"] as? [[String: Any]]) ?? [] { walk(c) }
            }
            roots.forEach(walk)
            guard let dev = best else { return nil }
            let serial = (dev["USB Serial Number"] as? String) ?? (dev["kUSBSerialNumberString"] as? String)
            return USBInfo(product: dev["idProduct"] as? Int, serial: serial)
        }.value
    }
    private var usbProducts: [String: USBInfo] = [:]

    func scan(quiet: Bool) async {
        guard !scanning, firmwareFile == nil else { return }     // (paused while a firmware file is open)
        scanning = true
        defer { scanning = false }
        let r = await Runner.run("/usr/sbin/diskutil", ["list", "-plist", "external"])
        guard r.ok, let plist = try? PropertyListSerialization.propertyList(from: Data(r.stdout.utf8), format: nil) as? [String: Any],
              let disks = plist["AllDisksAndPartitions"] as? [[String: Any]] else {
            if !quiet { err("diskutil list failed: \(r.stderr)") }
            return
        }
        defer { scannedOnce = true }
        var found: [Device] = []
        var others: [OtherIPod] = []
        for d in disks {
            guard let disk = d["DeviceIdentifier"] as? String, let parts = d["Partitions"] as? [[String: Any]] else { continue }
            guard let fw = parts.first(where: { ($0["Content"] as? String) == "Apple_MDFW" }),
                  let fwID = fw["DeviceIdentifier"] as? String else {
                // Not one Clickwheel can change; still an iPod if a volume on it has iPod_Control.
                for p in parts {
                    guard let mp = p["MountPoint"] as? String, await Self.hasIPodControl(mp) else { continue }
                    let fat = ((d["Content"] as? String) == "FDisk_partition_scheme")
                        || parts.contains { (($0["Content"] as? String) ?? "").contains("FAT") }
                    others.append(OtherIPod(disk: disk, volumeName: p["VolumeName"] as? String, windows: fat))
                    break
                }
                continue
            }
            let size = (fw["Size"] as? Int) ?? 0
            let data = parts.first(where: { ($0["Content"] as? String) == "Apple_HFS" })
            let mount = data?["MountPoint"] as? String
            var sys: [String: String] = [:]
            if let mount { sys = await Self.readSysInfo(mount) }
            // Unmounted by a script: reuse what we read before. Keyed by partition, its size and the disk's
            // size, because macOS reuses disk names when iPods are swapped (a 5G often has no SysInfo
            // of its own, and must not inherit the 4G's that was on the same disk name).
            let sysKey = "\(fwID)|\(size)|\((d["Size"] as? Int) ?? 0)"
            if sys.isEmpty, let c = cachedSysInfo[sysKey] { sys = c }
            // cached per disk and size (macOS reuses disk names when iPods are swapped)
            let usbKey = "\(disk)|\((d["Size"] as? Int) ?? 0)"
            if usbProducts[usbKey] == nil, let p = await Self.usbInfo(disk: disk) { usbProducts[usbKey] = p }
            found.append(Device(disk: disk, partition: fwID, partitionSize: size, volumeName: data?["VolumeName"] as? String,
                                mountPoint: mount, sysInfo: sys, capacity: d["Size"] as? Int,
                                usbProduct: usbProducts[usbKey]?.product, usbSerial: usbProducts[usbKey]?.serial))
        }
        let present = Set(disks.map { "\(($0["DeviceIdentifier"] as? String) ?? "")|\(($0["Size"] as? Int) ?? 0)" })
        usbProducts = usbProducts.filter { present.contains($0.key) }
        if others != otherIPods {
            for o in others where !otherIPods.contains(o) {
                info("found an iPod Clickwheel can't change on /dev/\(o.disk): " + (o.windows ? "set up for Windows" : "no Apple_MDFW firmware partition"))
            }
            otherIPods = others
        }
        macIPodCount = found.count
        connectedIPods = found
        var syncing: Set<String> = []
        for d in found { if let mp = d.mountPoint, await Self.finderSyncing(mp) { syncing.insert(d.disk) } }
        if syncing != syncingDisks { syncingDisks = syncing }
        // One iPod: that one. Several: the chosen one, and never another while Clickwheel works on one.
        let dev: Device?
        if found.count <= 1 {
            dev = found.first
        } else if working, let cur = device, let same = found.first(where: { $0.partition == cur.partition && $0.disk == cur.disk }) {
            dev = same
        } else {
            dev = found.first { chosenIPod != nil && Self.choiceKey($0) == chosenIPod }
        }
        if let dev, !dev.sysInfo.isEmpty { cachedSysInfo["\(dev.partition)|\(dev.partitionSize)|\(dev.capacity ?? 0)"] = dev.sysInfo }
        if dev != device {
            if let dev {
                info("found iPod on /dev/\(dev.disk): firmware partition \(dev.partition), \(dev.partitionSize) bytes"
                     + (dev.board.map { ", \($0)" } ?? "") + (dev.visibleBuildID.map { ", fw \($0)" } ?? ""))
                if found.count > 1 { info("\(found.count) iPods connected: working on this one (\(dev.volumeName ?? dev.disk))") }
            } else if device != nil {
                info("iPod disconnected")
                flashed = nil
                authCache = nil
                cachedSysInfo = [:]     // the next iPod may get the same disk name; SysInfo is read again
            }
            // Keep the session across the disconnect/reconnect of a reboot; reset for a different iPod.
            let otherIPod = dev != nil && (dev?.identity != lastIdentity || dev?.model != lastModel)
            device = dev
            if let dev {
                // (lastModel: iPod Videos often have no serial in SysInfo; a model change is another iPod too)
                if otherIPod { authCache = nil; readOnConnect = false }   // (another iPod: read it too)
                if otherIPod && (lastIdentity != nil || lastModel != nil) { check = nil; plan = nil; built = nil; flashed = nil; customPictures = [:]; customNames = [:]; selectedExperiments = []; ownPicture = []; mirrored = []; npRowsChosen = nil; musicOrderChosen = nil; darkAccentChosen = nil
                    music = nil; songs = nil; musicFrom = nil }
                lastIdentity = dev.identity; lastModel = dev.model
                adoptSharedFolder(dev)
                await loadMusic()
            }
            await refreshFiles()
            if deviceState == nil && !working { selected = [] }
        }
        if device == nil { readOnConnect = false }
        readIfNewlyConnected()
    }

    // MARK: read on connect

    /// Set once this connection's automatic read has been started (or skipped); reset on disconnect.
    private var readOnConnect = false
    /// iPods (by Library folder) whose firmware Clickwheel read or wrote and verified since it opened.
    private var knownThisSession: Set<String> = []

    /// Read a newly connected iPod once it's recognised, so the switches show what's really on it.
    /// Skipped when Clickwheel already read or wrote this iPod in this session (e.g. it's back after
    /// being ejected to restart), and not repeated if the user cancels the password dialog.
    private func readIfNewlyConnected() {
        guard !readOnConnect, demoLibrary == nil, device != nil, phase == .ready, !working, let lib = library else { return }
        if deviceSyncing {                     // read it once Finder is done (the next scans look again)
            if saidSyncing != device?.disk { info("Finder is syncing this iPod: Clickwheel reads it when the sync is done") }
            saidSyncing = device?.disk
            return
        }
        readOnConnect = true
        if knownThisSession.contains(lib.path) { return }
        info("new iPod connected: reading its firmware to see what's on it")
        Task { await self.readDeviceState() }   // own task: device detection keeps running meanwhile
    }

    /// iPod_Control on a mounted volume, off the main thread (may wait on a macOS privacy prompt).
    nonisolated static func hasIPodControl(_ mount: String) async -> Bool {
        await Task.detached(priority: .userInitiated) {
            var dir: ObjCBool = false
            return FileManager.default.fileExists(atPath: mount + "/iPod_Control", isDirectory: &dir) && dir.boolValue
        }.value
    }

    /// Exactly one iPod is connected (a Mac-formatted one or one Clickwheel can't change).
    var oneIPod: Bool {
        device != nil ? macIPodCount <= 1 && otherIPods.isEmpty : otherIPods.count == 1
    }

    func eject() async {
        guard let disk = device?.disk ?? (otherIPods.count == 1 ? otherIPods[0].disk : nil) else { return }
        cmd("diskutil eject \(disk)")
        let r = await Runner.run("/usr/sbin/diskutil", ["eject", disk])
        out(r.combined)
        await scan(quiet: true)
    }

    // MARK: files (~/Library/Application Support/Clickwheel/<iPod>/)
    //
    // ipod.bin      the iPod's firmware as Clickwheel last read it or wrote and verified it
    // pending.bin   an image whose write didn't complete; the next Apply finishes it first
    // build-*.bin   the image being installed (becomes ipod.bin once it's verified on the iPod)

    private var demoLibrary: URL?

    // MARK: firmware files: an iPod that isn't connected to this Mac (changed on another one)
    //
    // File ▸ Open Firmware File… opens a firmware partition read on another Mac (an older macOS, FireWire).
    // It's copied as ipod.bin into its own folder (Files/<model>-<sha>), shown like a connected iPod of that
    // model, and Save for Another Mac… builds the new firmware and a folder with write.sh / restore.sh
    // (scripts/package.py) to put it on the iPod there. Looking for connected iPods pauses meanwhile.

    /// The firmware file that's open (nil: Clickwheel works with connected iPods).
    var firmwareFile: URL?
    private var fileLibrary: URL?
    private struct Detected: Decodable { let ok: Bool; let models: [String]?; let error: String? }

    func openFirmwareFile(_ url: URL) async {
        guard !working, let repo else { return }
        let r = await Runner.run(Self.python, ["-I", "-B", "scripts/patch.py", "--detect", "-i", url.path, "--json"], cwd: repo)
        guard let d = try? JSONDecoder().decode(Detected.self, from: Data(r.stdout.utf8)), d.ok,
              let key = d.models?.first, let m = IPodModel(rawValue: key), let data = try? Data(contentsOf: url) else {
            alert = AlertInfo(title: "Clickwheel doesn't know this file",
                              message: "It isn't the firmware of an iPod model Clickwheel knows, or it's damaged. Help ▸ Back Up an iPod on Another Mac… shows how to read one.")
            return
        }
        let sha = SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
        let folder = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("Clickwheel/Files/\(m.rawValue)-\(sha.prefix(12))")
        do {
            try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
            let bin = folder.appendingPathComponent("ipod.bin")
            remove(bin)
            try data.write(to: bin)
            try "file\n".write(to: bin.appendingPathExtension("how"), atomically: true, encoding: .utf8)
        } catch {
            alert = AlertInfo(title: "Couldn't open the file", message: error.localizedDescription)
            return
        }
        firmwareFile = url
        fileLibrary = folder
        check = nil; plan = nil; built = nil; flashed = nil
        customPictures = [:]; customNames = [:]; selectedExperiments = []; ownPicture = []; mirrored = []; npRowsChosen = nil; musicOrderChosen = nil; darkAccentChosen = nil
        device = Device(disk: "file", partition: "file", partitionSize: m.partitionSize,
                        volumeName: url.deletingPathExtension().lastPathComponent, mountPoint: nil, sysInfo: [:], forcedModel: m)
        scannedOnce = true
        info("opened the firmware file \(url.lastPathComponent): \(m.displayName)")
        await refreshFiles()
    }

    func closeFirmwareFile() {
        guard firmwareFile != nil, !working else { return }
        firmwareFile = nil
        fileLibrary = nil
        device = nil
        check = nil; plan = nil; built = nil
        Task { await scan(quiet: false) }
    }

    /// Builds the new firmware from the open file and writes a folder to put it on the iPod on another Mac.
    func saveForAnotherMac() async {
        guard let file = firmwareFile, let model, let c = current, let repo, !working else { return }
        busy = "Preparing the new software"
        let target = await build()
        busy = nil
        guard let target else { return }
        defer { remove(target) }
        let panel = NSSavePanel()
        panel.title = "Save for Another Mac"
        panel.message = "A folder with the new firmware, your backup, and the scripts to put it on the iPod."
        panel.nameFieldStringValue = "\(file.deletingPathExtension().lastPathComponent) for \(model.displayName)"
        panel.canCreateDirectories = true
        guard panel.runModal() == .OK, let out = panel.url else { return }
        let r = await script("package.py", ["--model", model.rawValue, "--backup", c.path, "--new", target.path, "-o", out.path, "--json"])
        struct Packaged: Decodable { let ok: Bool; let applied: String?; let error: String? }
        guard let p = try? JSONDecoder().decode(Packaged.self, from: Data(r.stdout.utf8)), p.ok else {
            let e = (try? JSONDecoder().decode(Packaged.self, from: Data(r.stdout.utf8)))?.error
            alert = AlertInfo(title: "Couldn't make the folder", message: e ?? r.combined.split(separator: "\n").last.map(String.init) ?? "")
            return
        }
        ok("made \(out.lastPathComponent): \(p.applied ?? "")")
        NSWorkspace.shared.activateFileViewerSelecting([out])
        alert = AlertInfo(title: "Ready for the other Mac",
                          message: "Copy the folder “\(out.lastPathComponent)” to the Mac the iPod connects to, and follow README.txt in it: find the firmware partition with diskutil list, then run  sudo ./write.sh disk3s2  (your partition). restore.sh puts your backup back.")
    }

    /// This iPod's folder in ~/Library/Application Support/Clickwheel (never the repository): its serial
    /// number; without one (often on an iPod Video) iPod-<model>-<FireWire GUID>, so two iPods of the same
    /// model never share a folder; iPod-<model> only when nothing identifies it.
    var library: URL? {
        if let demoLibrary { return demoLibrary }
        if let fileLibrary { return fileLibrary }
        guard let d = device, let m = d.model else { return nil }
        return Self.supportFolder.appendingPathComponent(Self.folderName(d, m))
    }
    static var supportFolder: URL {
        FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("Clickwheel")
    }
    static func folderName(_ d: Device, _ m: IPodModel) -> String {
        if let s = d.serial { return s }                       // (as before: existing folders keep their name)
        if let id = d.identity { return "iPod-\(m.rawValue)-\(id)" }
        return "iPod-\(m.rawValue)"
    }

    /// Until now iPods without a serial number shared iPod-<model>. When such an iPod gets its own folder,
    /// Apple's original pictures saved there (originals/: the same for every iPod of a model, checked by
    /// sha256 when used) are copied in. Nothing is moved or deleted; the firmware is read again anyway.
    private func adoptSharedFolder(_ d: Device) {
        guard demoLibrary == nil, fileLibrary == nil, d.serial == nil, d.identity != nil, let m = d.model, let lib = library else { return }
        let fm = FileManager.default
        let shared = Self.supportFolder.appendingPathComponent("iPod-\(m.rawValue)").appendingPathComponent("originals")
        let mine = lib.appendingPathComponent("originals")
        guard fm.fileExists(atPath: shared.path), !fm.fileExists(atPath: mine.path) else { return }
        do {
            try fm.createDirectory(at: lib, withIntermediateDirectories: true)
            try fm.copyItem(at: shared, to: mine)
            info("this iPod has its own folder now (\(lib.lastPathComponent)); copied Apple's original pictures from iPod-\(m.rawValue)")
        } catch {
            err("could not copy Apple's original pictures from iPod-\(m.rawValue): \(error)")
        }
    }
    var current: URL? { library?.appendingPathComponent("ipod.bin") }
    var pending: URL? { library?.appendingPathComponent("pending.bin") }
    var hasPending: Bool { pending.map { FileManager.default.fileExists(atPath: $0.path) } ?? false }
    /// When and how ipod.bin was made ("read" or "write"), kept next to it.
    var currentInfo: (source: String, date: Date)? {
        guard let c = current, let attrs = try? FileManager.default.attributesOfItem(atPath: c.path) else { return nil }
        let how = (try? String(contentsOf: c.appendingPathExtension("how"), encoding: .utf8))?.trimmingCharacters(in: .whitespacesAndNewlines)
        return (how ?? "read", attrs[.modificationDate] as? Date ?? .distantPast)
    }

    func refreshFiles() async {
        guard let c = current, FileManager.default.fileExists(atPath: c.path) else { check = nil; plan = nil; return }
        if check == nil || check?.input != c.path { await runCheck() }
    }

    private func remove(_ u: URL) {
        let fm = FileManager.default
        for p in [u, u.appendingPathExtension("sha256"), u.appendingPathExtension("how")] where fm.fileExists(atPath: p.path) {
            try? fm.setAttributes([.posixPermissions: 0o644], ofItemAtPath: p.path)
            try? fm.removeItem(at: p)
        }
    }

    /// Make `u` the new ipod.bin (after it was verified on the iPod).
    private func adopt(_ u: URL, how: String) {
        guard let c = current, u != c else { return }
        remove(c)
        let fm = FileManager.default
        try? fm.moveItem(at: u, to: c)
        if let sha = try? String(contentsOf: u.appendingPathExtension("sha256"), encoding: .utf8) {
            try? sha.replacingOccurrences(of: u.lastPathComponent, with: c.lastPathComponent)
                .write(to: c.appendingPathExtension("sha256"), atomically: true, encoding: .utf8)
            try? fm.removeItem(at: u.appendingPathExtension("sha256"))
        }
        try? (how + "\n").write(to: c.appendingPathExtension("how"), atomically: true, encoding: .utf8)
    }

    // MARK: the iPod's music (read-only, for the preview)

    /// Read the library on the iPod's data volume once per iPod and database version; kept while it's
    /// unmounted for Apply. Keyed by disk, mount point and the iTunesDB's date and size, since two iPods
    /// without a serial both mount as /Volumes/iPod.
    private func loadMusic() async {
        guard let repo, let d = device, let mp = d.mountPoint else { return }
        let db = (try? FileManager.default.attributesOfItem(atPath: mp + "/iPod_Control/iTunes/iTunesDB")) ?? [:]
        let key = [d.disk, d.partition, mp, d.model?.rawValue ?? "",
                   "\((db[.modificationDate] as? Date)?.timeIntervalSince1970 ?? 0)", "\((db[.size] as? Int) ?? 0)"]
            .joined(separator: "|")
        guard key != musicFrom else { return }
        let r = await Runner.run(Self.python, ["-I", "-B", "scripts/library.py", mp, "--json"], cwd: repo)
        guard let rep = try? JSONDecoder().decode(LibraryReport.self, from: Data(r.stdout.utf8)), rep.ok else { return }
        musicFrom = key
        let g = rep.genres ?? []
        music = g.isEmpty ? nil : g          // no songs with a genre: the preview shows its examples
        songs = g.isEmpty ? nil : rep.songs
        info("read the iPod's music library for the preview: \(g.count) genres/labels")
        await scanMixes()
    }

    // MARK: mixes: the songs in your mix playlists as podcast episodes (scripts/mixes.py)

    /// Playlists named mix_… on the iPod and how many of their songs aren't Mixes episodes yet.
    struct MixScan: Decodable {
        struct Playlist: Decodable { let series: String; let tracks: Int; let todo: Int }
        /// A series in the iPod's Podcasts (Mixes) menu and its episodes, for the preview.
        struct Series: Decodable, Hashable { let name: String; let episodes: [String] }
        let series: [Series]?
        let playlists: [Playlist]
        let podcasts_playlist: Bool
        let undo: Bool?
        /// The iPod's music database now (sha256): Prepare for Sync remembers Finder's.
        let sha256: String?
        /// Mixes converted by an earlier version that still miss something (date, flag, number).
        let fix: Int?
        /// Mixes Clickwheel made that are on the iPod now (episodes under Mixes).
        let episodes: Int?
        /// The music database has the (current) catalog list for the catalog patch (catalog_list.py).
        let catalog: Bool?
        var mixCount: Int { episodes ?? 0 }
        var todo: Int { playlists.reduce(0) { $0 + $1.todo } + (fix ?? 0) }
    }
    var mixScan: MixScan?
    /// Why the last scan of the music database failed (its last line), shown under the preview.
    var mixScanError: String?
    /// Settings: make Mixes by itself when an iPod with unconverted mix playlists is connected.
    var autoMixies: Bool = UserDefaults.standard.bool(forKey: "autoMixies") {
        didSet { UserDefaults.standard.set(autoMixies, forKey: "autoMixies") }
    }
    /// The database version (musicFrom key) an automatic Make Mixes was last tried on: once per version.
    private var autoMixiesTried: String?
    /// The database Prepare for Sync put back (Finder's own, sha256), waiting for a sync; kept across
    /// launches. Automatic Make Mixes waits until the iPod's database is another one (Finder synced).
    var preparedForSync: String? = UserDefaults.standard.string(forKey: "preparedForSync") {
        didSet { UserDefaults.standard.set(preparedForSync, forKey: "preparedForSync") }
    }
    var readyForSync: Bool { preparedForSync != nil && preparedForSync == mixScan?.sha256 }
    /// Playlists whose name starts with this (any case) become Mixes series (Settings; default "mix_").
    var mixPrefix: String = UserDefaults.standard.string(forKey: "mixPrefix") ?? "mix_" {
        didSet {
            UserDefaults.standard.set(mixPrefix, forKey: "mixPrefix")
            Task { await scanMixes() }
        }
    }

    /// Mixes (mixes.py): the iPod 4G and iPod Video, whose music database Finder writes in the layout
    /// mixes.py knows (checked again before every change).
    var mixesAvailable: Bool { model != nil && model != .nano }
    /// Mixes (for DJ sets and recorded mixes) is shown only when this is on (Settings): off by default, so
    /// the app stays simple. It turns on by itself when the iPod already has Mixes (renamed menu, or mixes
    /// Clickwheel made), so Prepare for Sync is always there when it's needed.
    var mixesEnabled: Bool = UserDefaults.standard.bool(forKey: "mixesEnabled") {
        didSet {
            UserDefaults.standard.set(mixesEnabled, forKey: "mixesEnabled")
            if mixesEnabled != oldValue { Task { await scanMixes() } }
        }
    }
    /// Turns Mixes on by itself, only while nobody has chosen in Settings yet (turned off stays off).
    private func enableMixes(_ why: String) {
        guard !mixesEnabled, UserDefaults.standard.object(forKey: "mixesEnabled") == nil else { return }
        info("Mixes turned on: \(why)")
        mixesEnabled = true
    }
    /// Where earlier versions kept the copies of the iPod's music database from before each Mixes change.
    /// They're on the iPod itself now (a hidden folder, so any Mac can put Finder's version back); this one
    /// is only read, for iPods changed before.
    private var mixBackups: URL {
        (library ?? URL(fileURLWithPath: NSHomeDirectory())).appendingPathComponent("itunesdb-backups")
    }

    private func scanMixes() async {
        guard let repo, let mp = device?.mountPoint, !mixPrefix.isEmpty, mixesAvailable else { mixScan = nil; mixScanError = nil; return }
        let r = await Runner.run(Self.python, ["-I", "-B", "scripts/mixes.py", "scan", mp, "--prefix", mixPrefix,
                                                "--also", mixBackups.path, "--json"], cwd: repo)
        mixScan = try? JSONDecoder().decode(MixScan.self, from: Data(r.stdout.utf8))
        if mixScan == nil {
            // say so: without a scan the Mixes buttons (and Prepare for Sync) are hidden
            let why = r.combined.split(separator: "\n").last.map(String.init) ?? "exit status \(r.status)"
            if why != mixScanError { err("couldn't read the iPod's music database: \(why)") }
            mixScanError = why
        } else {
            mixScanError = nil
        }
        if (mixScan?.mixCount ?? 0) > 0 { enableMixes("the iPod holds mixes Clickwheel made") }
        // the catalog order: right after the Apply that turned it on, or after a sync with the automatic option
        if catalogNeeded, catalogAfterApply || autoMixies, !musicBlocked, !addingMix,
           let key = musicFrom, key != autoCatalogTried {
            autoCatalogTried = key
            catalogAfterApply = false
            info("adding the catalog order")
            Task { await addCatalog(quietly: true) }
        }
        guard mixesEnabled else { return }
        if let s = mixScan, s.todo > 0 {
            info("mix playlists: \(s.todo) song(s) not yet under Mixes")
            if autoMixies, !musicBlocked, !addingMix, !readyForSync, let key = musicFrom, key != autoMixiesTried {
                autoMixiesTried = key
                info("making Mixes automatically (Settings)")
                Task { await convertMixes(quietly: true) }
            }
        }
    }

    /// Before a sync in Finder: puts back the music database Finder last wrote, from before all of
    /// Clickwheel's Mixes changes, so Finder syncs only what's new (it copies every converted mix again
    /// otherwise). Also the way to undo the Mixes. Refuses when Finder synced in between.
    func prepareForSync() async {
        guard let mp = device?.mountPoint, !musicBlocked, !addingMix, !deviceSyncing else { return }
        addingMix = true
        mixBusy = "Putting back Finder's version"
        defer { addingMix = false; mixBusy = nil }
        let r = await script("mixes.py", ["restore", mp, "--also", mixBackups.path])
        musicFrom = ""
        if r.ok && r.stdout.contains("OK: put back") {
            ok("put back the music database Finder wrote: ready to sync")
            await loadMusic()
            await scanMixes()
            preparedForSync = mixScan?.sha256
            alert = AlertInfo(title: "Ready to sync",
                              message: mixesEnabled
                                ? "Sync your iPod in Finder now. Afterwards, Make Mixes puts your mixes back (or Clickwheel does it by itself, if that's on in Settings)."
                                : "Sync your iPod in Finder now. Afterwards, connect it to Clickwheel again to add the catalog order back.")
        } else {
            await loadMusic()
            alert = AlertInfo(title: "Nothing to put back", message: r.combined.split(separator: "\n").last.map(String.init) ?? "")
        }
    }

    /// Without a copy of Finder's database (an iPod changed by an earlier version, whose copy is gone): the mixes
    /// become songs again in playlists named after their series (mixes.py rebuild). The release dates Music has
    /// can't come back, so Finder copies the mixes that have one again.
    func restorePlaylists() async {
        guard let mp = device?.mountPoint, !musicBlocked, !addingMix, !deviceSyncing else { return }
        addingMix = true
        mixBusy = "Putting your mixes back in their playlists"
        defer { addingMix = false; mixBusy = nil }
        let r = await script("mixes.py", ["rebuild", mp, "--prefix", mixPrefix])
        musicFrom = ""
        await loadMusic()
        await scanMixes()
        if r.ok && r.stdout.contains("OK: rebuilt") {
            ok("put the mixes back in their playlists: ready to sync")
            preparedForSync = mixScan?.sha256
            alert = AlertInfo(title: "Ready to sync",
                              message: "Your mixes are songs in their playlists again. Sync your iPod in Finder now. Afterwards, Make Mixes puts your mixes back (or Clickwheel does it by itself, if that's on in Settings).")
        } else {
            alert = AlertInfo(title: "Couldn't restore the playlists", message: r.combined.split(separator: "\n").suffix(2).joined(separator: "\n"))
        }
    }

    /// Whether turning Mixes off changes the connected iPod (its mixes, or the renamed menu).
    var mixesOnIPod: Bool { mixScan?.undo == true || (mixScan?.mixCount ?? 0) > 0 || nameOnIPod(.mixes) != nil }

    /// Settings ▸ Mixes off: the mixes go back into their playlists as songs (Finder's own database back),
    /// and the Podcasts menu switch goes off, so Apply names it Podcasts again.
    func turnOffMixes() async {
        mixesEnabled = false
        preparedForSync = nil
        var done: [String] = []
        let fromBackup = mixScan?.undo == true
        if fromBackup || (mixScan?.mixCount ?? 0) > 0, let mp = device?.mountPoint, !musicBlocked, !addingMix {
            addingMix = true
            mixBusy = "Putting your mixes back in their playlists"
            // Finder's own database when there's a copy of it; else the playlists are rebuilt from the mixes
            let r = await script("mixes.py", fromBackup ? ["restore", mp, "--also", mixBackups.path] : ["rebuild", mp, "--prefix", mixPrefix])
            addingMix = false; mixBusy = nil
            musicFrom = ""
            await loadMusic()
            await scanMixes()
            if r.ok && (r.stdout.contains("OK: put back") || r.stdout.contains("OK: rebuilt")) {
                ok(fromBackup ? "Mixes off: put back the music database Finder wrote" : "Mixes off: rebuilt the mix playlists")
                done.append("Your mixes are songs in their playlists again.")
            } else {
                alert = AlertInfo(title: "Couldn't put the mixes back", message: r.combined.split(separator: "\n").last.map(String.init) ?? "")
                return
            }
        }
        if nameOnIPod(.mixes) != nil {
            selected.remove(.mixes)
            done.append("Press Apply to call the menu “Podcasts” again.")
        }
        if !done.isEmpty { alert = AlertInfo(title: "Mixes turned off", message: done.joined(separator: " ")) }
    }

    // MARK: catalog order: a label's albums by catalog number (patch.py --catalog, scripts/catalog_list.py)

    /// The catalog patch is on the iPod; it uses a sorted list Clickwheel adds to the music database.
    var catalogOnIPod: Bool { ["applied", "outdated"].contains(check?.patches?[PatchID.catalog.rawValue]?.state) }
    /// The patch is on the iPod but the database lacks the (current) list, e.g. after a sync in Finder.
    var catalogNeeded: Bool { catalogOnIPod && mixScan?.catalog == false && !readyForSync }
    /// Set by an Apply with the catalog switch on: the list is added as soon as the iPod is mounted again.
    var catalogAfterApply = false
    private var autoCatalogTried: String?

    /// Adds the catalog list to the music database (kept like a Mixes change: Prepare for Sync removes it).
    func addCatalog(quietly: Bool = false, duringApply: Bool = false) async {
        guard let mp = device?.mountPoint, !musicBlocked || duringApply, !addingMix, !deviceSyncing else { return }
        addingMix = true
        mixBusy = "Sorting the labels' albums by catalog number"
        let r = await script("catalog_list.py", [mp])
        addingMix = false; mixBusy = nil
        if r.ok && r.stdout.contains("OK:") {
            ok("catalog order added to the music database")
            musicFrom = ""
            await loadMusic()
            if !quietly {
                alert = AlertInfo(title: "Catalog order added",
                                  message: "Eject the iPod: under Labels, albums are now listed by catalog number. After the next sync in Finder, connect it to Clickwheel again to add it back.")
            }
        } else {
            err("adding the catalog order failed")
            alert = AlertInfo(title: "Couldn't add the catalog order",
                              message: r.combined.split(separator: "\n").suffix(2).joined(separator: "\n"))
        }
    }

    /// Turns the songs in every mix_… playlist into podcast episodes (after a Finder sync, again).
    func convertMixes(quietly: Bool = false) async {
        guard let mp = device?.mountPoint, !musicBlocked, !addingMix, !deviceSyncing else { return }
        addingMix = true
        mixBusy = "Making Mixes"
        defer { addingMix = false; mixBusy = nil }
        let r = await script("mixes.py", ["convert", mp, "--prefix", mixPrefix])
        if r.ok && r.stdout.contains("OK: converted") {
            ok("mix playlists converted")
            musicFrom = ""
            await loadMusic()
            if catalogOnIPod { Task { await self.addCatalog(quietly: true) } }   // the album list changed
            if quietly { return }
            alert = AlertInfo(title: "Your mixes are ready",
                              message: "Eject the iPod: the songs from your \(mixPrefix) playlists are under \(deviceState?.patches["mixes"] == "applied" ? "Mixes" : "Podcasts"). After the next sync in Finder, connect it to Clickwheel and press Make Mixes again.")
        } else {
            err("converting the mix playlists failed")
            alert = AlertInfo(title: "Couldn't make the Mixes",
                              message: r.combined.split(separator: "\n").suffix(2).joined(separator: "\n"))
        }
    }

    /// A name chosen with Option-click for a rename with a free name (Podcasts → your own), not yet on the iPod.
    var customNames: [PatchID: String] = [:]
    /// The name a free rename has on the iPod now (nil when it's off).
    func nameOnIPod(_ p: PatchID) -> String? {
        if let n = demoNames[p] { return n }
        guard let x = check?.patches?[p.rawValue], x.state == "applied" else { return nil }
        return x.name
    }
    /// The name a free rename will have after Apply.
    // MARK: the Music menu's order (patch.py --musicorder ORDER)

    /// The iPod Video's Music menu rows in Apple's order (patch.py MUSIC_ROWS).
    static let musicRowIDs = ["playlists", "artists", "albums", "compilations", "songs", "podcasts", "radio",
                              "genres", "composers", "audiobooks"]
    /// The connected iPod's Music menu rows in Apple's order: the 4G's has no Compilations or Radio
    /// (patch.py MUSIC_ROWS_4G).
    var musicRows: [String] {
        model == .g4 ? Self.musicRowIDs.filter { $0 != "compilations" && $0 != "radio" }
            : model == .g1 ? Self.musicRowIDs.filter { $0 != "compilations" && $0 != "radio" && $0 != "podcasts" }
            : Self.musicRowIDs
    }
    /// What turning the switch on gives: Composers (Producers) where Artists is.
    var defaultMusicOrder: [String] {
        musicRows.map { $0 == "artists" ? "composers" : $0 == "composers" ? "artists" : $0 }
    }
    /// An order chosen in Options… and not yet on the iPod: the rows the Music menu shows (the others hidden).
    var musicOrderChosen: [String]?
    /// The shown rows on the iPod now, in their order (nil: Apple's, all ten).
    var musicOrderOnIPod: [String]? {
        guard let p = check?.patches?[PatchID.musicorder.rawValue], ["applied", "outdated"].contains(p.state),
              let order = p.order else { return nil }
        return Array(order.prefix(p.shown ?? order.count))
    }
    /// Apply switches the Now Playing menu on or off: the images after osos move (about a minute).
    var movesLayout: Bool {
        // the extension (the Now Playing menu, dark mode's pictures) switched on or off as a whole
        let on = !(check?.extension ?? []).isEmpty
        let wanted = selected.contains(.npmenu) || selectedExperiments.contains("exp-darkbg") || selected.contains(.releases)
            || (model == .g4 && selected.contains(.catalog))
        return check != nil && on != wanted
    }
    /// The order Apply puts on the iPod: the rows the Music menu shows (patch.py --musicorder hides the rest).
    var musicOrder: [String] { musicOrderChosen ?? musicOrderOnIPod ?? defaultMusicOrder }
    /// The rows Apply hides (in Apple's order).
    var musicHidden: [String] { musicRows.filter { !musicOrder.contains($0) } }
    /// What a row is called, with the renames that are switched on.
    func musicRowLabel(_ id: String) -> String {
        switch id {
        case "playlists": return "Playlists"
        case "artists": return "Artists"
        case "albums": return selected.contains(.releases) ? "Releases" : "Albums"
        case "compilations": return "Compilations"
        case "songs": return selected.contains(.tracks) ? "Tracks" : "Songs"
        case "podcasts": return selected.contains(.mixes) ? chosenName(.mixes) : "Podcasts"
        case "radio": return "Radio"
        case "genres": return selected.contains(.labels) ? "Labels" : "Genres"
        case "composers": return selected.contains(.producers) ? "Producers" : "Composers"
        default: return selected.contains(.audiobooks) ? chosenName(.audiobooks) : "Audiobooks"
        }
    }
    /// Show or hide a row in Options… (one stays shown); a shown row comes back at the end.
    func setMusicRow(_ id: String, shown: Bool) {
        var order = musicOrder
        if shown {
            if !order.contains(id) { order.append(id) }
        } else {
            guard order.count > 1 else { return }
            order.removeAll { $0 == id }
        }
        musicOrderChosen = order
        if order == musicRows { selected.remove(.musicorder) } else { selected.insert(.musicorder) }
        flashed = nil
        schedulePlan()
    }

    /// Drag in Options…; back to Apple's order switches the change off.
    func moveMusicRows(from: IndexSet, to: Int) {
        var order = musicOrder
        order.move(fromOffsets: from, toOffset: to)
        musicOrderChosen = order
        if order == musicRows { selected.remove(.musicorder) } else { selected.insert(.musicorder) }
        flashed = nil
        schedulePlan()
    }

    // MARK: the Now Playing menu's rows (patch.py --npmenu ROWS)

    /// Every row of the Now Playing menu, in its order (scripts/nowplaying.py ROWS).
    static let allNPRowIDs = ["album", "artist", "composer", "label", "shuffle", "repeat", "sleep", "otg"]
    /// The rows it can have on this iPod (patch.py says: the 4G has Apple's own rows only).
    var npRowIDs: [String] { check?.npmenu_rows_available ?? Self.allNPRowIDs }
    /// What a row says on the iPod (Browse Producer with the Composers → Producers rename, Browse Label
    /// with Genres → Labels).
    func npRowLabel(_ id: String) -> String {
        switch id {
        case "album": return selected.contains(.releases) ? "Browse Release" : "Browse Album"
        case "artist": return "Browse Artist"
        case "composer": return selected.contains(.producers) ? "Browse Producer" : "Browse Composer"
        case "label": return selected.contains(.labels) ? "Browse Label" : "Browse Genre"
        case "shuffle": return "Shuffle"
        case "repeat": return "Repeat"
        case "sleep": return "Sleep Timer"
        default: return "Add to On-The-Go"
        }
    }
    /// Rows chosen in Options… and not yet on the iPod (nil: none chosen).
    var npRowsChosen: [String]?
    /// The rows on the iPod now (nil: the menu isn't on it).
    var npRowsOnIPod: [String]? { check?.npmenu_rows }
    /// The rows Apply puts on the iPod: the chosen ones, else the ones there now, else all.
    var npRows: [String] { npRowsChosen ?? npRowsOnIPod ?? npRowIDs }
    func setNPRow(_ id: String, _ on: Bool) {
        var rows = Set(npRows)
        if on { rows.insert(id) } else { rows.remove(id) }
        guard !rows.isEmpty else { return }          // at least one row
        npRowsChosen = npRowIDs.filter(rows.contains)
        flashed = nil
        schedulePlan()
    }

    func chosenName(_ p: PatchID) -> String {
        // the name you picked (Option-click), else the one already on the iPod, else the default
        customNames[p] ?? nameOnIPod(p) ?? p.defaultName ?? p.originalName
    }
    /// A name patch.py accepts: 1 to `max` letters, digits, spaces or & ' ! + . -
    static func validName(_ s: String, max: Int = 8) -> Bool {
        s.range(of: #"^[A-Za-z0-9 &'!+.\-]{1,"# + "\(max)" + #"}$"#, options: .regularExpression) != nil
    }
    /// Make Mixes or Undo is running.
    var addingMix = false

    // MARK: patch.py (never touches the device)

    private func patchPy(_ args: [String]) async -> PatchReport? {
        guard let repo else { return nil }
        let full = ["scripts/patch.py"] + args + ["--json"]
        cmd("python3 " + full.joined(separator: " "))
        let r = await Runner.run(Self.python, ["-I", "-B"] + full, cwd: repo)
        guard let rep = try? JSONDecoder().decode(PatchReport.self, from: Data(r.stdout.utf8)) else {
            err("patch.py produced no report: \(r.combined)")
            return nil
        }
        if let e = rep.error { err(e) }
        return rep
    }

    /// Check ipod.bin; the switches then show what's on the iPod (with keepSelection: they keep the
    /// user's choice, as during Apply, so they and the preview don't flip back and forth).
    func runCheck(keepSelection: Bool = false) async {
        guard let model, let c = current, FileManager.default.fileExists(atPath: c.path) else { return }
        check = await patchPy(["--model", model.rawValue, "-i", c.path, "--check"] + originalsOnIPodArgs)
        if check?.patches?[PatchID.mixes.rawValue]?.state == "applied" { enableMixes("the iPod's Podcasts menu is renamed") }
        if let c = check, c.ok {
            for (n, p) in (c.patches ?? [:]).sorted(by: { $0.key < $1.key }) { out("patch \(n): \(p.state)") }
            if c.patchable == true { ok("OK: patchable (osos checksum \(hex32(c.osos!.checksum)) valid)") }
            else { err("Not patchable: this firmware is not the supported build. Nothing will be built.") }
        }
        // on the iPod, also in an earlier version ("outdated", e.g. another accent colour): shown on, so
        // Apply brings it up to date instead of taking it off
        if !keepSelection {
            selectedExperiments = Set(experimentNames.filter { ["applied", "outdated"].contains(check?.patches?[$0]?.state ?? "") })
        }
        if !keepSelection, let ds = deviceState {
            selected = Set(ds.applied.compactMap(PatchID.init(rawValue:)))
            // your own picture (e.g. a boot logo) is on: the switch shows on, with that picture kept; a
            // picture chosen but not yet written stays chosen (Apply re-reads the iPod before building)
            ownPicture = Set(patchIDs.filter { $0.ownPictureOptional(on: model)
                && (ds.patches[$0.rawValue] == "custom" || newPicture($0)) })
            selected.formUnion(ownPicture)
        }
        await updatePlan()
    }

    private var planTask: Task<Void, Never>?

    /// Recalculate the plan shortly after the last toggle, instead of once per click.
    func schedulePlan() {
        built = nil
        planTask?.cancel()
        planTask = Task {
            try? await Task.sleep(for: .milliseconds(250))
            guard !Task.isCancelled else { return }
            await updatePlan()
        }
    }

    func updatePlan() async {
        guard let model, let c = current, let lib = library, check?.patchable == true else {
            plan = nil; previewPictures = [:]; return
        }
        let dir = lib.appendingPathComponent("preview")
        plan = await patchPy(["--model", model.rawValue, "-i", c.path, "--plan", "--preview", dir.path] + selectionFlags + builtBy)
        var pics: [PatchID: NSImage] = [:]
        for (n, path) in plan?.previews ?? [:] {
            if let p = PatchID(rawValue: n), let img = NSImage(contentsOfFile: path) { pics[p] = img }
        }
        previewPictures = pics
    }

    /// Build the selection from ipod.bin into a new file next to it.
    private func build() async -> URL? {
        guard let model, let c = current, let lib = library, check?.patchable == true else { return nil }
        let f = DateFormatter(); f.dateFormat = "yyyyMMdd-HHmmss"
        let out = lib.appendingPathComponent("build-\(f.string(from: Date())).bin")
        guard let rep = await patchPy(["--model", model.rawValue, "-i", c.path] + selectionFlags + builtBy + ["-o", out.path]), rep.ok else {
            alert = AlertInfo(title: "Couldn't prepare the new software", message: "Nothing was changed on your iPod. Details ▸ Log shows what went wrong.")
            return nil
        }
        built = rep
        if let r = rep.removed, !r.isEmpty { info("removed: " + r.joined(separator: ", ")) }
        if rep.result_stock == true { ok("OK: the result is identical to Apple's original software") }
        ok("OK: built \(out.lastPathComponent) (\(rep.changed_bytes ?? 0) bytes in \(rep.sectors?.count ?? 0) sectors, checksum \(hex32(rep.new_checksum ?? 0)))")
        return out
    }

    // MARK: experiments (development only)

    /// Experiments (scripts/experiments.py) are shown only with this on: `defaults write
    /// com.mathijsderuiter.clickwheel experiments -bool YES`. Without it, Apply removes any experiment.
    var experimentsEnabled: Bool { UserDefaults.standard.bool(forKey: "experiments") }
    /// The experiments patch.py offers for this iPod's firmware.
    var experimentNames: [String] {
        (check?.patches ?? [:]).filter { $0.value.experimental == true }.keys.sorted()
    }
    func experimentDesc(_ n: String) -> String { check?.patches?[n]?.desc ?? n }
    /// Dark mode (scripts/darkmode.py): its layouts (exp-dark) and pictures (exp-darkbg), one switch in the
    /// list for everyone (no longer behind the Experiments setting); the iPod Video only.
    static let darkParts = ["exp-dark", "exp-darkbg"]
    /// The experiments the developer list shows (dark mode has its own switch; exp-layout, the extension's
    /// layout test, only on the iPod 4G, whose extension is new: on the iPod Video it only comes off).
    var devExperimentNames: [String] {
        experimentNames.filter { !Self.darkParts.contains($0) && ($0 != "exp-layout" || model == .g4) }
    }
    var darkAvailable: Bool { model?.isVideo == true && check?.patches?["exp-dark"] != nil }
    var darkMode: Bool { selectedExperiments.contains("exp-dark") }
    func setDarkMode(_ on: Bool) {
        for n in Self.darkParts where experimentNames.contains(n) {
            if on { selectedExperiments.insert(n) } else { selectedExperiments.remove(n) }
        }
        flashed = nil
        schedulePlan()
    }
    /// The experiments to have on the iPod after Apply (the ones on it, after reading it).
    var selectedExperiments: Set<String> = []
    /// The dark mode experiment's accent: the one picked, else the one on the iPod, else blue.
    var darkAccentChosen: String?
    var darkAccent: String { darkAccentChosen ?? check?.dark_accent ?? "blue" }
    var darkAccents: [String] { check?.dark_accents ?? ["blue"] }
    func setDarkAccent(_ a: String) {
        darkAccentChosen = a
        flashed = nil
        schedulePlan()
    }

    /// This app's version and build number ("0.14.0 (412)"), which the iPod Video shows under
    /// Settings > Clickwheel (patch.py --built-by).
    var builtBy: [String] {
        let info = Bundle.main.infoDictionary ?? [:]
        guard let v = info["CFBundleShortVersionString"] as? String, let b = info["CFBundleVersion"] as? String else { return [] }
        return ["--built-by", "\(v) (\(b))"]
    }

    /// patch.py flags for the selection. `--exact`: switches that are off put Apple's original bytes back
    /// (also experiments that aren't selected).
    var selectionFlags: [String] {
        ["--exact"] + selectedExperiments.filter { experimentsEnabled || Self.darkParts.contains($0) }.sorted()
            .flatMap { ["--experiment", $0] }
        + (selectedExperiments.contains("exp-dark") ? ["--dark-accent", darkAccent] : [])
        + patchIDs.filter { selected.contains($0) }.flatMap { p -> [String] in
            if p.freeName { return [p.flag, chosenName(p)] }
            if p == .npmenu { return [p.flag, npRows.joined(separator: ",")] }
            if p == .musicorder { return [p.flag, musicOrder.joined(separator: ",")] }
            if let bundled = p.bundledPicture, !ownPicture.contains(p) {
                // Clickwheel's picture, or (already on the iPod: ours or one picked earlier) keep that one
                return [p.pictureFlag, deviceState?.patches[p.rawValue] == "applied" ? "keep" : bundled]
            }
            guard ownPicture.contains(p) else { return [p.flag] }
            // a newly chosen file, or keep the custom picture that's already on the iPod
            return [p.pictureFlag, customPictures[p]?.path ?? (mirrored.contains(p) ? "mirror" : "keep")]
        }
    }

    // MARK: device steps (macOS's own password dialog; no Terminal, nothing runs as root)

    /// The stages of an operation, shown as a row of steps while it runs.
    enum Stage: String, CaseIterable {
        case prepare = "Preparing"
        case install = "Installing"
        case verify = "Checking"
        case read = "Reading"
    }
    /// The running operation's stages (empty when idle), the current one and its progress.
    var stages: [Stage] = []
    var stage: Stage?
    var progress: Double?
    var working: Bool { !stages.isEmpty }
    /// The music database can't be changed now: Clickwheel works on the iPod's firmware, other than only
    /// reading it (a read, like the one on connect, never unmounts the music volume: Make Mixes, Prepare for
    /// Sync and the catalog order go ahead meanwhile).
    var musicBlocked: Bool { working && stages != [.read] }
    /// What a music database change is doing (Mixes, Prepare for Sync, the catalog order): kept apart from
    /// `busy`, the firmware's status, since both can run at once.
    var mixBusy: String?
    /// While a write is paced (see `paced`), the script's own progress only sets these flags.
    private var pacing = false
    private var paceVerify = false
    private var paceDone = false
    /// A big write (the extension switched on or off moves the images after osos): its real progress
    /// (write_sectors' "writing: k/n" lines) and whether the last write was one.
    private var writeFraction: Double = 0
    var lastWriteMovedLayout = false

    /// Keeps the Mac from idle-sleeping while Clickwheel reads or writes the iPod.
    private var awake: NSObjectProtocol?
    private func begin(_ s: [Stage]) {
        stages = s; stage = s.first; progress = s.first == .prepare ? 0 : nil
        if awake == nil {
            awake = ProcessInfo.processInfo.beginActivity(options: [.userInitiated, .idleSystemSleepDisabled],
                                                          reason: "Reading or writing the iPod's firmware")
        }
    }
    private func end() {
        stages = []; stage = nil; progress = nil; busy = nil
        if catalogAfterApply { Task { await self.scanMixes() } }
        if let a = awake { ProcessInfo.processInfo.endActivity(a); awake = nil }
    }

    /// The last password approval (read and write) for the connected iPod's firmware partition.
    /// macOS keeps it valid for 5 minutes (the timeout of its sys.openfile rule), so the read on
    /// connect and an Apply soon after need one password dialog. Dropped when the iPod goes away.
    private var authCache: (session: AuthSession, since: Date)?
    /// A little under macOS's 5 minutes, so an approval doesn't run out during an operation.
    private static let authReuse: TimeInterval = 270

    /// The password given earlier still covers this iPod (the next read or Apply asks nothing).
    var passwordApproved: Bool {
        guard let c = authCache, let d = device else { return false }
        return c.session.path == "/dev/r\(d.partition)" && Date().timeIntervalSince(c.since) < Self.authReuse - 30
    }

    /// Access to the firmware partition: one password dialog for reading and writing, reused for
    /// `authReuse` seconds.
    private func authorize() async -> AuthSession? {
        guard let d = device else { return nil }
        let path = "/dev/r\(d.partition)"
        if let c = authCache, c.session.path == path, Date().timeIntervalSince(c.since) < Self.authReuse {
            info("authopen: reusing the password approval from \(Int(Date().timeIntervalSince(c.since))) s ago")
            return c.session
        }
        authCache = nil
        busy = "Waiting for your Mac password"
        cmd("authopen: authorize read + write \(path)")
        do {
            let session = try await AuthSession.make(path: path, read: true, write: true,
                prompt: "Clickwheel wants to access your iPod's software.")
            authCache = (session, Date())
            return session
        } catch AuthSession.Failure.cancelled {
            info("password dialog cancelled; nothing was read or written")
        } catch {
            err("\(error)")
            alert = AlertInfo(title: "macOS didn't give access to the iPod", message: "\(error)\n\nNothing was read or written.")
        }
        return nil
    }

    private func script(_ name: String, _ args: [String]) async -> RunResult {
        cmd("python3 scripts/\(name) " + args.joined(separator: " "))
        let r = await Runner.run(Self.python, ["-I", "-B", "scripts/\(name)"] + args, cwd: repo)
        out(r.combined)
        return r
    }

    /// The iPod's folder of Apple's original pictures, for patch.py --check (read only).
    private var originalsOnIPodArgs: [String] {
        guard demoLibrary == nil, fileLibrary == nil, let mp = device?.mountPoint else { return [] }
        return ["--originals-also", URL(fileURLWithPath: mp).appendingPathComponent(".clickwheel/originals").path]
    }

    /// Before Apply changes anything (and while the music volume is still mounted): Apple's original
    /// pictures onto the iPod (.clickwheel/originals) and the Mac, from the firmware copy or from each
    /// other (scripts/originals.py). Stops when this Apply puts a picture of your own on the iPod and Apple's
    /// can't be kept on the iPod first; then nothing is changed.
    private func syncOriginals(_ wanted: Set<PatchID>, ownPicture own: Set<PatchID>, experiments: Set<String>) async -> Bool {
        guard demoLibrary == nil, fileLibrary == nil, let model, let c = current, let lib = library else { return true }
        let pictures = Set((check?.patches ?? [:]).filter { $0.value.original_available != nil }.keys)
        guard !pictures.isEmpty else { return true }
        var args = ["sync", "--model", model.rawValue, "-i", c.path, "--mac", lib.appendingPathComponent("originals").path]
        if let mp = device?.mountPoint { args += ["--ipod", mp] }
        busy = "Keeping Apple's pictures on your iPod"
        let r = await script("originals.py", args)
        let rep = try? JSONDecoder().decode(OriginalsReport.self, from: Data(r.stdout.utf8))
        for x in rep?.copied ?? [] { info("Apple's original picture saved: \(x)") }
        // a picture of your own (the Do not disconnect picture is always one; the boot logo when it is
        // your picture or mirrored, not when Apple's is only flipped) needs Apple's on the iPod first,
        // when Apple's is to be had at all (else the iPod already has its own picture and nothing is lost)
        // (and the dark mode's pictures, exp-darkbg, which go in Apple's place)
        let custom = wanted.filter { pictures.contains($0.rawValue) && ($0 == .dnd || own.contains($0)) }.map(\.rawValue)
            + experiments.filter { pictures.contains($0) }
        let blocked = custom.filter { n in
            let w = rep?.patches[n]
            return w?.ipod != true && (w == nil || w!.firmware || w!.mac)
        }
        guard blocked.isEmpty else {
            let why = device?.mountPoint == nil ? "Its music volume isn't mounted: connect it so that it shows in Finder, then try again."
                : (rep?.errors.first ?? "Clickwheel couldn't read the iPod's firmware copy.")
            err("not applied: Apple's original picture couldn't be saved on the iPod (\(blocked.sorted().joined(separator: ", ")))")
            alert = AlertInfo(title: "Nothing was changed",
                              message: "Before your own picture replaces Apple's, Clickwheel keeps Apple's picture on the iPod, so any Mac can put it back. That didn't work this time.\n\n\(why)")
            return false
        }
        if let e = rep?.errors.first, !r.ok { info("Apple's original pictures: \(e)") }
        return true
    }

    /// Checks the partition and the model, then unmounts the iPod (write_fd.py prepare).
    private func prepareDevice() async -> Bool {
        guard let model, let d = device else { return false }
        busy = "Checking your iPod"
        let r = await script("write_fd.py", ["prepare", model.rawValue, d.partition])
        guard r.ok, r.stdout.contains("OK: ready") else {
            await remount()
            alert = AlertInfo(title: "Stopped before touching the iPod", message: "Clickwheel's checks didn't pass. Nothing was read or written.\n\n" + r.combined.split(separator: "\n").suffix(2).joined(separator: "\n"))
            return false
        }
        return true
    }

    /// Runs a script with a handle to the firmware partition as stdin (from the session's
    /// authorization; read-only or read-write). The script checks it is exactly this partition.
    /// Returns nil when the handle couldn't be opened (an alert says why).
    private func withHandle(_ auth: AuthSession, writable: Bool, _ name: String, _ args: [String], working: String) async -> RunResult? {
        guard let model, let repo else { return nil }
        cmd("authopen (\(writable ? "read-write" : "read-only")) \(auth.path)")
        let fd: Int32
        do {
            fd = try await auth.open(writable: writable)
        } catch {
            err("\(error)")
            let blocked = "\(error)".contains("Operation not permitted")
            alert = AlertInfo(title: blocked ? "macOS blocked access to the iPod" : "Couldn't open the iPod",
                              message: blocked
                                ? "macOS didn't let Clickwheel open the firmware partition. Nothing was read or written.\n\nAllow Clickwheel in System Settings ▸ Privacy & Security ▸ Full Disk Access, then try again."
                                : "\(error)\n\nNothing was read or written.",
                              fullDiskAccess: blocked)
            return nil
        }
        defer { close(fd) }
        var fst = stat()
        guard fstat(fd, &fst) == 0 else {
            err("the handle from authopen is not open (fd \(fd)); nothing was read or written")
            alert = AlertInfo(title: "Couldn't open the iPod", message: "Clickwheel lost the handle to the iPod. Nothing was read or written. Please try again.")
            return nil
        }
        info("authopen handle: fd \(fd), mode \(String(fst.st_mode, radix: 8)), rdev \(String(UInt32(bitPattern: fst.st_rdev), radix: 16))")

        busy = working
        cmd("python3 scripts/\(name) " + args.joined(separator: " ") + " < \(auth.path)")
        let total = Double(model.partitionSize)
        let readsTwice = name == "backup_fd.py" && args.first == "dump"
        let r = await Runner.run(Self.python, ["-I", "-B", "scripts/\(name)"] + args, cwd: repo, stdin: fd) { [weak self] line in
            Task { @MainActor in
                guard let self else { return }
                if line.hasPrefix("progress: "), !self.pacing, self.stage != .prepare,
                   let n = Double(line.dropFirst(10).split(separator: " ").first ?? "") {
                    // A read goes over the iPod twice: each pass is half of the bar.
                    let second = self.busy == "Comparing with a second read"
                    self.progress = readsTwice ? (second ? 0.5 : 0) + n / total / 2 : n / total
                } else if line.hasPrefix("Reading the iPod a second time") {
                    self.busy = "Comparing with a second read"
                } else if line.hasPrefix("Same as the last verified copy"), readsTwice {
                    self.progress = 1                   // (no second read: the copy on this Mac is the same)
                } else if line.hasPrefix("layout change") {
                    self.lastWriteMovedLayout = true
                } else if line.contains("to write:") {
                    self.busy = self.lastWriteMovedLayout ? "Making room and writing (about a minute)" : "Writing to your iPod"
                } else if line.hasPrefix("writing: "), self.pacing {
                    let p = line.dropFirst(9).split(separator: "/").compactMap { Double($0) }
                    if p.count == 2, p[1] > 0 { self.writeFraction = p[0] / p[1] }
                } else if line.hasPrefix("readback") {
                    if self.pacing { self.paceVerify = true }
                    self.busy = "Reading it back to check"
                }
            }
        }
        out(r.stdout.split(separator: "\n").filter { !$0.hasPrefix("progress: ") }.joined(separator: "\n"))
        return r
    }

    /// Mount the iPod again so Finder and SysInfo come back.
    private func remount() async {
        guard let d = device else { return }
        cmd("diskutil mountDisk \(d.disk)")
        out(await Runner.run("/usr/sbin/diskutil", ["mountDisk", d.disk]).combined)
    }

    /// Read the iPod's firmware into ipod.bin (read twice and compared), then check it.
    /// The old check stays until the new one is in (check = nil would blank the page and the preview).
    private func readIntoLibrary(_ auth: AuthSession, keepSelection: Bool = false) async -> Bool {
        guard let model, let d = device, let c = current else { return false }
        guard let r = await withHandle(auth, writable: false, "backup_fd.py", ["dump", model.rawValue, d.partition, c.path],
                                       working: "Reading your iPod") else { return false }
        guard r.stdout.contains("OK: read verified") else {
            alert = AlertInfo(title: "Couldn't read the iPod", message: "Nothing was changed on your iPod.\n\n" + r.combined.split(separator: "\n").suffix(2).joined(separator: "\n"))
            return false
        }
        try? "read\n".write(to: c.appendingPathExtension("how"), atomically: true, encoding: .utf8)
        if let lib = library { knownThisSession.insert(lib.path) }
        await runCheck(keepSelection: keepSelection)
        return check?.ok == true
    }

    /// Apply the selection: one password dialog, then read the iPod as it is now, build the
    /// selection from that, write only the sectors that differ and read them back. If an earlier
    /// write didn't complete (pending.bin), Apply finishes that one first.
    func apply() async {
        // (never while the music database is being changed: Apply unmounts the iPod)
        guard device != nil, current != nil, !working, !deviceSyncing, !addingMix else { return }
        let wanted = selected
        // Re-reading the iPod resets the switches to what's on it; keep the user's choice, including
        // flip vs own picture (e.g. own picture/mirror on the iPod → flip selected must still write).
        let wantedOwn = ownPicture
        let wantedExperiments = selectedExperiments
        if wanted.contains(.catalog) { catalogAfterApply = true; autoCatalogTried = nil }
        begin([.prepare, .install, .verify])
        defer { end() }
        guard let auth = await authorize() else { return }
        // Look at the iPod again first: renamed in Finder, its music volume has another mount point
        // (/Volumes/iPod -> /Volumes/iPod55) than the last scan (every 3 s) may have seen.
        while scanning { try? await Task.sleep(for: .milliseconds(50)) }   // (a timer scan: wait, then our own)
        await scan(quiet: true)
        guard device != nil else { return }

        if hasPending, let p = pending, let c = current {
            guard await prepareDevice() else { return }
            info("finishing an earlier install that didn't complete: \(p.lastPathComponent)")
            await paced(.install) { await self.write(auth, to: p, from: c) }
            if flashed == nil { await remount() } else { await catalogAfterWrite() }
            return
        }

        guard await syncOriginals(wanted, ownPicture: wantedOwn, experiments: wantedExperiments) else { return }
        guard await prepareDevice() else { return }

        busy = "Reading your iPod"
        guard await readIntoLibrary(auth, keepSelection: true) else { await remount(); return }
        selected = wanted
        ownPicture = wantedOwn
        selectedExperiments = wantedExperiments.intersection(experimentNames)
        guard check?.patchable == true else {
            await remount()
            alert = AlertInfo(title: "Clickwheel can't change this iPod",
                              message: "This iPod's software isn't the exact version the changes were made for. Nothing was changed.")
            return
        }
        if selectionIsInstalled {
            ok("the iPod already has this selection; nothing to write")
            await remount()
            flashed = current
            return
        }
        busy = "Preparing the new software"
        guard let target = await build(), let c = current else { await remount(); return }
        await paced(.install) { await self.write(auth, to: target, from: c) }
        if flashed == nil { await remount() } else { await catalogAfterWrite() }
    }

    /// After a written Apply with the catalog order on: mount the iPod's music volume again and add the
    /// catalog list if the database lacks it (e.g. Finder removed it at a sync), before the success
    /// screen offers Eject. Otherwise the iPod restarts with the albums under Labels unsorted until it
    /// is connected again. Without the catalog order nothing changes (the volume stays unmounted).
    private func catalogAfterWrite() async {
        guard catalogAfterApply, catalogOnIPod else { return }
        busy = "Checking the catalog order"
        await remount()
        for _ in 0..<40 where device?.mountPoint == nil {          // up to ~20 s for macOS to mount it
            try? await Task.sleep(for: .milliseconds(500))
            await scan(quiet: true)
        }
        guard device?.mountPoint != nil else {
            info("the iPod's music volume didn't mount; the catalog order is checked when it's connected again")
            return
        }
        await scanMixes()
        if catalogNeeded {
            autoCatalogTried = musicFrom
            await addCatalog(quietly: true, duringApply: true)
        } else if mixScan?.catalog == true {
            info("the catalog order is in the music database")
        }
        catalogAfterApply = false
    }

    /// write_fd.py: change the iPod from `from` to `to` (only the differing sectors) and read back.
    private func write(_ auth: AuthSession, to: URL, from: URL) async {
        guard let model, let d = device, let p = pending else { return }
        guard let r = await withHandle(auth, writable: true, "write_fd.py", ["write", model.rawValue, d.partition, to.path, from.path],
                                       working: "Writing to your iPod") else { if to != p { remove(to) }; return }
        if r.stdout.contains("OK: firmware partition now matches") {
            adopt(to, how: "write")
            if let lib = library { knownThisSession.insert(lib.path) }
            if to != p { remove(p) }
            customPictures = [:]
            customNames = [:]
            mirrored = []
            // the choices are reset only once the new check shows them as on the iPod: resetting
            // them first (or check = nil) showed the defaults, e.g. the blue accent, in between
            await runCheck()
            npRowsChosen = nil; musicOrderChosen = nil; darkAccentChosen = nil
            flashed = current
            ok("firmware written and verified")
            return
        }
        // once write_sectors.py listed the sectors to write ("N to write:"), any failure (also an
        // unexpected one: a crash, an I/O error) may have left part of the new software on the iPod
        let mismatch = r.stdout.contains(" to write:") || r.combined.contains("MISMATCH")
            || r.combined.contains("WRITE FAILED") || r.combined.contains("READBACK FAILED")
        if mismatch {
            // Part of it may be on the iPod: keep the target so the next Apply finishes it.
            if to != p { remove(p); try? FileManager.default.moveItem(at: to, to: p)
                try? FileManager.default.moveItem(at: to.appendingPathExtension("sha256"), to: p.appendingPathExtension("sha256")) }
            alert = AlertInfo(title: "Do not unplug the iPod",
                              message: "Writing to the iPod didn't complete, or checking it afterwards found a difference. Leave it connected and press Apply again: Clickwheel then finishes the install.",
                              critical: true)
        } else {
            if to != p { remove(to) }
            let unknown = r.combined.contains("matches neither image") || r.combined.contains("device differs from")
            alert = AlertInfo(title: "Nothing was changed",
                              message: unknown
                                ? "The iPod changed since Clickwheel read it, so nothing was written. Please try again."
                                : "Your iPod was not changed. Details ▸ Log shows what happened.")
        }
    }

    /// Runs a write while showing it on one progress bar: `first` fills the bar from 0 to 100% over
    /// at least 3 seconds, then Checking shows a full bar for at least 2 seconds, so a write that
    /// takes one second is still visible. A slower write is waited for (the bar holds just short of
    /// full); a failure stops the pacing at once.
    private func paced(_ first: Stage, _ write: @escaping @MainActor () async -> Void) async {
        pacing = true; paceVerify = false; paceDone = false; writeFraction = 0; lastWriteMovedLayout = false
        defer { pacing = false }
        stage = first
        progress = 0
        let writer = Task { @MainActor in await write(); self.paceDone = true }
        func failed() -> Bool { paceDone && flashed == nil }
        let t0 = Date()
        while true {
            if failed() { await writer.value; return }
            let t = Date().timeIntervalSince(t0)
            let writeDone = paceDone || paceVerify
            if t >= 3 && writeDone { break }
            progress = min(writeDone ? 1 : 0.95, max(t / 3 * (writeFraction > 0 ? 0.05 : 1), writeFraction * 0.95))
            try? await Task.sleep(for: .milliseconds(40))
        }
        progress = 1
        stage = .verify
        let t1 = Date()
        while !(paceDone && Date().timeIntervalSince(t1) >= 2) {
            if failed() { break }
            try? await Task.sleep(for: .milliseconds(40))
        }
        await writer.value
    }

    /// Read-only: read the iPod into ipod.bin and check which changes are on it.
    func readDeviceState() async {
        guard device != nil, !working else { return }
        begin([.read])
        defer { end() }
        guard let auth = await authorize() else { return }
        stage = .read
        progress = 0
        guard await readIntoLibrary(auth), let ds = deviceState else { return }
        let applied = patchIDs.filter { ds.patches[$0.rawValue] == "applied" }.map(\.rawValue)
        ok("on the iPod: " + (applied.isEmpty ? "Apple's original software (no changes)" : applied.joined(separator: " + ")))
        if ds.patches.values.contains("mismatch") { err("some patch locations hold unexpected bytes: not the supported firmware build") }
    }

    // MARK: what's on the iPod (from ipod.bin, the last read or verified write)

    struct DeviceState: Equatable {
        enum Source: String { case write, read }
        var patches: [String: String]     // patch -> original | applied | mismatch
        var source: Source
        var date: Date

        /// On the iPod (an earlier version of a patch counts: its switch shows on, and Apply updates it).
        var applied: [String] { PatchID.allCases.map(\.rawValue).filter { ["applied", "outdated"].contains(patches[$0]) } }
        var isStock: Bool { PatchID.allCases.allSatisfy { (patches[$0.rawValue] ?? "original") == "original" } }
        var sourceText: String { source == .write ? "verified by read-back after writing" : "read from the iPod" }
    }

    /// Developer aid (demo mode): pretend the iPod has these patch states.
    var demoPatches: [String: String]?
    /// Demo mode: free names as if the iPod had them (screenshots; CLICKWHEEL_DEMO_NAMES=mixes=Mixes,title=iPod).
    var demoNames: [PatchID: String] = [:]

    var deviceState: DeviceState? {
        let info = currentInfo
        if let p = demoPatches { return DeviceState(patches: p, source: .write, date: info?.date ?? Date()) }
        guard let c = check, c.ok, let p = c.patches else { return nil }
        return DeviceState(patches: p.mapValues(\.state), source: info?.source == "write" ? .write : .read, date: info?.date ?? .distantPast)
    }

    /// Patch states of the selection, as they would be on the iPod after writing it
    /// (builds use --exact, so a switch that is off means the original bytes).
    var selectionStates: [String: String] {
        Dictionary(uniqueKeysWithValues: patchIDs.map { p in
            // a picture another tool put on (state "custom") stays as it is
            (p.rawValue, selected.contains(p) ? (ownPicture.contains(p) ? "custom" : "applied") : isCustom(p) ? "custom" : "original")
        })
    }
    /// The iPod has a picture there that another tool (e.g. iPodWizard) put on: Clickwheel leaves it alone.
    /// The iPod shows its own picture for this change and Apple's is saved neither on the iPod nor on this
    /// Mac: switching it off can't put Apple's back.
    func originalMissing(_ p: PatchID) -> Bool { check?.patches?[p.rawValue]?.original_available == false }

    func isCustom(_ p: PatchID) -> Bool { deviceState?.patches[p.rawValue] == "custom" && !p.ownPictureOptional(on: model) }

    var selectionIsInstalled: Bool {
        guard let d = deviceState, !d.patches.isEmpty else { return false }
        // an experiment on the iPod that isn't wanted (or the other way round) still has to be written
        if experimentNames.contains(where: { (check?.patches?[$0]?.state == "applied") != selectedExperiments.contains($0) }) { return false }
        // the dark mode with another accent than the one on the iPod still has to be written
        if selectedExperiments.contains("exp-dark"), check?.dark_accent != darkAccent { return false }
        if patchIDs.contains(where: { selected.contains($0) && newPicture($0) }) { return false }
        // a free rename with another name than the one on the iPod still has to be written
        if patchIDs.contains(where: { $0.freeName && selected.contains($0) && nameOnIPod($0) != chosenName($0) }) { return false }
        // the Now Playing menu with other rows than the ones on the iPod still has to be written
        if selected.contains(.npmenu), let onIPod = npRowsOnIPod, onIPod != npRows { return false }
        if selected.contains(.musicorder), let onIPod = musicOrderOnIPod, onIPod != musicOrder { return false }
        return patchIDs.allSatisfy { d.patches[$0.rawValue] == selectionStates[$0.rawValue] }
    }

    // MARK: phase

    var phase: Phase {
        guard scannedOnce else { return .searching }
        let works = "Clickwheel works with the " + IPodModel.connectable.map(\.displayName).joined(separator: ", ") + "."
        if device == nil && macIPodCount > 1 { return .choose }
        if device == nil && otherIPods.count > 1 {
            return .unsupported("None of the connected iPods is one Clickwheel can change. Eject them in Finder and connect the iPod you want to change.")
        }
        guard let d = device else {
            if let o = otherIPods.first {
                return .unsupported(o.windows
                    ? "This iPod is set up for Windows. Clickwheel only works with iPods set up for a Mac.\n\nTo change that, restore the iPod in Finder on this Mac. That sets it up for a Mac, but it **erases all music on the iPod**, so make sure you have a copy first. iPods with a memory-card mod (such as iFlash) sometimes have trouble with a restore."
                    : "Clickwheel doesn't recognise this iPod. " + works)
            }
            return .connect
        }
        guard let m = d.model else {
            if let b = d.board { return .unsupported("This iPod (\(b)) isn't one Clickwheel can change. " + works) }
            return .unsupported(d.mountPoint == nil
                ? "Clickwheel can't read this iPod's details. Open the iPod in Finder (so it shows up there), and Clickwheel will look again."
                : "Clickwheel doesn't recognise this iPod. " + works)
        }
        if d.firmwareMatches == false {
            return .unsupported("This \(m.displayName) has software version \(d.firmwareVersion ?? "?"). Clickwheel works with version \(m.firmware.split(separator: " ").first ?? ""), the last one Apple released.\n\nUpdate the iPod in Finder: select it in the sidebar and click **Check for Update**. Updating keeps your music. Then connect it again. Your iPod was not changed.")
        }
        if let c = check, c.ok, c.patchable != true {
            return .unsupported("Clickwheel doesn't recognise the software on this iPod, so it won't change anything. Your iPod was not changed.\n\nUsually the iPod has an older software version: update it in Finder (**Check for Update** keeps your music) and connect it again. Another tool (such as iPodWizard) may also have changed it. If neither is the case, please use **Copy Diagnostics** and report it.")
        }
        return .ready
    }

    /// True while ipod.bin exists but hasn't been checked by patch.py yet.
    var checking: Bool {
        guard let c = current else { return false }
        return check == nil && FileManager.default.fileExists(atPath: c.path)
    }

    var canApply: Bool {
        phase == .ready && !working && !checking && !deviceSyncing && (hasPending || !selectionIsInstalled)
    }

    /// What the selection changes compared with the iPod (nil when the iPod's state isn't known).
    var selectionChanges: (add: [PatchID], remove: [PatchID])? {
        guard let d = deviceState, !d.patches.isEmpty else { return nil }
        let want = selectionStates
        return (patchIDs.filter { selected.contains($0) && (d.patches[$0.rawValue] != want[$0.rawValue] || newPicture($0)) },
                patchIDs.filter { !selected.contains($0) && ["applied", "custom"].contains(d.patches[$0.rawValue]) && !isCustom($0) })
    }

    // MARK: diagnostics (for bug reports)

    /// A plain-text report for a bug report: versions, the iPod's model and firmware, what Clickwheel
    /// found and the recent log. Personal details are removed: the serial number, the iPod's name and
    /// the home folder.
    func diagnostics() -> String {
        let b = Bundle.main
        var arch = "unknown"
        #if arch(arm64)
        arch = "arm64"
        #elseif arch(x86_64)
        arch = "x86_64"
        #endif
        var r = ["Clickwheel diagnostics",
                 "app: \(b.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "dev") (\(arch)), "
                    + "python: \(Self.python.hasPrefix("/usr/bin") ? "system" : "bundled"), scripts: \(repo.map { $0 == Bundle.main.resourceURL ? "bundled" : "checkout" } ?? "missing")",
                 "macOS: \(ProcessInfo.processInfo.operatingSystemVersionString)",
                 "screen: \(phaseSummary)",
                 "iPods: \(macIPodCount) Mac-formatted, " + (otherIPods.isEmpty ? "no others" : otherIPods.map { $0.windows ? "Windows-formatted" : "no firmware partition" }.joined(separator: ", "))]
        if let d = device {
            r += ["model: \(d.model?.rawValue ?? "unknown")",
                  "board: \(d.board ?? "-"), model no.: \(d.modelNumber ?? "-"), usb product: \(d.usbProduct.map(String.init) ?? "-")",
                  "software: \(d.visibleBuildID ?? "-"), build: \(d.buildID ?? "-")",
                  "firmware partition: \(d.partitionSize) bytes, data volume: \(d.mountPoint == nil ? "not mounted" : "mounted"), capacity: \(d.capacity.map(String.init) ?? "-")"]
        }
        if check == nil, device != nil {
            r.append("check: " + (working || checking ? "still reading or checking the iPod" : "not read yet"))
        }
        if let c = check {
            r.append("check: ok \(c.ok), patchable \(c.patchable.map { "\($0)" } ?? "-"), osos stock \(c.osos?.stock.map { "\($0)" } ?? "-")"
                     + (c.error.map { ", error: \($0)" } ?? ""))
            if let p = c.patches { r.append("patches: " + p.keys.sorted().map { "\($0)=\(p[$0]!.state)" }.joined(separator: ", ")) }
            if let o = c.patches?[PatchID.musicorder.rawValue]?.order { r.append("music order: " + o.joined(separator: ", ")) }
            if let rows = c.npmenu_rows { r.append("now playing rows: " + rows.joined(separator: ", ")) }
            if let e = c.extension, !e.isEmpty { r.append("extension: " + e.joined(separator: ", ")) }
        }
        r.append("")
        r.append("recent log:")
        r += log.suffix(150).map { "\($0.time.formatted(date: .omitted, time: .standard)) \($0.kind == .cmd ? "$ " : "")\($0.text)" }
        var text = r.joined(separator: "\n")
        // Serial numbers are unique strings: removed wherever they appear (e.g. the Library folder name).
        for id in Set([device?.serial, device?.sysInfo["FirewireGuid"], device?.usbSerial, device?.identity].compactMap { $0 }) where id.count >= 6 {
            text = text.replacingOccurrences(of: id, with: "<serial>")
        }
        // The iPod's name can be an ordinary word (often just "iPod"): only removed where it is used as
        // a name, never as a word inside other text.
        for name in Set(([device?.volumeName] + otherIPods.map(\.volumeName)).compactMap { $0 }) where !name.isEmpty {
            for (a, b) in [("/Volumes/", ""), ("“", "”"), ("\"", "\""), ("Volume ", " on ")] {
                text = text.replacingOccurrences(of: a + name + b, with: a + "<iPod name>" + b)
            }
        }
        text = text.replacingOccurrences(of: NSHomeDirectory(), with: "~")
        return text
    }

    private var phaseSummary: String {
        switch phase {
        case .searching: return "searching"
        case .connect: return "connect"
        case .ready: return "ready"
        case .unsupported(let why): return "unsupported: " + (why.split(separator: "\n").first.map(String.init) ?? why)
        case .choose: return "choose an iPod"
        }
    }

    func copyDiagnostics() {
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(diagnostics(), forType: .string)
        info("diagnostics copied to the clipboard")
    }

    static let issuesURL = URL(string: "https://github.com/EUCTechTopics/clickwheel/issues/new/choose")!
}
