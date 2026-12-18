import SwiftUI
import AppKit
import UniformTypeIdentifiers

// The main window: one screen per iPod, like Finder's device page. The iPod and what's on it at the
// top, the changes as switches with a live preview, and one Apply button. Applying asks for the Mac
// password once, reads the iPod, writes only what changes and reads it back. Progress and the result
// show in place. The iPod's firmware is kept in ~/Library/Application Support/Clickwheel.
// Everything technical (bytes, checksums, partitions, the log, rollback) lives in the Details window.

struct MainView: View {
    @Environment(AppState.self) private var state
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        @Bindable var state = state
        Group {
            switch state.phase {
            case .searching: ProgressView("Looking for your iPod…").frame(maxWidth: .infinity, maxHeight: .infinity)
            case .connect: ConnectScreen()
            case .unsupported(let why): UnsupportedScreen(reason: why)
            case .choose: ChooseScreen()
            case .ready: DeviceScreen()
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .animation(.snappy, value: state.phase)
        .toolbar {
            ToolbarItemGroup(placement: .primaryAction) {
                if state.firmwareFile != nil {
                    Button("Close File", systemImage: "xmark.circle") { state.closeFirmwareFile() }
                        .disabled(state.working)
                        .help("Close the firmware file and look for connected iPods again")
                } else if state.device != nil {
                    Button("Eject", systemImage: "eject") { Task { await state.eject() } }
                        .disabled(state.working)
                        .help("Eject the iPod")
                }
                Button("Details", systemImage: "info.circle") { openWindow(id: "details") }
                    .help("Technical details, log and expert tools")
            }
        }
        .navigationTitle("Clickwheel")
        .hiddenToolbarBackground()
        .alert(item: $state.alert) { a in
            if a.fullDiskAccess {
                Alert(title: Text(a.title), message: Text(a.message),
                      primaryButton: .default(Text("Open Privacy Settings")) { AppState.openFullDiskAccessSettings() },
                      secondaryButton: .cancel(Text("Later")))
            } else {
                Alert(title: Text(a.title), message: Text(a.message), dismissButton: .default(Text("OK")))
            }
        }
    }
}

/// A centred column with a big symbol, a title and a short explanation.
private struct Hero<Content: View>: View {
    var symbol: String
    var tint: Color = .accentColor
    var title: String
    var text: LocalizedStringKey
    @ViewBuilder var content: Content

    var body: some View {
        ScrollView {
            VStack(spacing: 18) {
                Image(systemName: symbol)
                    .font(.system(size: 54, weight: .light))
                    .foregroundStyle(tint)
                    .frame(height: 70)
                Text(title).font(.largeTitle.weight(.semibold)).multilineTextAlignment(.center)
                Text(text)
                    .font(.title3)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
                content
            }
            .frame(maxWidth: 540)
            .padding(.horizontal, 40)
            .padding(.vertical, 60)
            .frame(maxWidth: .infinity)
        }
        .noTopScrollEdgeEffect()
    }
}

// MARK: - No iPod / not supported

struct ConnectScreen: View {
    @Environment(AppState.self) private var state

    var body: some View {
        Hero(symbol: "cable.connector", title: "Connect your iPod",
             text: "Plug your click-wheel iPod into this Mac with its cable. Clickwheel finds it by itself.") {
            VStack(alignment: .leading, spacing: 6) {
                Text("Works with").font(.headline)
                ForEach(IPodModel.connectable) { m in
                    Label(m.displayName, systemImage: "checkmark").foregroundStyle(.secondary)
                }
                Text("The iPod must be set up for a Mac (not Windows).").font(.callout).foregroundStyle(.tertiary).padding(.top, 4)
            }
            .padding(.top, 10)
        }
    }
}

/// Several iPods are connected: which one to change (the others are left alone).
struct ChooseScreen: View {
    @Environment(AppState.self) private var state

    var body: some View {
        Hero(symbol: "rectangle.stack", title: "Which iPod?",
             text: "Several iPods are connected. Choose the one to change; Clickwheel leaves the others alone, so one can keep syncing in Finder meanwhile. You can switch later.") {
            VStack(spacing: 10) {
                ForEach(state.connectedIPods, id: \.partition) { d in
                    IPodChoiceRow(device: d)
                }
            }
            .frame(maxWidth: 440)
        }
    }
}

/// One connected iPod: its name, model and size, and a button to work on it.
struct IPodChoiceRow: View {
    @Environment(AppState.self) private var state
    var device: Device

