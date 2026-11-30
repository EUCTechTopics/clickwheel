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

## Making a release on GitHub (usual)

`.github/workflows/release.yml` does everything on a GitHub Mac when a version tag is pushed:

1. Set the version in `app/VERSION`, commit and push.
2. `git tag v<version> && git push origin v<version>` (the tag must match `app/VERSION`).
3. GitHub ▸ Actions ▸ the "release" run ▸ **Review deployments** ▸ Approve. Signing waits for this.
4. After about 20 minutes a **draft** release holds the DMG and `.sha256`. Edit the notes, test the
   DMG if you like, and press **Publish**. Nothing is public before that.

### One-time setup for GitHub

The `release` environment (Settings ▸ Environments) needs the owner's approval for every run and is
only available to `v*` tags and `main` (for test runs: Actions ▸ release ▸ Run workflow, which builds, signs and notarizes but makes no release). Its secrets (never in the repository, never shared with forks):

1. **Certificate**: Keychain Access ▸ My Certificates ▸ right-click "Developer ID Application: …" ▸
   Export ▸ `.p12` with a new password. Then, in the repo folder:
   ```
   base64 -i ~/Desktop/Certificates.p12 | gh secret set DEVELOPER_ID_P12 --env release
   gh secret set DEVELOPER_ID_P12_PASSWORD --env release          # asks for the export password
   ```
2. **Notarization key**: App Store Connect ▸ Users and Access ▸ Integrations ▸ App Store Connect API
   ▸ Team Keys ▸ + (access: Developer). Download the `.p8` (possible only once) and note the Key ID
   and Issuer ID. Then:
   ```
   gh secret set NOTARY_KEY_P8 --env release < ~/Downloads/AuthKey_XXXXXXXXXX.p8
   gh secret set NOTARY_KEY_ID --env release                     # asks for the Key ID
   gh secret set NOTARY_ISSUER_ID --env release                  # asks for the Issuer ID
   ```
3. Delete the exported `.p12` and `.p8` files. If one ever leaks, revoke the key in App Store Connect
   and the certificate at developer.apple.com.

## Making a release on this Mac

1. Set the version in `app/VERSION` (e.g. `0.9.0`; the build number is the commit count).
2. Run the tests: `python3 -m unittest discover -s tests`.
3. `app/release.sh`. It builds the app, signs the bundled Python and the app with the hardened
   runtime, notarizes and staples the app, packs it into `app/build/Clickwheel-<version>.dmg` (a window
   with the app, an arrow and a link to Applications: background from `app/make_dmg_background.swift`,
   layout in `app/dmg_settings.py`, written by `dmgbuild`, pinned with hashes in
   `app/dmg-requirements.txt`), signs, notarizes and staples the DMG, and checks both with Gatekeeper
   (`spctl`). Notarization usually takes a few minutes per step.
   `CLICKWHEEL_SKIP_NOTARIZE=1 app/release.sh` signs only, for a quick local check.
4. Test the DMG on another Mac or a fresh user account: download it (so it gets the quarantine flag),
   open it, drag Clickwheel to Applications and open it. There must be no warning.
5. Upload the DMG and its `.sha256` to a GitHub release (tag `v<version>`).
