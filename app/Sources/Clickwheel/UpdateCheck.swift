import Foundation
import Observation

/// "Version X is available": one request to GitHub's releases list at launch (pre-releases included,
/// drafts are never listed for others). Nothing is downloaded or installed; no other data is sent.
/// Off with Settings ▸ "Check for new versions". Not in demo mode (screenshots), unless:
/// `CLICKWHEEL_UPDATE_AS=0.1.0` pretends to be that version (to test the notice).
@MainActor @Observable
final class UpdateCheck {
    static let enabledKey = "checkForUpdates"
    static let releasesURL = URL(string: "https://github.com/EUCTechTopics/clickwheel/releases")!

    struct Newer: Equatable { let version: String; let url: URL }
    private(set) var newer: Newer?

    private struct Release: Decodable { let tag_name: String; let html_url: URL; let draft: Bool }

    func run() async {
        let env = ProcessInfo.processInfo.environment
        guard UserDefaults.standard.object(forKey: Self.enabledKey) as? Bool ?? true,
              env["CLICKWHEEL_DEMO"] == nil || env["CLICKWHEEL_UPDATE_AS"] != nil,
              let mine = Self.parse(env["CLICKWHEEL_UPDATE_AS"]
                                    ?? Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "")
        else { return }
        var req = URLRequest(url: URL(string: "https://api.github.com/repos/EUCTechTopics/clickwheel/releases?per_page=10")!)
        req.setValue("application/vnd.github+json", forHTTPHeaderField: "Accept")
        req.setValue("Clickwheel", forHTTPHeaderField: "User-Agent")
        req.timeoutInterval = 15
        guard let (data, resp) = try? await URLSession.shared.data(for: req),
              (resp as? HTTPURLResponse)?.statusCode == 200,
              let list = try? JSONDecoder().decode([Release].self, from: data) else { return }
        let best = list.filter { !$0.draft }
            .compactMap { r in Self.parse(r.tag_name).map { (r, $0) } }
            .max { $0.1.lexicographicallyPrecedes($1.1) }
        if let (r, v) = best, mine.lexicographicallyPrecedes(v) {
            newer = Newer(version: v.map(String.init).joined(separator: "."), url: r.html_url)
        }
    }

    /// "v0.12.0" / "0.12" -> [0, 12, 0]; nil for anything else (such as "dev").
    nonisolated static func parse(_ s: String) -> [Int]? {
        let parts = (s.hasPrefix("v") ? String(s.dropFirst()) : s).split(separator: ".").map { Int($0) }
        guard (1...3).contains(parts.count), !parts.contains(nil) else { return nil }
        return parts.compactMap { $0 } + Array(repeating: 0, count: 3 - parts.count)
    }
}