    var body: some View {
        HStack(spacing: 14) {
            Image(systemName: "ipod")
                .font(.system(size: 26, weight: .light)).foregroundStyle(.secondary)
                .frame(width: 44, height: 52)
                .background(.background.secondary, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
            VStack(alignment: .leading, spacing: 3) {
                Text(device.volumeName ?? "iPod").font(.headline).lineLimit(1)
                Text(Self.facts(device, syncing: state.syncingDisks.contains(device.disk))).font(.callout).foregroundStyle(.secondary)
            }
            Spacer(minLength: 8)
            Button("Use This iPod") { state.choose(device) }
                .buttonStyle(.borderedProminent)
                .disabled(state.working)
        }
        .padding(12)
        .background(.background.secondary.opacity(0.6), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
    }

    static func facts(_ d: Device, syncing: Bool = false) -> String {
        var parts = [d.model?.displayName ?? "iPod"]
        if let c = d.capacity { parts.append(ByteCountFormatter.string(fromByteCount: Int64(c), countStyle: .file)) }
        if d.mountPoint == nil { parts.append("not in Finder") }
        if syncing { parts.append("syncing in Finder") }
        return parts.joined(separator: " · ")
    }
}

struct UnsupportedScreen: View {
    @Environment(AppState.self) private var state
    var reason: String
    var body: some View {
        let several = state.device == nil && state.otherIPods.count > 1
        Hero(symbol: several ? "rectangle.stack" : "exclamationmark.triangle", tint: Theme.amber,
             title: several ? "Several iPods are connected" : "Clickwheel can't change this iPod",
             text: LocalizedStringKey(reason)) {
            HStack(spacing: 12) {
                if state.firmwareFile != nil {
                    Button("Close File", systemImage: "xmark.circle") { state.closeFirmwareFile() }
                } else if state.oneIPod {
                    Button("Eject iPod", systemImage: "eject") { Task { await state.eject() } }
                }
                if !several {
                    Button("Copy Diagnostics", systemImage: "doc.on.doc") { state.copyDiagnostics() }
                        .help("Copies a report for a bug report (without your iPod's serial number or name)")
                }
            }
            .controlSize(.large)
            if !several {
                Link("Report a problem on GitHub", destination: AppState.issuesURL)
                    .font(.callout)
            }
        }
    }
}

// MARK: - The iPod

struct DeviceScreen: View {
    @Environment(AppState.self) private var state

    var body: some View {
        HStack(spacing: 0) {
            VStack(spacing: 0) {
                ScrollView {
                    VStack(alignment: .leading, spacing: 22) {
                        DeviceHeader()
                        if state.hasPending { PendingBanner() }
                        ChangeList()
                    }
                    .padding(.horizontal, 32)
                    .padding(.vertical, 28)
                    .frame(maxWidth: 680, alignment: .leading)
                    .frame(maxWidth: .infinity)
                }
                .noTopScrollEdgeEffect()
                ActionBar()
            }
            Divider().ignoresSafeArea(edges: .top)
            PreviewColumn()
                .frame(width: 280)
                // A faint tint over the full height, title bar included, like an inspector: a little
                // lighter in dark mode, a little darker in light mode.
                .background(Color.primary.opacity(0.03))
        }
    }
}

/// The iPod's name, model and what's on it now.
struct DeviceHeader: View {
    @Environment(AppState.self) private var state

    var body: some View {
        HStack(alignment: .center, spacing: 18) {
            Image(systemName: "ipod")
                .font(.system(size: 40, weight: .light))
                .foregroundStyle(.secondary)
                .frame(width: 64, height: 76)
                .background(.background.secondary, in: RoundedRectangle(cornerRadius: 14, style: .continuous))
            VStack(alignment: .leading, spacing: 5) {
                HStack(spacing: 10) {
                    if state.connectedIPods.count > 1, let cur = state.device {
                        // several iPods: the name is a menu to switch (not while Clickwheel works on this one)
                        Menu {
                            ForEach(state.connectedIPods, id: \.partition) { d in
                                Button { state.choose(d) } label: {
                                    if d.partition == cur.partition && d.disk == cur.disk {
                                        Label("\(d.volumeName ?? "iPod") (\(IPodChoiceRow.facts(d, syncing: state.syncingDisks.contains(d.disk))))", systemImage: "checkmark")
                                    } else {
                                        Text("\(d.volumeName ?? "iPod") (\(IPodChoiceRow.facts(d, syncing: state.syncingDisks.contains(d.disk))))")
                                    }
                                }
                            }
                        } label: {
                            HStack(spacing: 6) {
                                Text(cur.volumeName ?? "iPod").font(.title.weight(.semibold)).lineLimit(1)
                                Image(systemName: "chevron.down").font(.system(size: 13, weight: .semibold)).foregroundStyle(.secondary)
                            }
                            .contentShape(Rectangle())
                        }
                        .menuStyle(.button).buttonStyle(.plain).menuIndicator(.hidden).fixedSize()
                        .disabled(state.working)
                        .help(state.working ? "Clickwheel is busy with this iPod; switch when it's done"
                                            : "\(state.connectedIPods.count) iPods are connected: click to switch")
                    } else {
                        Text(state.device?.volumeName ?? "iPod").font(.title.weight(.semibold)).lineLimit(1)
                    }
                    // While Clickwheel reads the iPod (the bar at the bottom says what it's doing).
                    if state.checking || state.stage == .read {
                        ProgressView().controlSize(.small)
                            .help("Checking what's on your iPod…")
                            .transition(.opacity)
                    }
                }
                .animation(.easeInOut(duration: 0.2), value: state.checking || state.stage == .read)
                Text(facts).foregroundStyle(.secondary)

            }
        }
    }

    private var facts: String {
        guard let d = state.device else { return "" }
        var parts = [d.model?.displayName ?? "iPod"]
        if let c = d.capacity { parts.append(ByteCountFormatter.string(fromByteCount: Int64(c), countStyle: .file)) }
        if let v = d.firmwareVersion { parts.append("Software \(v)") }
        return parts.joined(separator: " · ")
    }
}

/// An earlier install didn't complete: the next Apply finishes it.
struct PendingBanner: View {
    var body: some View {
        HStack(alignment: .top, spacing: 12) {
            Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(Theme.amber).font(.title3)
            Text("The last install didn't finish. Keep the iPod connected and press **Apply** to complete it.")
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 0)
        }
        .padding(14)
        .background(Theme.amber.opacity(0.10), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(Theme.amber.opacity(0.35), lineWidth: 0.5))
    }
}

/// The changes as switches, each saying whether applying adds or removes it: the ones most people want
/// first, then those for organising a music library in a section that opens on a click (and by itself
/// when one of them is chosen or on the iPod).
struct ChangeList: View {
    @Environment(AppState.self) private var state
    @AppStorage("advancedOpen") private var organisingOpen = false

    private var broad: [PatchID] { state.patchIDs.filter { !$0.organising } }
    private var organising: [PatchID] { state.patchIDs.filter(\.organising) }
    /// One of the organising changes matters for Apply: chosen, or (in any form) on the iPod.
    private var organisingInUse: Bool {
        organising.contains { p in
            state.selected.contains(p)
                || ["applied", "outdated", "custom"].contains(state.deviceState?.patches[p.rawValue])
        }
    }

    var body: some View {
        if !broad.isEmpty { card(broad, dark: state.darkAvailable) }
        if !organising.isEmpty {
            if broad.isEmpty {
                card(organising)                                     // (e.g. the 1st generation: only these)
            } else {
                VStack(alignment: .leading, spacing: 10) {
                    organisingHeader
                    if organisingOpen { card(organising) }
                }
                .animation(.snappy, value: organisingOpen)
            }
        }
        if state.experimentsEnabled && !state.devExperimentNames.isEmpty {
            ExperimentList()
                .padding(.top, 16)
                .disabled(state.working || state.hasPending)
        }
    }
}

extension ChangeList {
    private func card(_ ids: [PatchID], dark: Bool = false) -> some View {
        VStack(spacing: 0) {
            // (Albums and Composers per label: one row with a choice, at the Albums place)
            let rows = ids.filter { !($0 == .composers && ids.contains(.albums)) }
            ForEach(Array(rows.enumerated()), id: \.element) { i, p in
                if i > 0 { Divider().padding(.leading, 60) }
                if p == .albums && ids.contains(.composers) {
                    LabelOpensRow()
                } else {
                    ChangeRow(patch: p)
                }
                if i == 0 && dark {                              // dark mode: second in the list
                    Divider().padding(.leading, 60)
                    DarkModeRow()
                }
            }
        }
        .background(.background.secondary, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(.separator.opacity(0.6), lineWidth: 0.5))
        .disabled(state.working || state.hasPending)
    }

