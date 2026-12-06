#!/bin/zsh
# Builds a signed, notarized Clickwheel-<version>.dmg in app/build/ that opens without warnings on any Mac.
#
# Needs, once per Mac (see docs/RELEASING.md):
#   - a "Developer ID Application" certificate with its private key in the login keychain;
#   - notarization credentials stored with:
#       xcrun notarytool store-credentials clickwheel-notary --apple-id EMAIL --team-id TEAMID
#
# Usage: app/release.sh
#   CLICKWHEEL_SIGN_ID="Developer ID Application: Name (TEAMID)"   which certificate (default: the only one)
#   CLICKWHEEL_NOTARY_PROFILE=clickwheel-notary                     which stored notarization login
#   CLICKWHEEL_SKIP_NOTARIZE=1                                      sign only (for a quick local check)
#   CLICKWHEEL_NOTARY_KEY=AuthKey.p8 CLICKWHEEL_NOTARY_KEY_ID=… CLICKWHEEL_NOTARY_ISSUER=…
#                                     notarize with an App Store Connect API key instead (GitHub Actions)
#   SPARKLE_ED_PRIVATE_KEY=…          the update signing key (GitHub Actions); else Sparkle's key in the
#                                     login keychain; without either, no .sparkle file (no auto-update)
set -euo pipefail
APP_DIR=${0:A:h}
BUILD="$APP_DIR/build"
APP="$BUILD/Clickwheel.app"
VERSION=$(<"$APP_DIR/VERSION")
DMG="$BUILD/Clickwheel-$VERSION.dmg"
PROFILE=${CLICKWHEEL_NOTARY_PROFILE:-clickwheel-notary}
if [[ -n "${CLICKWHEEL_NOTARY_KEY:-}" ]]; then
  NOTARY_AUTH=(--key "$CLICKWHEEL_NOTARY_KEY" --key-id "$CLICKWHEEL_NOTARY_KEY_ID" --issuer "$CLICKWHEEL_NOTARY_ISSUER")
else
  NOTARY_AUTH=(--keychain-profile "$PROFILE")
fi

step() { print -P "\n%B==> $*%b" }

