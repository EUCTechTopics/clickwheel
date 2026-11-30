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
set -euo pipefail
APP_DIR=${0:A:h}
BUILD="$APP_DIR/build"
APP="$BUILD/Clickwheel.app"
VERSION=$(<"$APP_DIR/VERSION")
DMG="$BUILD/Clickwheel-$VERSION.dmg"
PROFILE=${CLICKWHEEL_NOTARY_PROFILE:-clickwheel-notary}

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
sign "$APP"
codesign --verify --deep --strict --verbose=2 "$APP"

notarize() {
  xcrun notarytool submit "$1" --keychain-profile "$PROFILE" --wait --output-format json > "$BUILD/notary.json" || true
  local id result
  id=$(/usr/bin/python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("id",""))' "$BUILD/notary.json")
  result=$(/usr/bin/python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("status",""))' "$BUILD/notary.json")
  echo "notarization $id: $result"
  if [[ "$result" != Accepted ]]; then
    [[ -n "$id" ]] && xcrun notarytool log "$id" --keychain-profile "$PROFILE" >&2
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
STAGE=$(mktemp -d "$BUILD/dmg.XXXXXX")
trap 'rm -rf "$STAGE"' EXIT
ditto "$APP" "$STAGE/Clickwheel.app"
ln -s /Applications "$STAGE/Applications"
rm -f "$DMG"
hdiutil create -quiet -volname "Clickwheel $VERSION" -srcfolder "$STAGE" -fs HFS+ -format UDZO -ov "$DMG"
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

shasum -a 256 "$DMG" | tee "$DMG.sha256"
step "Done: $DMG ($(du -h "$DMG" | cut -f1))"