    private var organisingHeader: some View {
        let on = organising.filter { state.selected.contains($0) }.count
        return Button {
            organisingOpen.toggle()
        } label: {
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Image(systemName: "chevron.right")
                    .font(.system(size: 11, weight: .bold))
                    .foregroundStyle(.secondary)
                    .rotationEffect(.degrees(organisingOpen ? 90 : 0))
                VStack(alignment: .leading, spacing: 2) {
                    Text("Advanced features").font(.headline)
                        + Text(on > 0 ? "  \(on) on" : "").font(.callout).foregroundStyle(.secondary)
                    Text("Reorder and rename menus, browse by record label and producer, and DJ mixes under their own menu.")
                        .font(.callout).foregroundStyle(.secondary)
                }
                Spacer(minLength: 0)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .padding(.top, 8)
        .accessibilityLabel(organisingOpen ? "Hide the advanced features" : "Show the advanced features")
    }
}

/// Development only (Experiments on in the defaults): experimental firmware changes from
/// scripts/experiments.py. Apply writes them like any change; switched off, Apply puts Apple's bytes back.
struct ExperimentList: View {
    @Environment(AppState.self) private var state

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Label("Experiments: for development, not for everyday use", systemImage: "flask")
                .font(.callout.weight(.semibold)).foregroundStyle(.orange)
            VStack(spacing: 0) {
                ForEach(Array(state.devExperimentNames.enumerated()), id: \.element) { i, n in
                    if i > 0 { Divider().padding(.leading, 14) }
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(n).font(.system(.callout, design: .monospaced))
                            Text(state.experimentDesc(n)).font(.callout).foregroundStyle(.secondary)
                                .fixedSize(horizontal: false, vertical: true)
                            if n == "exp-dark" && state.selectedExperiments.contains(n) {
                                DarkAccentPicker()
                            }
                            if state.check?.patches?[n]?.original_available == false {
                                Text("Apple's pictures aren't saved on this iPod or on this Mac, so switching this off can't put them back here.")
                                    .font(.caption).foregroundStyle(.orange)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                        Spacer(minLength: 8)
                        Toggle("", isOn: Binding(
                            get: { state.selectedExperiments.contains(n) },
                            set: { v in
                                if v { state.selectedExperiments.insert(n) } else { state.selectedExperiments.remove(n) }
                                state.flashed = nil
                                state.schedulePlan()
                            }))
                            .toggleStyle(.switch).labelsHidden()
                    }
                    .padding(.horizontal, 14).padding(.vertical, 10)
                }
            }
            .background(Color.orange.opacity(0.08), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(Color.orange.opacity(0.35), lineWidth: 0.5))
        }
    }
}

/// The accent colour of the dark mode experiment (selection bar, progress bar, scroll bar).
struct DarkAccentPicker: View {
    @Environment(AppState.self) private var state

    /// The accent's first gradient colour (as scripts/darkmode.py's ACCENTS), for the swatch.
    static func colour(_ name: String) -> Color {
        switch name {
        case "blue": return Color(red: 15 / 255, green: 48 / 255, blue: 160 / 255)
        case "red": return Color(red: 159 / 255, green: 15 / 255, blue: 10 / 255)
        case "darkred": return Color(red: 112 / 255, green: 16 / 255, blue: 16 / 255)
        case "purple": return Color(red: 180 / 255, green: 52 / 255, blue: 222 / 255)
        case "violet": return Color(red: 168 / 255, green: 0, blue: 232 / 255)
        case "magenta": return Color(red: 208 / 255, green: 0, blue: 216 / 255)
        case "green": return Color(red: 16 / 255, green: 140 / 255, blue: 44 / 255)
        case "orange": return Color(red: 224 / 255, green: 104 / 255, blue: 12 / 255)
        default: return .secondary
        }
    }
    static func title(_ name: String) -> String { name == "darkred" ? "Dark red" : name.capitalized }

    /// The accent's gradient as the iPod draws the selection bar (scripts/darkmode.py ACCENTS: the
    /// second colour at the top, the first at the bottom, as Apple's light blue over its darker blue).
    static func gradient(_ name: String) -> [Color] {
        func c(_ hex: UInt32) -> Color {
            Color(red: Double(hex >> 16 & 0xFF) / 255, green: Double(hex >> 8 & 0xFF) / 255, blue: Double(hex & 0xFF) / 255)
        }
        switch name {
        case "red": return [c(0x9F0F0A), c(0x9F0F0A)]
        case "darkred": return [c(0x701010), c(0x701010)]
        case "purple": return [c(0xBD34E6), c(0xB434DE)]
        case "violet": return [c(0xB414F0), c(0xA800E8)]
        case "magenta": return [c(0xDC14E4), c(0xD000D8)]
        case "green": return [c(0x18A038), c(0x108C2C)]
        case "orange": return [c(0xF0781C), c(0xE0680C)]
        default: return [c(0x1F30B0), c(0x0F30A0)]          // blue
        }
    }

    var body: some View {
        HStack(spacing: 8) {
            Text("Accent:").font(.callout).foregroundStyle(.secondary)
            ForEach(state.darkAccents, id: \.self) { a in
                Button { state.setDarkAccent(a) } label: {
                    Circle().fill(Self.colour(a)).frame(width: 18, height: 18)
                        .overlay(Circle().strokeBorder(a == state.darkAccent ? Color.primary : Color.secondary.opacity(0.4),
                                                       lineWidth: a == state.darkAccent ? 2 : 0.5))
                }
                .buttonStyle(.plain)
                .help(Self.title(a))
                .accessibilityLabel(Self.title(a) + (a == state.darkAccent ? ", chosen" : ""))
            }
            Text(Self.title(state.darkAccent)).font(.callout).foregroundStyle(.secondary)
        }
        .padding(.top, 4)
    }
}

/// What opening a label shows: its albums or its composers (two patches on the same bytes), as one switch
/// with a choice.
struct LabelOpensRow: View {
    @Environment(AppState.self) private var state
    @State private var showChoice = false

    var body: some View {
        let albums = state.selected.contains(.albums), composers = state.selected.contains(.composers)
        let on = albums || composers
        HStack(alignment: .center, spacing: 14) {
            Image(systemName: composers ? PatchID.composers.symbol : PatchID.albums.symbol)
                .font(.system(size: 15, weight: .medium))
                .foregroundStyle(on ? Color.white : .secondary)
                .frame(width: 32, height: 32)
                .background(on ? Color.accentColor : Color.secondary.opacity(0.15), in: RoundedRectangle(cornerRadius: 8, style: .continuous))
            VStack(alignment: .leading, spacing: 3) {
                Text("Open a label to see its albums or composers").font(.headline)
                Text("Picking a label (or genre) lists its albums or its composers straight away, instead of its artists.")
                    .font(.callout).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                if on {
                    HStack(spacing: 8) {
                        // (always the same text, so the button and its panel stay in place, as the Music menu's)
                        Text("Your choice is set.").font(.callout).foregroundStyle(.secondary)
                        Button("Options…") { showChoice = true }
                            .controlSize(.small)
                            .popover(isPresented: $showChoice, arrowEdge: .bottom) { choice }
                    }
                    .padding(.top, 4)
                }
            }
            Spacer(minLength: 8)
            Toggle("", isOn: Binding(get: { on }, set: { v in set(v ? (composers ? .composers : .albums) : nil) }))
                .toggleStyle(.switch).labelsHidden()
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 12)
    }

    private var composersName: String { state.selected.contains(.producers) ? "Producers" : "Composers" }

