import Foundation

/// A supported iPod model. Mirrors MODELS in scripts/patch.py and the scripts in scripts/.
enum IPodModel: String, CaseIterable, Identifiable, Codable {
    /// iPod 1st generation (scroll wheel, FireWire only): only as a firmware file, changed on another Mac.
    case g1 = "1g"
    case g4 = "4g"
    case photo = "photo"
    case g5 = "5g"
    /// iPod Video 5.5th gen: the 5G's firmware, laid out in 2048-byte sectors (160 MiB partition).
    case g55 = "55g"
    /// iPod nano 1st gen: a 64 MiB partition like the 5G's, told apart by its USB product ID (4618).
    case nano = "nano"

    var id: String { rawValue }
    /// The models Clickwheel finds when they're connected (the 1st generation only as a firmware file).
    static var connectable: [IPodModel] { allCases.filter { $0 != .g1 } }
    /// Either iPod Video (5G or 5.5G): same firmware, screen and tweaks.
    var isVideo: Bool { self == .g5 || self == .g55 }

    var displayName: String {
        switch self {
        case .g1: return "iPod (1st generation)"
        case .g4: return "iPod 4th generation"
        case .photo: return "iPod photo / color"
        case .g5: return "iPod Video (5th gen)"
        case .g55: return "iPod Video (5.5th gen)"
        case .nano: return "iPod nano (1st gen)"
        }
    }

    var board: String {
        switch self {
        case .g1: return "iPod"
        case .g4: return "iPod Q21"
        case .photo: return "iPod P98"
        case .g5, .g55: return "iPod Video"
        case .nano: return "iPod nano"
        }
    }

    var firmware: String {
        switch self {
        case .g1: return "1.5"
        case .g4: return "3.1.1"
        case .photo: return "1.2.1 (4.2.1)"
        case .g5, .g55: return "osos 0x735A00"
        case .nano: return "osos 0x54EF30"
        }
    }

    var partitionSize: Int { self == .g55 ? 167_772_160 : self == .g5 || self == .nano ? 67_108_864 : 33_554_432 }
    var backupFile: String {
        switch self {
        case .g1: return "ipod1g_fw_backup.bin"
        case .g4: return "ipod_fw_backup.bin"
        case .photo: return "ipodphoto_fw_backup.bin"
        case .g5: return "ipod5g_fw_backup.bin"
        case .g55: return "ipod55g_fw_backup.bin"
        case .nano: return "ipodnano_fw_backup.bin"
        }
    }
    var patchedFile: String {
        switch self {
        case .g1: return "ipod1g_fw_patched.bin"
        case .g4: return "ipod_fw_patched.bin"
        case .photo: return "ipodphoto_fw_patched.bin"
        case .g5: return "ipod5g_fw_patched.bin"
        case .g55: return "ipod55g_fw_patched.bin"
        case .nano: return "ipodnano_fw_patched.bin"
        }
    }
    var colorScreen: Bool { self != .g4 && self != .g1 }
    /// Screen height in pixels (to show pictures at their real size on the preview).
    var screenHeight: CGFloat { isVideo ? 240 : self == .photo ? 176 : self == .nano ? 132 : 128 }
    /// Tested on a real device by the project.
    var deviceTested: Bool { true }
}

/// What the iPod preview next to the switches shows.
enum PreviewMode: String, CaseIterable, Identifiable {
    case menus = "Menus", startup = "Startup", connected = "Connected"
    var id: String { rawValue }
    /// The change whose picture this screen shows.
    var patch: PatchID? { self == .startup ? .logo : self == .connected ? .dnd : nil }
}