SIGN_ID=${CLICKWHEEL_SIGN_ID:-}
if [[ -z "$SIGN_ID" ]]; then
  ids=("${(@f)$(security find-identity -v -p codesigning | sed -n 's/.*"\(Developer ID Application: .*\)"/\1/p' | sort -u)}")
  ids=(${ids:#})
  if (( ${#ids} != 1 )); then
    echo "Found ${#ids} Developer ID Application certificates; set CLICKWHEEL_SIGN_ID to one of:" >&2
    printf '  %s\n' "${ids[@]}" >&2
    exit 1
  fi
  SIGN_ID=${ids[1]}
fi

step "Building Clickwheel $VERSION"
"$APP_DIR/build_app.sh"

step "Signing with $SIGN_ID"
sign() { codesign --force --timestamp --options runtime --sign "$SIGN_ID" "$@" }
# Inside out: every Mach-O file in the bundle first (the bundled Python), then the app itself.
find "$APP/Contents/Resources" -type f -print0 | while IFS= read -r -d '' f; do
  magic=$(head -c 4 "$f" | xxd -p)
  if [[ $magic == cafebabe || $magic == cffaedfe ]]; then sign "$f"; fi
done
# Sparkle (updates): its helper tool and app, then the framework
SPK="$APP/Contents/Frameworks/Sparkle.framework"
sign "$SPK/Versions/B/Autoupdate"
sign "$SPK/Versions/B/Updater.app"
sign "$SPK"
sign "$APP"
codesign --verify --deep --strict --verbose=2 "$APP"

notarize() {
  xcrun notarytool submit "$1" "${NOTARY_AUTH[@]}" --wait --output-format json > "$BUILD/notary.json" || true
  local id result
  id=$(/usr/bin/python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("id",""))' "$BUILD/notary.json")
  result=$(/usr/bin/python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("status",""))' "$BUILD/notary.json")
  echo "notarization $id: $result"
  if [[ "$result" != Accepted ]]; then
    [[ -n "$id" ]] && xcrun notarytool log "$id" "${NOTARY_AUTH[@]}" >&2
    echo "Notarization failed; see the log above." >&2
    exit 1
  fi
}

if [[ -z "${CLICKWHEEL_SKIP_NOTARIZE:-}" ]]; then
  # 1) the app on its own, so its ticket can be stapled to it (it then opens even offline)
  step "Notarizing the app (usually a few minutes)"
  ditto -c -k --keepParent "$APP" "$BUILD/Clickwheel-notarize.zip"
  notarize "$BUILD/Clickwheel-notarize.zip"
  rm -f "$BUILD/Clickwheel-notarize.zip"
  xcrun stapler staple "$APP"
fi

step "Making $DMG:t"
# The window: a background with an arrow from the app to Applications (app/make_dmg_background.swift)
# and the layout in app/dmg_settings.py, written by dmgbuild (pinned in app/dmg-requirements.txt).
DMGENV="$BUILD/dmgenv"
if [[ ! -x "$DMGENV/bin/dmgbuild" ]] || ! "$DMGENV/bin/python3" -c '' 2>/dev/null; then
  rm -rf "$DMGENV"           # (also when its Python went away, e.g. after a developer tools update)
  /usr/bin/python3 -m venv "$DMGENV"
  "$DMGENV/bin/pip" install --quiet --disable-pip-version-check --require-hashes -r "$APP_DIR/dmg-requirements.txt"
fi
BG="$BUILD/dmg-background"
mkdir -p "$BG"
swift "$APP_DIR/make_dmg_background.swift" "$BG/bg.png" 1
swift "$APP_DIR/make_dmg_background.swift" "$BG/bg@2x.png" 2
tiffutil -cathidpicheck "$BG/bg.png" "$BG/bg@2x.png" -out "$BG/bg.tiff" >/dev/null 2>&1
rm -f "$DMG"
# hdiutil (used by dmgbuild) sometimes fails with "Resource busy" on build machines; try a few times
for try in 1 2 3; do
  "$DMGENV/bin/dmgbuild" -s "$APP_DIR/dmg_settings.py" -D app="$APP" -D background="$BG/bg.tiff" \
    -D icon="$APP/Contents/Resources/AppIcon.icns" "Clickwheel $VERSION" "$DMG" && break
  (( try == 3 )) && exit 1
  sleep 5
done
codesign --force --timestamp --sign "$SIGN_ID" "$DMG"

if [[ -z "${CLICKWHEEL_SKIP_NOTARIZE:-}" ]]; then
  # 2) the disk image, so it opens without a warning after downloading
  step "Notarizing the disk image"
  notarize "$DMG"
  xcrun stapler staple "$DMG"
  step "Gatekeeper check"
  spctl --assess --type execute --verbose=2 "$APP"
  spctl --assess --type open --context context:primary-signature --verbose=2 "$DMG"
fi

(cd "$BUILD" && shasum -a 256 "$DMG:t" | tee "$DMG:t.sha256")     # file name only, so users can check it

# The update signature: Sparkle checks every downloaded update against SUPublicEDKey. Written to
# Clickwheel-<version>.dmg.sparkle (attached to the release; tools/make_appcast.py puts it in the feed).
SPARKLE_VERSION=2.10.1
SPARKLE_SHA256=1a856d2a9edb8e628de88121d7be04cf0e2167f8641650b78fca00b14244cf27
TOOLS="$BUILD/sparkle-$SPARKLE_VERSION"
if [[ ! -x "$TOOLS/bin/sign_update" ]]; then
  step "Getting Sparkle's sign_update $SPARKLE_VERSION"
  curl -fsSL -o "$BUILD/sparkle.tar.xz" "https://github.com/sparkle-project/Sparkle/releases/download/$SPARKLE_VERSION/Sparkle-$SPARKLE_VERSION.tar.xz"
  echo "$SPARKLE_SHA256  $BUILD/sparkle.tar.xz" | shasum -a 256 -c - >/dev/null
  mkdir -p "$TOOLS" && tar -xf "$BUILD/sparkle.tar.xz" -C "$TOOLS" && rm -f "$BUILD/sparkle.tar.xz"
fi
step "Signing the update"
if [[ -n "${SPARKLE_ED_PRIVATE_KEY:-}" ]]; then
  KEYFILE=$(mktemp)
  printf '%s' "$SPARKLE_ED_PRIVATE_KEY" > "$KEYFILE"
  SIG=$("$TOOLS/bin/sign_update" --ed-key-file "$KEYFILE" "$DMG") || { rm -f "$KEYFILE"; exit 1; }
  rm -f "$KEYFILE"
else
  SIG=$("$TOOLS/bin/sign_update" "$DMG" 2>/dev/null) || SIG=""
fi
if [[ -n "$SIG" ]]; then
  # sparkle:edSignature="…" length="…"  ->  a small JSON file with the version and build number too
  BUILD_NUMBER=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleVersion' "$APP/Contents/Info.plist")
  /usr/bin/python3 - "$SIG" "$VERSION" "$BUILD_NUMBER" "$DMG.sparkle" <<'PY'
import json, re, sys
sig, version, build, out = sys.argv[1:]
m = dict(re.findall(r'([\w:]+)="([^"]*)"', sig))
json.dump({'version': version, 'build': build, 'edSignature': m['sparkle:edSignature'],
           'length': int(m['length']), 'minimumSystemVersion': '14.0'}, open(out, 'w'), indent=1)
PY
  echo "update signature: $DMG:t.sparkle"
else
  echo "No update signing key (SPARKLE_ED_PRIVATE_KEY or the keychain): no $DMG:t.sparkle, so this version can't be installed as an update." >&2
fi
step "Done: $DMG ($(du -h "$DMG" | cut -f1))"