    private var choice: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("Opening a label").font(.headline)
            Text("What picking a label (or genre) shows first:")
                .font(.callout).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            Picker("", selection: Binding(
                get: { state.selected.contains(.composers) ? PatchID.composers : PatchID.albums },
                set: { set($0) })) {
                Text("Albums: all its albums straight away").tag(PatchID.albums)
                Text("\(composersName): its \(composersName.lowercased()), then their albums").tag(PatchID.composers)
            }
            .pickerStyle(.radioGroup).labelsHidden()
        }
        .padding(16)
        .frame(width: 320)
    }

    private func set(_ p: PatchID?) {
        withAnimation(.snappy(duration: 0.2)) {
            state.selected.remove(.albums)
            state.selected.remove(.composers)
            if let p { state.selected.insert(p) }
            state.flashed = nil
        }
        state.schedulePlan()
    }
}

/// Dark mode (iPod Video): one switch for its layouts and pictures; the accent colour under Options…
struct DarkModeRow: View {
    @Environment(AppState.self) private var state
    @State private var showAccents = false

    var body: some View {
        let on = state.darkMode
        HStack(alignment: .center, spacing: 14) {
            Image(systemName: "moon.fill")
                .font(.system(size: 15, weight: .medium))
                .foregroundStyle(on ? Color.white : .secondary)
                .frame(width: 32, height: 32)
                .background(on ? Color.accentColor : Color.secondary.opacity(0.15), in: RoundedRectangle(cornerRadius: 8, style: .continuous))
            VStack(alignment: .leading, spacing: 3) {
                HStack(spacing: 6) {
                    Text("Dark mode").font(.headline)
                    Text("Beta").font(.caption.weight(.semibold)).foregroundStyle(.orange)
                        .padding(.horizontal, 6).padding(.vertical, 1)
                        .background(Color.orange.opacity(0.15), in: Capsule())
                }
                Text("Black menus with white text, a dark title bar, progress bar and icons, and the selection in a colour you choose.")
                    .font(.callout).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                if state.check?.patches?["exp-darkbg"]?.original_available == false {
                    Text("Apple's pictures aren't saved on this iPod or on this Mac, so switching this off can't put them back here.")
                        .font(.caption).foregroundStyle(.orange)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if on {
                    HStack(spacing: 8) {
                        Circle().fill(DarkAccentPicker.colour(state.darkAccent)).frame(width: 12, height: 12)
                        // (the same length for every colour would keep the button still; the name is short)
                        Text(DarkAccentPicker.title(state.darkAccent)).font(.callout).foregroundStyle(.secondary)
                        Button("Options…") { showAccents = true }
                            .controlSize(.small)
                            .popover(isPresented: $showAccents, arrowEdge: .bottom) {
                                VStack(alignment: .leading, spacing: 10) {
                                    Text("Dark mode").font(.headline)
                                    Text("The colour of the selection, the progress bar and the icons.")
                                        .font(.callout).foregroundStyle(.secondary)
                                        .fixedSize(horizontal: false, vertical: true)
                                    DarkAccentPicker()
                                }
                                .padding(16)
                                .frame(width: 360)
                            }
                    }
                    .padding(.top, 4)
                }
            }
            Spacer(minLength: 8)
            Toggle("", isOn: Binding(get: { on }, set: { v in
                withAnimation(.snappy(duration: 0.2)) { state.setDarkMode(v) }
            }))
            .toggleStyle(.switch)
            .labelsHidden()
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 12)
    }
}

struct ChangeRow: View {
    @Environment(AppState.self) private var state
    var patch: PatchID
    @State private var showRows = false

    var body: some View {
        let on = state.selected.contains(patch)
        HStack(alignment: .center, spacing: 14) {
            Image(systemName: patch.symbol)
                .font(.system(size: 15, weight: .medium))
                .foregroundStyle(on ? Color.white : .secondary)
                .frame(width: 32, height: 32)
                .background(on ? Color.accentColor : Color.secondary.opacity(0.15), in: RoundedRectangle(cornerRadius: 8, style: .continuous))
            VStack(alignment: .leading, spacing: 3) {
                HStack(spacing: 6) {
                    Text(patch.plainTitle).font(.headline)
                    if let c = patch.caution(on: state.model) {
                        Text(c).font(.caption.weight(.semibold)).foregroundStyle(.orange)
                            .padding(.horizontal, 6).padding(.vertical, 1)
                            .background(Color.orange.opacity(0.15), in: Capsule())
                    }
                }
                Text(state.isCustom(patch)
                     ? "Your iPod has its own picture here, put on with another tool (such as iPodWizard). Clickwheel leaves it as it is."
                     : patch == .npmenu && state.model == .g1
                        ? "Browse the song's album, artist, composer or label, change Shuffle or Repeat, or set the Sleep Timer."
                        : patch.plainBlurb)
                    .font(.callout).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                if state.originalMissing(patch) {
                    Text("Apple's picture isn't saved on this iPod or on this Mac, so switching this off can't put it back here.")
                        .font(.caption).foregroundStyle(.orange)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if on && (patch.bundledPicture != nil || state.ownPicture.contains(patch)) {
                    HStack(spacing: 8) {
                        Text(state.customPictures[patch].map { "New picture: \($0.lastPathComponent)" }
                             ?? (state.mirrored.contains(patch) ? "Apple logo, mirrored left-right."
                                 : state.ownPicture.contains(patch) ? "Your picture is on the iPod."
                                 : state.deviceState?.patches[patch.rawValue] == "applied" ? "This picture is on the iPod." : "Clickwheel's picture."))
                            .font(.callout).foregroundStyle(.secondary)
                        Button("Choose Another…") { choose() }.controlSize(.small)
                    }
                    .padding(.top, 4)
                } else if patch.freeName {
                    Text(!on ? (patch.defaultName == nil ? "Turning it on asks for the name (up to \(patch.nameMax) characters)."
                                                          : "Option-click the switch to choose your own name (up to \(patch.nameMax) characters).")
                         : state.nameOnIPod(patch).map { $0 != state.chosenName(patch) } == true
                         ? "Now “\(state.nameOnIPod(patch)!)” on the iPod: Apply renames it to “\(state.chosenName(patch))”. Option-click the switch to choose another name."
                         : "Called “\(state.chosenName(patch))” on the iPod. Option-click the switch to choose another name.")
                        .font(.caption).foregroundStyle(.tertiary)
                } else if patch == .musicorder && on {
                    HStack(spacing: 8) {
                        // (always the same text, so the button and its panel stay in place)
                        Text("Your order is set.").font(.callout).foregroundStyle(.secondary)
                        Button("Options…") { showRows = true }
                            .controlSize(.small)
                            .popover(isPresented: $showRows, arrowEdge: .bottom) { MusicOrder() }
                    }
                    .padding(.top, 4)
                } else if patch == .npmenu && on {
                    HStack(spacing: 8) {
                        // (short and the same length, so the button and its panel stay in place)
                        Text(state.npRows.count == state.npRowIDs.count ? "Shows all \(state.npRowIDs.count) options."
                             : "Shows \(state.npRows.count) of \(state.npRowIDs.count) options.")
                            .font(.callout).foregroundStyle(.secondary)
                            .monospacedDigit()
                        Button("Options…") { showRows = true }
                            .controlSize(.small)
                            .popover(isPresented: $showRows, arrowEdge: .bottom) { NowPlayingRows() }
                    }
                    .padding(.top, 4)
                } else if patch.ownPictureOptional(on: state.model) {
                    Text("Option-click the switch to use your own \(patch.pictureSize(on: state.model).width)×\(patch.pictureSize(on: state.model).height) BMP instead.")
                        .font(.caption).foregroundStyle(.tertiary)
                }
            }
            Spacer(minLength: 8)
            Toggle("", isOn: Binding(
                get: { on },
                set: { v in
                    let option = NSEvent.modifierFlags.contains(.option)
                    let command = NSEvent.modifierFlags.contains(.command)
                    withAnimation(.snappy(duration: 0.2)) { state.previewMode = patch.previewMode }
                    if patch.freeName && (option || (v && patch.defaultName == nil)) {   // a name without default: ask
                        askName()      // on (or a new name) when a valid name is given; cancelling changes nothing
                        return
                    }
                    if v && command && patch == .logo && patch.ownPictureOptional(on: state.model) {
                        mirror()       // easter egg: Apple's logo mirrored left-right
                        return
                    }
                    if v && option && patch.ownPictureOptional(on: state.model) {
                        choose()       // on = a picture was picked; cancelling leaves it off
                        return
                    }
                    withAnimation(.snappy(duration: 0.2)) {
                        if v { state.selected.insert(patch) } else { state.selected.remove(patch) }
                        if v, let other = patch.excludes { state.selected.remove(other) }   // e.g. albums vs composers
                        state.customPictures[patch] = nil
                        state.ownPicture.remove(patch)
                        state.mirrored.remove(patch)
                        state.flashed = nil
                    }
                    state.schedulePlan()
                }))
                .toggleStyle(.switch)
                .labelsHidden()
                .disabled(state.isCustom(patch))
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 12)
    }

    /// Easter egg: switch the boot logo on as Apple's logo mirrored left-right (patch.py --logo-image mirror).
    /// Asks for the name of a free rename (e.g. Podcasts → your own), up to 8 characters.
    private func askName() {
        let alert = NSAlert()
        alert.messageText = "Name for \(patch.nameWhat)"
        alert.informativeText = "Up to \(patch.nameMax) characters: letters, digits, spaces and & ' ! + . -"
        let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 220, height: 24))
        let current = state.chosenName(patch)
        field.stringValue = current == patch.originalName ? "" : current
        alert.accessoryView = field
        alert.addButton(withTitle: "Rename")
        alert.addButton(withTitle: "Cancel")
        alert.window.initialFirstResponder = field
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        let name = field.stringValue.trimmingCharacters(in: .whitespaces)
        guard AppState.validName(name, max: patch.nameMax), name != patch.originalName else {
            state.alert = AppState.AlertInfo(title: "That name doesn't fit",
                                             message: "Use 1 to \(patch.nameMax) letters, digits, spaces or & ' ! + . -")
            return
        }
        withAnimation(.snappy(duration: 0.2)) {
            state.customNames[patch] = name
            state.selected.insert(patch)
            state.flashed = nil
        }
        state.schedulePlan()
    }