enum PatchID: String, CaseIterable, Identifiable {
    case labels, composers, albums, producers, releases, tracks, mixes, audiobooks, catalog, title, logo, dnd, volume, clicker, npmenu, musicorder
    var id: String { rawValue }
    /// Offered for this model? The boot logo and the DnD picture exist for the iPod photo / color and the iPod Video.
    func available(on model: IPodModel?) -> Bool {
        switch self {
        case .logo: return model == .photo || model == .nano || model?.isVideo == true
        case .dnd: return model == .photo || model?.isVideo == true
        case .mixes: return model != nil && model != .nano
        case .clicker: return model?.isVideo == true
        case .musicorder: return model?.isVideo == true || model == .g4 || model == .g1
        case .releases: return model?.isVideo == true || model == .g4 || model == .g1   // (in the extension)
        case .catalog: return model?.isVideo == true || model == .g4    // (the 4G's: in the extension)
        case .npmenu: return model?.isVideo == true || model == .g4 || model == .g1   // (the 1G: Apple's own rows only)
        case .albums: return model != nil       // (where patch.py has it: 4G, photo, Video)
        default: return true
        }
    }
    /// Changes the same bytes as another switch, with another behaviour: turning one on turns the other off.
    var excludes: PatchID? { self == .albums ? .composers : self == .composers ? .albums : nil }
    /// Advanced (menus reordered and renamed, browsing by label and producer, mixes): listed below the
    /// changes most people want, in a section of its own that starts collapsed (user, 2026-12-08).
    var organising: Bool { [.musicorder, .labels, .mixes, .producers, .releases, .tracks, .albums, .composers, .catalog, .title, .audiobooks].contains(self) }
    /// The order of the switches in the app (dark mode, not a PatchID, comes second: Pages.swift).
    static let displayOrder: [PatchID] = [.npmenu, .clicker, .volume, .logo, .dnd,
                                          .musicorder, .labels, .producers, .releases, .tracks, .mixes, .albums, .composers, .catalog,
                                          .title, .audiobooks]
    /// Not yet proven on this model: a badge next to the switch (the README and the site say the same).
    func caution(on model: IPodModel?) -> String? {
        switch self {
        case .npmenu: return "Beta"
        case .composers, .title: return model == .g1 ? "Not tested on an iPod yet" : nil
        case .volume: return model == .photo ? "Not tested on an iPod yet" : nil
        case .catalog: return model == .g4 ? "Not tested on an iPod yet" : nil
        case .releases: return model?.isVideo == true ? "Not tested on an iPod yet" : nil
        case .tracks: return model == .g1 ? nil : "Not tested on an iPod yet"
        default: return nil
        }
    }
    /// A rename with a name the user picks (Option-click asks for it; the default is "Mixes").
    var freeName: Bool { self == .mixes || self == .title || self == .audiobooks }
    /// A free name's original text, its longest name, and the name it gets without one picked (nil: ask).
    var originalName: String { self == .title ? "iPod" : self == .audiobooks ? "Audiobooks" : "Podcasts" }
    var nameMax: Int { self == .title ? 7 : self == .audiobooks ? 10 : 8 }
    var defaultName: String? { self == .mixes ? "Mixes" : self == .audiobooks ? "Mixies" : nil }
    /// What the free name renames, for the name dialog.
    var nameWhat: String { self == .title ? "the main menu title" : self == .audiobooks ? "the Audiobooks menu" : "the Podcasts menu" }
    /// The picture Clickwheel brings for this change when you don't pick your own (relative to the
    /// scripts' folder, which is where patch.py runs): a drawing of an iPod with its cable.
    var bundledPicture: String? { self == .dnd ? "scripts/pictures/dnd.bmp" : nil }
    /// The preview screen that shows this change.
    var previewMode: PreviewMode { self == .logo ? .startup : self == .dnd ? .connected : .menus }
    /// Option-click on the switch uses your own picture instead (the boot logo on the iPod photo and Video).
    func ownPictureOptional(on model: IPodModel?) -> Bool {
        (self == .logo && (model == .photo || model == .nano || model?.isVideo == true)) || (self == .dnd && (model == .photo || model?.isVideo == true))
    }
    /// Size of the BMP this change takes: the boot logo is 78×100 on the iPod photo, 62×78 on the iPod Video.
    func pictureSize(on model: IPodModel?) -> (width: Int, height: Int) {
        self == .logo ? (model?.isVideo == true || model == .nano ? (62, 78) : (78, 100)) : (100, 100)
    }
    /// patch.py option that takes the picture file (or "keep").
    var pictureFlag: String { self == .logo ? "--logo-image" : flag }
    var title: String {
        switch self {
        case .labels: return "Genres → Labels"
        case .composers: return "Label → Composers"
        case .albums: return "Label → Albums"
        case .producers: return "Composers → Producers"
        case .releases: return "Albums → Releases"
        case .tracks: return "Songs → Tracks"
        case .mixes: return "Podcasts → Mixes"
        case .catalog: return "Label albums by catalog number"
        case .audiobooks: return "Audiobooks → Mixies"
        case .title: return "Main menu title"
        case .logo: return "Apple logo upside down"
        case .dnd: return "Own “Do not disconnect” picture"
        case .volume: return "No volume limit"
        case .clicker: return "Clicker: Speaker / Headphones"
        case .npmenu: return "Now Playing menu"
        case .musicorder: return "Music menu order"
        }
    }
    var flag: String { "--\(rawValue)" }
    var symbol: String {
        switch self {
        case .labels: return "tag"
        case .composers: return "arrow.triangle.branch"
        case .albums: return "square.stack"
        case .producers: return "slider.horizontal.3"
        case .releases: return "opticaldisc"
        case .tracks: return "music.note"
        case .mixes: return "waveform"
        case .catalog: return "number"
        case .audiobooks: return "book"
        case .title: return "character.cursor.ibeam"
        case .logo: return "apple.logo"
        case .dnd: return "photo"
        case .volume: return "speaker.wave.3"
        case .clicker: return "hifispeaker"
        case .npmenu: return "list.bullet.circle"
        case .musicorder: return "arrow.up.arrow.down"
        }
    }
    /// Plain-language wording for the main window.
    var plainTitle: String {
        switch self {
        case .labels: return "Rename Genres to Labels"
        case .composers: return "Open a label to see its composers"
        case .albums: return "Open a label to see its albums"
        case .producers: return "Rename Composers to Producers"
        case .releases: return "Rename Albums to Releases"
        case .tracks: return "Rename Songs to Tracks"
        case .mixes: return "Rename Podcasts to Mixes"
        case .catalog: return "List a label's albums by catalog number"
        case .audiobooks: return "Rename Audiobooks to Mixies"
        case .title: return "Rename the main menu title"
        case .logo: return "Flip the Apple logo upside down"
        case .dnd: return "Show a new “Do not disconnect” picture"
        case .volume: return "Remove the volume limit"
        case .clicker: return "Choose where the clicker sounds"
        case .npmenu: return "Hold Center on Now Playing for a menu"
        case .musicorder: return "Reorder the Music menu"
        }
    }
    var plainBlurb: String {
        switch self {
        case .labels: return "For collections sorted by record label."
        case .composers: return "Picking a label (or genre) lists its composers, then albums, then songs. Normally it lists artists."
        case .albums: return "Picking a label (or genre) lists all its albums straight away. Normally it lists artists first."
        case .producers: return "For people who keep the producer in the Composer field."
        case .releases: return "Albums are called Releases in the menus, and Browse Album in the Now Playing menu becomes Browse Release."
        case .tracks: return "Songs are called Tracks in the menus, also Shuffle Tracks and All Tracks."
        case .mixes: return "Playlists in Music named mix_… become series there: press Make Mixes after syncing."
        case .catalog: return "Under Labels, albums are listed by the catalog number in their name, like Unity [AL040]: the first release first. Albums and Artists stay A–Z."
        case .title: return "The main menu's title says your own text instead of iPod. Turn it on to choose it (up to 7 characters)."
        case .audiobooks: return "The Audiobooks menu is called Mixies (or a name you choose)."
        case .logo: return "The Apple logo shown while the iPod starts up is upside down."
        case .dnd: return "Shown while the iPod is connected to the Mac: a drawing of an iPod with its cable, instead of Apple's picture."
        case .volume: return "Lifts the built-in (European) maximum volume. Then raise Settings → Volume Limit. Loud music can damage your hearing."
        case .clicker: return "Settings → Clicker also offers Speaker (only the iPod's own speaker, not in your headphones) and Headphones."
        case .musicorder: return "Put the Music menu's items in your own order, and hide the ones you don't use."
        case .npmenu: return "Browse the song's album, artist, composer or label, change Shuffle or Repeat, set the Sleep Timer, or add the song to On-The-Go."
        }
    }
    var shortName: String {
        switch self {
        case .labels: return "Labels"
        case .composers: return "Composers per label"
        case .albums: return "Albums per label"
        case .producers: return "Producers"
        case .releases: return "Releases"
        case .tracks: return "Tracks"
        case .mixes: return "Mixes"
        case .catalog: return "Catalog order"
        case .audiobooks: return "Mixies"
        case .title: return "Own title"
        case .logo: return "Upside-down logo"
        case .dnd: return "Own Do not disconnect picture"
        case .volume: return "No volume limit"
        case .clicker: return "Clicker choices"
        case .npmenu: return "Now Playing menu"
        case .musicorder: return "Music menu order"
        }
    }
    var blurb: String {
        switch self {
        case .labels: return "Renames the English Genres menu to Labels (5 strings, same length)."
        case .composers: return "Picking a label opens its Composers instead of its Artists (1 bytecode operand)."
        case .albums: return "Picking a label opens its albums: the label's script handler (66 bytes) resets the selections, selects the label and opens the album list. Replaces “Label → Composers”."
        case .producers: return "Renames the English Composers menu to Producers (5 strings, same length)."
        case .releases: return "Renames the English Albums menus to Releases (the Music menu, the main menu, Settings › Main Menu, Shuffle, All Albums). Longer than Apple's strings, so they live in the extension: osos longer, the images after it moved."
        case .tracks: return "Renames the English Songs menus to Tracks (9 strings in place: Songs had room for one more letter; Settings › Main Menu's indented one gets a shorter indent)."
        case .mixes: return "Renames the English Podcasts menus to Mixes (4 strings, ended early with NULs; Video Podcasts stays)."
        case .audiobooks: return "Renames the English Audiobooks menus (4 strings, ended early with NULs; up to 10 characters)."
        case .title: return "Renames the English main menu title (1 string in the list Main Menu, About, Legal, iPod; up to 7 characters)."
        case .catalog: return "The album list builder uses a sorted list by catalog number (sort number 24, which Clickwheel adds to the music database) when a label is selected: one instruction now calls 8 new ones in the firmware's empty tail."
        case .logo: return "Flips the boot logo, or puts your own BMP there, in the encrypted aupd image (same size); the iPod copies it into its boot ROM at the next start."
        case .dnd: return "Replaces the 100×100 picture (Clickwheel's drawing, scripts/pictures/dnd.bmp, or your own BMP) (iPodWizard index 97 on the iPod photo, 372 on the iPod Video) with your BMP; Apple's original is saved first so it can be put back."
        case .volume: return "The volume-cap check (which sets the maximum to 216 instead of 256) always answers no: and r0, r0, #1 becomes #0 (2 bytes, checksum unchanged)."
        case .musicorder: return "The Music menu's rows (10 on the iPod Video, 8 on the 4G) rearranged in place, and the main menu's music rows and Settings › Main Menu's in the same order; each row keeps its label, command and condition."
        case .npmenu: return "Holding Center on Now Playing opens Browse Album / Artist / Composer (Producer with that rename) / Genre (Label with that rename), Shuffle, Repeat, Sleep Timer and Add to (or Remove from) On-The-Go. New code, menus and scripts live in the extension: osos 256 KiB longer, the images after it moved (from the iPod Enhanced project, MIT)."
        case .clicker: return "Apple's four Clicker choices (On, Off, Speaker, Headphones) are all in the firmware, but the cycle stops after Off and the hidden two have their outputs swapped: 9 instructions fix both (found by the iPod Enhanced project)."
        }
    }
}

