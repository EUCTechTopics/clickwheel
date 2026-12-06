import Foundation
import Observation
import Sparkle

/// Updates with Sparkle: at launch (and once a day while open) it reads the feed on the website
/// (SUFeedURL, made from the published GitHub releases by tools/make_appcast.py) and, when there's a
/// newer version, shows Sparkle's dialog with the release notes. Install Update downloads it, checks
/// its EdDSA signature (SUPublicEDKey) and Apple's code signature, replaces the app and relaunches.
/// Nothing about you or your iPod is sent (no system profile).
///
/// Never while Clickwheel writes to an iPod: no check starts then, and an update waiting to relaunch
/// waits until the write is done. Not started in demo, snapshot or stills mode.
/// Testing (docs/RELEASING.md): CLICKWHEEL_FEED_URL=http://127.0.0.1:8000/appcast.xml reads that feed
/// instead, also in demo mode, and checks right away.
@MainActor @Observable
final class Updater: NSObject, SPUUpdaterDelegate {
    @ObservationIgnored private var controller: SPUStandardUpdaterController!
    /// True while Clickwheel reads or writes an iPod (set by the app: AppState.working).
    @ObservationIgnored var isBusy: () -> Bool = { false }
    /// Sparkle runs (not in demo mode, and only in a build that has a feed and a key).
    private(set) var enabled = false

    override init() {
        super.init()
        let env = ProcessInfo.processInfo.environment
        let testFeed = env["CLICKWHEEL_FEED_URL"] != nil
        let developerRun = !testFeed && ["CLICKWHEEL_DEMO", "CLICKWHEEL_SNAPSHOT", "CLICKWHEEL_STILLS"].contains { env[$0] != nil }
        let configured = Bundle.main.object(forInfoDictionaryKey: "SUFeedURL") != nil
            && Bundle.main.object(forInfoDictionaryKey: "SUPublicEDKey") != nil
        controller = SPUStandardUpdaterController(startingUpdater: false, updaterDelegate: self, userDriverDelegate: nil)
        if !developerRun && configured {
            controller.startUpdater()
            enabled = true
            if testFeed { controller.updater.checkForUpdatesInBackground() }
        }
    }

    var canCheck: Bool { enabled && controller.updater.canCheckForUpdates }
    func checkForUpdates() { controller.checkForUpdates(nil) }

    /// Settings: check when Clickwheel opens (and daily), and install without asking.
    var automaticallyChecks: Bool {
        get { access(keyPath: \.enabled); return controller.updater.automaticallyChecksForUpdates }
        set { controller.updater.automaticallyChecksForUpdates = newValue; touch() }
    }
    var automaticallyInstalls: Bool {
        get { access(keyPath: \.enabled); return controller.updater.automaticallyDownloadsUpdates }
        set { controller.updater.automaticallyDownloadsUpdates = newValue; touch() }
    }
    private func touch() { withMutation(keyPath: \.enabled) {} }

    // MARK: SPUUpdaterDelegate

    nonisolated func feedURLString(for updater: SPUUpdater) -> String? {
        ProcessInfo.processInfo.environment["CLICKWHEEL_FEED_URL"]
    }

    /// No update check (and so no dialog) while an iPod is being read or written.
    nonisolated func updater(_ updater: SPUUpdater, mayPerform updateCheck: SPUUpdateCheck) throws {
        let busy = MainActor.assumeIsolated { isBusy() }
        if busy {
            throw NSError(domain: "Clickwheel", code: 1,
                          userInfo: [NSLocalizedDescriptionKey: "Clickwheel is busy with your iPod. Try again when it's done."])
        }
    }

    /// An update ready to install waits until a write to the iPod has finished, then relaunches.
    nonisolated func updater(_ updater: SPUUpdater, shouldPostponeRelaunchForUpdate item: SUAppcastItem,
                             untilInvokingBlock installHandler: @escaping () -> Void) -> Bool {
        MainActor.assumeIsolated {
            guard isBusy() else { return false }
            Task { @MainActor in
                while self.isBusy() { try? await Task.sleep(for: .seconds(1)) }
                installHandler()
            }
            return true
        }
    }
}