    private func mirror() {
        withAnimation(.snappy(duration: 0.2)) {
            state.customPictures[patch] = nil
            state.mirrored.insert(patch)
            state.ownPicture.insert(patch)
            state.selected.insert(patch)
            state.flashed = nil
        }
        state.schedulePlan()
    }

    /// Ask for a BMP of the right size; on success the change is switched on with that file.
    private func choose() {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.bmp]
        panel.allowsMultipleSelection = false
        panel.canChooseDirectories = false
        let size = patch.pictureSize(on: state.model)
        panel.message = "Choose a \(size.width)×\(size.height) BMP picture"
        guard panel.runModal() == .OK, let url = panel.url else { return }
        guard let (w, h) = bmpSize(url), (w, h) == (size.width, size.height) else {
            state.alert = AppState.AlertInfo(title: "This picture doesn't fit",
                                    message: "Choose a BMP of exactly \(size.width)×\(size.height) pixels (16- or 24-bit).")
            return
        }
        withAnimation(.snappy(duration: 0.2)) {
            state.customPictures[patch] = url
            state.mirrored.remove(patch)
            state.previewMode = patch.previewMode
            state.ownPicture.insert(patch)
            state.selected.insert(patch)
            state.flashed = nil
        }
        state.schedulePlan()
    }

    /// Width and height from a BMP header, or nil when it isn't a BMP.
    private func bmpSize(_ url: URL) -> (Int, Int)? {
        guard let d = try? Data(contentsOf: url), d.count >= 26, d[0] == 0x42, d[1] == 0x4D else { return nil }
        func i32(_ o: Int) -> Int32 { d.subdata(in: o..<o + 4).withUnsafeBytes { $0.loadUnaligned(as: Int32.self) } }
        return (Int(i32(18)), Int(abs(i32(22))))
    }
}

// MARK: - Apply, progress and result (the bar at the bottom)

struct ActionBar: View {
    @Environment(AppState.self) private var state
    @State private var confirm = false
    @State private var guide = false
    /// The recovery guide is shown before the first Apply on this Mac.
    @AppStorage("recoveryGuideSeen") private var guideSeen = false

    var body: some View {
        VStack(spacing: 0) {
            Divider()
            Group {
                if state.working {
                    progress
                } else if state.flashed != nil && state.selectionIsInstalled {
                    success
                } else {
                    idle
                }
            }
            .padding(.horizontal, 24)
            .padding(.vertical, 14)
            .frame(minHeight: 64)
            .animation(.snappy, value: state.working)
        }
        .background(.bar)
        .sheet(isPresented: $guide) {
            RecoveryGuideSheet(model: state.model) { go in
                guide = false
                if go {
                    guideSeen = true
                    Task { try? await Task.sleep(for: .milliseconds(350)); confirm = true }
                }
            }
        }
        .confirmationDialog(confirmTitle, isPresented: $confirm) {
            Button(state.selected.isEmpty ? "Remove All Changes" : "Apply") { Task { await state.apply() } }
        } message: {
            Text(confirmMessage)
        }
    }

    private var confirmTitle: String {
        let name = state.device?.volumeName.map { "“\($0)”" } ?? "your iPod"
        return state.selected.isEmpty ? "Remove all changes from \(name)?" : "Apply your changes to \(name)?"
    }
    private var confirmMessage: String {
        (state.passwordApproved ? "" : "macOS asks for your Mac password. ")
            + "Keep the iPod connected until Clickwheel is done. Your music isn't touched."
            + (state.movesLayout ? "\n\nThe Now Playing menu, dark mode and Albums → Releases are new (beta). Clickwheel makes room on the iPod: this takes about a minute. "
               + "If the iPod doesn't start afterwards, hold Menu + Select to restart it, then Select + Play for disk mode, "
               + "and Apply again with them off." : "")
    }