/// A connected, Mac-formatted iPod as seen by diskutil and SysInfo.
struct Device: Equatable {
    var disk: String            // disk4
    var partition: String       // disk4s2
    var partitionSize: Int
    var volumeName: String?
    var mountPoint: String?
    var sysInfo: [String: String]
    var capacity: Int? = nil    // whole disk, bytes
    /// USB product ID (4617 iPod Video, 4618 iPod nano 1G), to tell same-size partitions apart.
    var usbProduct: Int? = nil
    /// The USB serial number macOS reports for the iPod (its FireWire GUID), also when SysInfo has none.
    var usbSerial: String? = nil
    /// A firmware file opened in Clickwheel (no iPod): its model, from patch.py --detect.
    var forcedModel: IPodModel? = nil

    var board: String? { sysInfo["BoardHwName"] }
    var modelNumber: String? { sysInfo["ModelNumStr"] }
    var serial: String? { sysInfo["pszSerialNumber"] }
    /// What tells this iPod apart from another of the same model: the serial number, or else the
    /// FireWire GUID (SysInfo or USB). nil: nothing known (then one folder per model, as before).
    var identity: String? {
        for id in [serial, sysInfo["FirewireGuid"], usbSerial] {
            if let id, case let clean = id.filter({ $0.isLetter || $0.isNumber }), clean.count >= 6 { return clean }
        }
        return nil
    }
    var buildID: String? { sysInfo["buildID"] }
    var visibleBuildID: String? { sysInfo["visibleBuildID"] }

