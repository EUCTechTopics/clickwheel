# Releasing Clickwheel

A release is a signed, notarized `Clickwheel-<version>.dmg` that opens without warnings on any Mac
(Apple Silicon and Intel, macOS 14 or later).

## One-time setup (per Mac)

1. **Developer ID Application certificate** with its private key in the login keychain. Check:
   ```
   security find-identity -v -p codesigning | grep "Developer ID Application"
   ```
   Creating one needs the Account Holder of the Apple Developer account. If Xcode (Settings ▸ Accounts
   ▸ Manage Certificates ▸ + ▸ Developer ID Application) refuses with "can only be performed by the
   Account Holder" although you are one, use developer.apple.com/account/resources/certificates/add
   with a certificate request from Keychain Access (Certificate Assistant ▸ Request a Certificate From
   a Certificate Authority ▸ Saved to disk).
2. **Notarization login**: an app-specific password (appleid.apple.com ▸ Sign-In and Security ▸
   App-Specific Passwords), stored in the keychain. Run in Terminal (it asks for the password):
   ```
   xcrun notarytool store-credentials clickwheel-notary --apple-id EMAIL --team-id TEAMID
   ```
3. The standalone Python is downloaded once by `app/bundle_python.sh` (pinned by sha256).

## Making a release

1. Set the version in `app/VERSION` (e.g. `0.9.0`; the build number is the commit count).
2. Run the tests: `python3 -m unittest discover -s tests`.
3. `app/release.sh`. It builds the app, signs the bundled Python and the app with the hardened
   runtime, notarizes and staples the app, packs it into `app/build/Clickwheel-<version>.dmg` (with a
   link to Applications), signs, notarizes and staples the DMG, and checks both with Gatekeeper
   (`spctl`). Notarization usually takes a few minutes per step.
   `CLICKWHEEL_SKIP_NOTARIZE=1 app/release.sh` signs only, for a quick local check.
4. Test the DMG on another Mac or a fresh user account: download it (so it gets the quarantine flag),
   open it, drag Clickwheel to Applications and open it. There must be no warning.
5. Upload the DMG and its `.sha256` to a GitHub release (tag `v<version>`).