    // Idle: just the Apply button (a firmware file: Save for Another Mac).
    private var idle: some View {
        HStack(spacing: 16) {
            if state.deviceSyncing {           // (Apply is off meanwhile: it would unmount the iPod)
                HStack(spacing: 10) {
                    ProgressView().controlSize(.small)
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Finder is syncing this iPod").font(.headline)
                        Text("Clickwheel waits until the sync is done.").font(.callout).foregroundStyle(.secondary)
                    }
                }
            }
            Spacer()
            if state.firmwareFile != nil {
                Text("A firmware file: the iPod is changed on the Mac it connects to.")
                    .font(.callout).foregroundStyle(.secondary)
                Button {
                    Task { await state.saveForAnotherMac() }
                } label: {
                    Text("Save for Another Mac…").frame(minWidth: 90)
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.large)
                .keyboardShortcut(.defaultAction)
                .disabled(!state.canApply || state.busy != nil || state.addingMix)
            } else {
            Button {
                if guideSeen { confirm = true } else { guide = true }
            } label: {
                Text("Apply").frame(minWidth: 90)
            }
            .buttonStyle(.borderedProminent)
            .controlSize(.large)
            .keyboardShortcut(.defaultAction)
            .disabled(!state.canApply)
            }
        }
    }

    // Working: the stages as a row, the current one with a progress bar.
    private var progress: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 6) {
                ForEach(Array(state.stages.enumerated()), id: \.element) { i, s in
                    let cur = state.stages.firstIndex(of: state.stage ?? s) ?? 0
                    if i > 0 { Image(systemName: "chevron.right").font(.system(size: 9, weight: .semibold)).foregroundStyle(.tertiary) }
                    HStack(spacing: 5) {
                        if i < cur {
                            Image(systemName: "checkmark.circle.fill").foregroundStyle(Theme.phosphor)
                        } else if i == cur {
                            ProgressView().controlSize(.mini)
                        } else {
                            Image(systemName: "circle").foregroundStyle(.tertiary)
                        }
                        Text(s.rawValue)
                            .fontWeight(i == cur ? .semibold : .regular)
                            .foregroundStyle(i <= cur ? .primary : .secondary)
                    }
                }
                Spacer()
            }
            .font(.callout)
            ProgressView(value: state.progress ?? 0)
                .opacity(state.progress == nil ? 0.3 : 1)
            Text(state.busy == "Waiting for your Mac password" ? "Type your Mac password in the dialog." : (state.busy.map { $0 + "…" } ?? " ") + "  Keep the iPod connected.")
                .font(.caption).foregroundStyle(.secondary)
        }
    }

    // Done: verified. Ejecting lets the iPod restart by itself with the new menus.
    private var success: some View {
        HStack(spacing: 14) {
            Image(systemName: "checkmark.circle.fill").font(.system(size: 30)).foregroundStyle(Theme.phosphor)
            VStack(alignment: .leading, spacing: 3) {
                Text(state.selected.isEmpty ? "Done. Your iPod has Apple's original software again." : "Done. Your changes are on the iPod.").font(.headline)
                Text(state.lastWriteMovedLayout
                     ? "Eject it, then restart it once: hold Menu + Select until the Apple logo appears."
                     : "Eject it to finish. It then restarts by itself.")
                    .font(.callout).foregroundStyle(.secondary)
            }
            Spacer()
            Button("Eject", systemImage: "eject.fill") { Task { await state.eject() } }
                .buttonStyle(.borderedProminent)
                .controlSize(.large)
                .keyboardShortcut(.defaultAction)
        }
    }
}

// MARK: - Details window (technical; for people who want to see exactly what happens)

struct DetailsView: View {
    var body: some View {
        TabView {
            TechnicalView().tabItem { Text("Details") }
            ConsolePage().tabItem { Text("Log") }
        }
        .frame(minWidth: 640, minHeight: 520)
    }
}

struct TechnicalView: View {
    @Environment(AppState.self) private var state

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                Card(title: "iPod", symbol: "ipod") {
                    if let d = state.device {
                        SpecRow(key: "model", value: d.model?.displayName ?? "not supported")
                        SpecRow(key: "board", value: d.board ?? "— (SysInfo not readable)")
                        SpecRow(key: "model no.", value: d.modelNumber ?? "—")
                        SpecRow(key: "firmware", value: [d.firmwareVersion, d.buildVersion.map { "build " + $0 }].compactMap { $0 }.joined(separator: " · ").ifEmpty("—"))
                        SpecRow(key: "partition", value: "/dev/\(d.partition) · Apple_MDFW · \(d.partitionSize >> 20) MiB")
                        SpecRow(key: "volume", value: d.mountPoint ?? "not mounted")
                    } else {
                        Text("No iPod connected.").foregroundStyle(.secondary)
                    }
                }
                if state.device?.model != nil { DeviceStateCard() }
                Card(title: "Firmware on this Mac", symbol: "externaldrive") {
                    if let c = state.check, c.ok, let u = state.current {
                        SpecRow(key: "file", value: u.path.replacingOccurrences(of: NSHomeDirectory(), with: "~"))
                        SpecRow(key: "sha256", value: c.sha256 ?? "?")
                        if let i = state.currentInfo {
                            SpecRow(key: "from", value: (i.source == "write" ? "written and verified" : "read from the iPod") + " · " + i.date.formatted(date: .abbreviated, time: .shortened))
                        }
                        SpecRow(key: "changes in it", value: state.patchIDs.filter { c.patches?[$0.rawValue]?.state == "applied" }.map(\.rawValue).joined(separator: " + ").ifEmpty("none"))
                        if let stock = c.osos?.stock {
                            SpecRow(key: "osos vs Apple original", value: stock ? "identical" : "differs", valueColor: stock ? Theme.phosphor : .secondary)
                        }
                        HStack {
                            Button("Show in Finder", systemImage: "folder") { NSWorkspace.shared.activateFileViewerSelecting([u]) }
                            Spacer()
                        }
                        .controlSize(.small)
                    } else {
                        Text("Nothing yet. Clickwheel reads the iPod when you press Apply or Check, and keeps its firmware here.").foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                if let c = state.check, let plan = state.plan, let changes = plan.changes {
                    Card(title: "Planned change · \(state.selectionFlags.joined(separator: " "))", symbol: "number") {
                        PartitionMap(size: c.part_size ?? state.model?.partitionSize ?? 1, images: c.images ?? [],
                                     marks: (plan.sectors ?? []).filter { $0 != (c.checksum_offset ?? 0) / (plan.sector_size ?? 512) * (plan.sector_size ?? 512) },
                                     checksumOffset: c.checksum_offset)
                        Text("\(plan.changed_bytes ?? 0) bytes · \(plan.sectors?.count ?? 0) sectors (compared with what's on the iPod)")
                            .font(Theme.monoSmall).foregroundStyle(.secondary)
                        if !changes.isEmpty { HexDiff(changes: changes) }
                        Divider()
                        SpecRow(key: "osos checksum @ \(hex(c.checksum_offset ?? 0x421C, width: 4))",
                                value: "\(hex32(c.osos?.checksum ?? 0)) → \(hex32(plan.new_checksum ?? 0))", valueColor: Theme.phosphor)
                        if let s = plan.result_stock {
                            SpecRow(key: "result vs Apple stock", value: s ? "identical" : "differs", valueColor: s ? Theme.phosphor : .secondary)
                        }
                    }
                }
                Card(title: "If something goes wrong", symbol: "lifepreserver") {
                    RecoveryTips()
                }
                Card(title: "Problems", symbol: "ladybug") {
                    HStack {
                        Button("Copy Diagnostics", systemImage: "doc.on.doc") { state.copyDiagnostics() }
                        Link("Report a Problem on GitHub", destination: AppState.issuesURL)
                        Spacer()
                    }
                    .controlSize(.small)
                    Text("Diagnostics contain your iPod's model and software version and Clickwheel's recent log, without its serial number or name. Paste them into the report.")
                        .font(.caption).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .padding(20)
        }
    }
}

/// Options… for the Music menu order: drag the rows into place.
struct MusicOrder: View {
    @Environment(AppState.self) private var state

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("Music menu").font(.headline)
            Text("Drag the items into the order you want. Untick an item to hide it.")
                .font(.callout).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            List {
                ForEach(state.musicOrder, id: \.self) { id in
                    row(id, shown: true)
                }
                .onMove { state.moveMusicRows(from: $0, to: $1) }
                if !state.musicHidden.isEmpty {
                    Section("Hidden") {
                        ForEach(state.musicHidden, id: \.self) { id in row(id, shown: false) }
                    }
                }
            }
            .frame(height: 360)
            HStack {
                Button("Apple's Order") { state.musicOrderChosen = state.musicRows; state.moveMusicRows(from: [], to: 0) }
                Button("Swap Artists and \(state.musicRowLabel("composers"))") {
                    state.musicOrderChosen = state.defaultMusicOrder; state.moveMusicRows(from: [], to: 0)
                }
            }
            .controlSize(.small)
            // always there (invisible when it doesn't apply): the panel keeps its size, so macOS doesn't move it
            let pending = state.selected.contains(.musicorder) && (state.musicOrderOnIPod ?? state.musicRows) != state.musicOrder
            Text("Apply puts this order on the iPod.").font(.caption).foregroundStyle(.tertiary)
                .opacity(pending ? 1 : 0)
        }
        .padding(16)
        .frame(width: 300)
    }

    private func row(_ id: String, shown: Bool) -> some View {
        HStack {
            Toggle("", isOn: Binding(get: { shown }, set: { state.setMusicRow(id, shown: $0) }))
                .toggleStyle(.checkbox).labelsHidden()
                .disabled(shown && state.musicOrder.count == 1)          // the last one stays shown
                .help(shown ? "Hide \(state.musicRowLabel(id)) in the Music menu" : "Show \(state.musicRowLabel(id)) again")
            Text(state.musicRowLabel(id)).foregroundStyle(shown ? .primary : .secondary)
            if id == "compilations" || id == "radio" {
                Text(id == "radio" ? "only with the radio remote" : "only when you have compilations")
                    .font(.caption).foregroundStyle(.tertiary)
            }
            Spacer()
            if shown { Image(systemName: "line.3.horizontal").foregroundStyle(.tertiary) }
        }
    }
}