    /// "0x01218000 (1.2.1)" -> "1.2.1"
    static func version(_ s: String?) -> String? {
        guard let s, let a = s.firstIndex(of: "("), let b = s.firstIndex(of: ")"), a < b else { return s }
        return String(s[s.index(after: a)..<b])
    }
    var firmwareVersion: String? { Self.version(visibleBuildID) }
    var buildVersion: String? { Self.version(buildID) }

    /// Same rules as scripts/ipod_model.sh.
    var model: IPodModel? {
        if let forcedModel { return forcedModel }
        switch board {
        case "iPod Q21": return .g4
        case "iPod P98": return .photo
        case nil, "":
            if partitionSize == 67_108_864 { return usbProduct == 4618 ? .nano : .g5 }
            return partitionSize == 167_772_160 ? .g55 : nil
        default: return nil
        }
    }

    /// Firmware version check from SysInfo, where we can tell.
    var firmwareMatches: Bool? {
        guard let model, let b = buildID else { return nil }
        switch model {
        case .g4: return b.contains("(3.1.1)")
        case .photo: return b.contains("(4.2.1)")
        case .g1, .g5, .g55, .nano: return nil
        }
    }
}

// MARK: - patch.py --json reports

/// scripts/library.py: the iPod's own music, per genre (= label), for the preview.
struct LibraryReport: Decodable {
    struct Person: Decodable, Equatable { let name: String; let albums: [String] }
    struct Genre: Decodable, Equatable { let name: String; let songs: Int; let composers: [Person]; let artists: [Person] }
    struct Song: Decodable, Equatable, Hashable {
        let title: String
        var artist: String? = nil, composer: String? = nil, album: String? = nil, genre: String? = nil
        var track: Int? = nil, disc: Int? = nil
    }
    let ok: Bool
    let genres: [Genre]?
    /// Every song (also those without a genre), for the Songs menu and album lists.
    let songs: [Song]?
}

/// scripts/originals.py: Apple's original pictures on the iPod and the Mac.
struct OriginalsReport: Decodable {
    struct Where: Decodable { let ipod: Bool; let mac: Bool; let firmware: Bool }
    let ok: Bool
    let patches: [String: Where]
    let copied: [String]
    let errors: [String]
}

struct PatchReport: Decodable {
    struct Osos: Decodable { let offset: Int; let length: Int; let checksum: UInt32; let stock: Bool? }
    struct Edit: Decodable { let offset: Int; let old: String; let new: String }
    struct Patch: Decodable { let state: String; let desc: String; let edits: [Edit]; let name: String?; let experimental: Bool?
                              /// The Music menu's order on the iPod (musicorder): the shown rows first, then the hidden ones.
                              let order: [String]?
                              /// How many of those rows the Music menu shows.
                              let shown: Int?
                              /// A picture change (dnd, logo): Apple's picture is in the firmware or saved on the
                              /// iPod or this Mac, so it can be put back (nil for other changes).
                              let original_available: Bool? }
    struct Image: Decodable { let type: String; let offset: Int; let length: Int }
    /// A run of adjacent changed bytes: the input's and the result's bytes, in hex.
    struct Change: Decodable { let offset: Int; let old: String; let new: String }

    let ok: Bool
    let error: String?
    let model: String?
    let name: String?
    let input: String?
    let sha256: String?
    let osos: Osos?
    let checksum_offset: Int?
    let part_size: Int?
    let images: [Image]?
    let patches: [String: Patch]?
    let patchable: Bool?
    /// The Now Playing menu's rows on the iPod (nil: the menu isn't on it).
    let npmenu_rows: [String]?
    /// The rows the Now Playing menu can have on this firmware (the 4G: Shuffle, Repeat, Sleep Timer).
    let npmenu_rows_available: [String]?
    /// The accent of the dark mode experiment on the iPod (nil: none), and the accents there are.
    let dark_accent: String?
    let dark_accents: [String]?
    /// The extension's feature names on the iPod (empty: Apple's layout).
    let `extension`: [String]?
    // plan / build
    let applied: [String]?
    let removed: [String]?
    let result_states: [String: String]?
    let result_stock: Bool?
    let new_checksum: UInt32?
    let output: String?
    let output_sha256: String?
    let sectors: [Int]?
    /// The size of those sectors: 512 bytes, 2048 on the 5.5G.
    let sector_size: Int?
    let changes: [Change]?
    /// How many bytes `changes` holds.
    let changed_bytes: Int?
    /// Pictures of the result (boot logo, DnD) as BMP files, from `--preview`.
    let previews: [String: String]?
}

extension Data {
    init?(hex: String) {
        var d = Data(); var i = hex.startIndex
        while i < hex.endIndex {
            let j = hex.index(i, offsetBy: 2)
            guard let b = UInt8(hex[i..<j], radix: 16) else { return nil }
            d.append(b); i = j
        }
        self = d
    }
}

func hex(_ v: Int, width: Int = 6) -> String {
    "0x" + String(String(v, radix: 16, uppercase: true).leftPad(width))
}
func hex32(_ v: UInt32) -> String { "0x" + String(String(v, radix: 16, uppercase: true).leftPad(8)) }

extension String {
    func leftPad(_ n: Int, with c: Character = "0") -> String {
        count >= n ? self : String(repeating: c, count: n - count) + self
    }
}