/// Options… for the Now Playing menu: which rows it shows (at least one).
struct NowPlayingRows: View {
    @Environment(AppState.self) private var state

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("Now Playing menu").font(.headline)
            Text("Hold the center button on Now Playing. Show these options:")
                .font(.callout).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            ForEach(state.npRowIDs, id: \.self) { id in
                let rows = state.npRows
                Toggle(state.npRowLabel(id), isOn: Binding(
                    get: { rows.contains(id) },
                    set: { state.setNPRow(id, $0) }))
                    .disabled(rows == [id])                 // the last one stays on
            }
            // always there (invisible when it doesn't apply): the panel keeps its size, so macOS doesn't move it
            Text("Apply puts these on the iPod.").font(.caption).foregroundStyle(.tertiary)
                .opacity(state.npRowsOnIPod.map { $0 != state.npRows } == true ? 1 : 0)
        }
        .padding(16)
        .frame(width: 300)
    }
}

/// What to do when something goes wrong: in the Details window and in the guide before the first Apply.
struct RecoveryTips: View {
    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Label("**Undo:** switch everything off and press Apply. That puts Apple's original software back.", systemImage: "arrow.uturn.backward")
            Label("**An install didn't finish** (for example, the cable came out): connect the iPod again and press Apply; Clickwheel completes it. After a bigger change (one that makes room on the iPod) it may not start until then: use disk mode, below.", systemImage: "arrow.clockwise")
            Label("**The iPod doesn't start:** hold **Menu + Select** until the Apple logo appears (that restarts it). Then immediately hold **Select + Play** until “Do not disconnect” or “Disk Mode” appears. Connect it to the Mac and switch everything off, then press Apply.", systemImage: "power")
            Label("**Last resort:** restore the iPod in Finder. That reinstalls Apple's software but **erases the music** on it.", systemImage: "exclamationmark.triangle")
        }
        .font(.callout)
        .fixedSize(horizontal: false, vertical: true)
    }
}

/// Shown before the first Apply on this Mac: what can go wrong and how to get back.
struct RecoveryGuideSheet: View {
    var model: IPodModel?
    var done: (Bool) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack(spacing: 12) {
                Image(systemName: "lifepreserver").font(.system(size: 30)).foregroundStyle(Theme.amber)
                Text("Before you change your iPod").font(.title2.weight(.semibold))
            }
            Text("Clickwheel changes the iPod's own software. It checks everything first, writes only what changes and reads it back, and your music isn't touched. Still, read how to get back if something goes wrong. You can find this again under Help ▸ If Something Goes Wrong.")
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            RecoveryTips()
                .padding(14)
                .background(.background.secondary, in: RoundedRectangle(cornerRadius: 10, style: .continuous))
            Text("Keep the iPod connected while Clickwheel works (it keeps your Mac awake). You use Clickwheel at your own risk; it is not made by or affiliated with Apple.")
                .font(.callout).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            HStack {
                Spacer()
                Button("Cancel") { done(false) }.keyboardShortcut(.cancelAction)
                Button("Continue") { done(true) }.keyboardShortcut(.defaultAction).buttonStyle(.borderedProminent)
            }
        }
        .padding(24)
        .frame(width: 520)
    }
}

extension String {
    func ifEmpty(_ s: String) -> String { isEmpty ? s : self }
}

// MARK: - Log

struct ConsolePage: View {
    @Environment(AppState.self) private var state

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Text("\(state.log.count) lines · also in ~/Library/Logs/Clickwheel.log").font(Theme.monoSmall).foregroundStyle(.secondary)
                Spacer()
                Button("Copy", systemImage: "doc.on.doc") {
                    let text = state.log.map { "[\($0.time.formatted(date: .omitted, time: .standard))] \($0.kind == .cmd ? "$ " : "")\($0.text)" }.joined(separator: "\n")
                    NSPasteboard.general.clearContents()
                    NSPasteboard.general.setString(text, forType: .string)
                }
                Button("Clear", systemImage: "trash") { state.log.removeAll() }
            }
            .controlSize(.small)
            .padding(10)
            Divider()
            ScrollViewReader { proxy in
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 2) {
                        ForEach(state.log) { l in
                            HStack(alignment: .firstTextBaseline, spacing: 8) {
                                Text(l.time.formatted(.dateTime.hour(.twoDigits(amPM: .omitted)).minute(.twoDigits).second(.twoDigits)))
                                    .foregroundStyle(.white.opacity(0.3))
                                Text(prefix(l.kind)).foregroundStyle(color(l.kind).opacity(0.8))
                                Text(l.text).foregroundStyle(color(l.kind)).textSelection(.enabled)
                            }
                            .id(l.id)
                        }
                    }
                    .font(Theme.monoSmall)
                    .padding(12)
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                .background(Color(red: 0.05, green: 0.07, blue: 0.06))
                .onChange(of: state.log.count) { _, _ in
                    if let last = state.log.last { proxy.scrollTo(last.id, anchor: .bottom) }
                }
            }
        }
    }

    private func prefix(_ k: LogLine.Kind) -> String {
        switch k { case .cmd: return "$"; case .ok: return "✓"; case .err: return "✗"; case .info: return "·"; case .out: return " " }
    }
    private func color(_ k: LogLine.Kind) -> Color {
        switch k {
        case .cmd: return .white
        case .ok: return Theme.phosphorOnDark
        case .err: return Color(red: 1, green: 0.42, blue: 0.4)
        case .info: return .white.opacity(0.55)
        case .out: return Theme.phosphorOnDark.opacity(0.75)
        }
    }
}

extension View {
    /// A soft fade under the title bar instead of a title bar band with a line (macOS 26 and later
    /// show that band over a scroll view, e.g. when the pointer is over the title bar).
    @ViewBuilder func noTopScrollEdgeEffect() -> some View {
        if #available(macOS 26, *) {
            self.scrollEdgeEffectStyle(.soft, for: .top)
        } else {
            self
        }
    }

    /// The title bar: on macOS 26 and later its own Liquid Glass (the list blurs softly under it as it
    /// scrolls, user 2026-12-08: it ran through the title); before, no background (the content shows through).
    @ViewBuilder func hiddenToolbarBackground() -> some View {
        if #available(macOS 26, *) {
            self.toolbarBackgroundVisibility(.automatic, for: .windowToolbar)
        } else if #available(macOS 15, *) {
            self.toolbarBackgroundVisibility(.hidden, for: .windowToolbar)
        } else {
            self.toolbarBackground(.hidden, for: .windowToolbar)
        }
    }
}

/// Clickwheel ▸ Settings: which playlists become Mixes.
struct MixSettings: View {
    @Environment(AppState.self) private var state
    @Environment(Updater.self) private var updater
    @State private var prefix = ""
    @State private var askOff = false

    var body: some View {
        @Bindable var state = state
        Form {
            Section {
                @Bindable var updater = updater
                Toggle("Check for new versions when Clickwheel opens", isOn: $updater.automaticallyChecks)
                    .disabled(!updater.enabled)
                Toggle("Download and install them automatically", isOn: $updater.automaticallyInstalls)
                    .disabled(!updater.enabled || !updater.automaticallyChecks)
                Text("Clickwheel reads the list of versions on its website. A new version shows its release notes and installs with one click (it waits while Clickwheel is writing to an iPod). Nothing about you or your iPod is sent.")
                    .font(.callout).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            } header: {
                Text("Updates")
            }
            Section {
                Toggle("Mixes: for DJ sets and recorded mixes", isOn: Binding(
                    get: { state.mixesEnabled },
                    set: { on in
                        if on { state.mixesEnabled = true }
                        else if state.mixesOnIPod { askOff = true }
                        else { state.mixesEnabled = false }
                    }))
                    .disabled(state.musicBlocked || state.addingMix)
                    .confirmationDialog("Turn off Mixes?", isPresented: $askOff) {
                        Button("Turn Off Mixes") { Task { await state.turnOffMixes() } }
                        Button("Cancel", role: .cancel) {}
                    } message: {
                        Text("Your mixes go back into their playlists as songs, and after Apply the menu is called Podcasts again.")
                    }
                if state.mixesEnabled, let m = state.model, !state.mixesAvailable {
                    Label("Your \(m.displayName) doesn't support Mixes: the iPod 4th generation, photo / color and Video do.", systemImage: "info.circle")
                        .font(.callout).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Text("Long recordings, like DJ sets or radio shows, get their own menu on the iPod instead of getting lost among your songs. Each playlist named mix_… becomes a series, with its mixes numbered in playlist order and resumed where you left off, as podcasts are. On the iPod 4th generation, photo / color and Video.")
                    .font(.callout).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if state.mixesEnabled {
            Section {
                TextField("Playlist prefix", text: $prefix, prompt: Text("mix_"))
                    .onSubmit(save)
                Text("Playlists in Music whose name starts with this become series under Mixes (any capitals). For example, with “\(prefix.isEmpty ? "mix_" : prefix)” the playlist “\(prefix.isEmpty ? "mix_" : prefix)Summer” becomes the series “Summer”. After converting, the playlists themselves are hidden on the iPod.")
                    .font(.callout).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                Toggle("Make Mixes automatically when the iPod connects", isOn: $state.autoMixies)
                Text("After a sync in Finder your mixes are songs again. With this on, Clickwheel turns them back into Mixes as soon as the sync is done (not while it's waiting for you to sync after Prepare for Sync).")
                    .font(.callout).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            } header: {
                Text("Mixes")
            }
            Section {
                Label("**Episode number:** by date, the oldest is #1, so the numbers follow the order the iPod lists them in (newest first). Mixes with the same date are numbered in their playlist's order.", systemImage: "number")
                Label("**Date:** put it in the song's comments in Music (Get Info ▸ Details), as the iPod shows dates: mm/dd/yyyy, for example 10/29/2026. Without it, the date you added the song to Music.", systemImage: "calendar")
                Label("**Syncing:** press **Prepare for Sync** in Clickwheel first, then sync in Finder, then Make Mixes (or the option above). Without it, Finder copies every mix again. Clickwheel keeps the list Prepare puts back on the iPod itself (a hidden folder), so it works on any Mac.", systemImage: "arrow.triangle.2.circlepath")
                Label("**Turn off** “Automatically sync when this iPod is connected” in Finder (select the iPod, General), so Finder waits until you've pressed Prepare for Sync.", systemImage: "exclamationmark.triangle")
            } header: {
                Text("How it works")
            }
            .font(.callout)
            }
        }
        .formStyle(.grouped)
        .frame(width: 460)
        .onAppear { prefix = state.mixPrefix }
        .onDisappear(perform: save)
    }

    private func save() {
        let p = prefix.trimmingCharacters(in: .whitespaces)
        if !p.isEmpty && p != state.mixPrefix { state.mixPrefix = p }
    }
}
