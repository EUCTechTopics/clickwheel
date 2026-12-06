#!/bin/zsh
# Builds Clickwheel.app into app/build/: a universal (Apple Silicon + Intel) app that carries its own
# copy of scripts/ and a standalone Python (app/bundle_python.sh), so it runs on any Mac without the
# repository or Apple's developer tools. Signed with an "Apple Development" certificate from the
# keychain when there is one (a stable signature, so macOS remembers Clickwheel's permissions, such
# as Removable Volumes, across builds), else ad hoc (then macOS asks again after every build).
# Usage: app/build_app.sh            then: open app/build/Clickwheel.app
#   CLICKWHEEL_DEV_SIGN_ID="Apple Development: Name (TEAMID)"   which certificate ("-" = ad hoc)
#   CLICKWHEEL_NO_PYTHON=1 app/build_app.sh   development build without the bundled Python
#                                            (uses /usr/bin/python3, needs the developer tools)
set -euo pipefail
APP_DIR=${0:A:h}
REPO=${APP_DIR:h}
OUT="$APP_DIR/build/Clickwheel.app"
VERSION=$(<"$APP_DIR/VERSION")
YEAR=$(date +%Y)
BUILD_NUMBER=${CLICKWHEEL_BUILD_NUMBER:-$(git -C "$REPO" rev-list --count HEAD 2>/dev/null || echo 1)}   # increases with every commit (override: tests)
cd "$APP_DIR"

PYDIR=""
if [[ -z "${CLICKWHEEL_NO_PYTHON:-}" ]]; then
  PYDIR=$("$APP_DIR/bundle_python.sh")
fi

SDK_VERSION=$(xcrun --show-sdk-version)
swift build -c release --arch arm64 --arch x86_64
BIN=$(swift build -c release --arch arm64 --arch x86_64 --show-bin-path)/Clickwheel

rm -rf "$OUT"
mkdir -p "$OUT/Contents/MacOS" "$OUT/Contents/Resources"
cp "$BIN" "$OUT/Contents/MacOS/Clickwheel"
# The binary must record the SDK it's built with: some toolchains (Xcode 27 beta) record the deployment
# target (14.0) instead, and macOS then shows the app in the old style (no new window toolbars/tabs).
# Fixed afterwards with vtool (linker flags for this break universal builds with Xcode 26).
if vtool -show-build "$OUT/Contents/MacOS/Clickwheel" | grep -q "sdk 14.0$"; then
  vtool -set-build-version macos 14.0 "$SDK_VERSION" -replace \
    -output "$OUT/Contents/MacOS/Clickwheel.tmp" "$OUT/Contents/MacOS/Clickwheel"
  mv "$OUT/Contents/MacOS/Clickwheel.tmp" "$OUT/Contents/MacOS/Clickwheel"
fi

# Sparkle (updates): the framework next to the binary, found through @rpath. Its XPC services are only for
# sandboxed apps (Clickwheel isn't), so they're left out, as Sparkle's documentation recommends.
mkdir -p "$OUT/Contents/Frameworks"
ditto "${BIN:h}/Sparkle.framework" "$OUT/Contents/Frameworks/Sparkle.framework"
rm -rf "$OUT/Contents/Frameworks/Sparkle.framework/Versions/B/XPCServices" "$OUT/Contents/Frameworks/Sparkle.framework/XPCServices"
install_name_tool -add_rpath @executable_path/../Frameworks "$OUT/Contents/MacOS/Clickwheel" 2>/dev/null || true
# The feed and the public key that every update's signature is checked against (docs/RELEASING.md).
# Without the key file the updater stays off (Updater.swift).
SPARKLE_KEYS=""
if [[ -s "$APP_DIR/sparkle_public_key.txt" ]]; then
  SPARKLE_KEYS="<key>SUFeedURL</key><string>https://euctechtopics.github.io/clickwheel/appcast.xml</string>
  <key>SUPublicEDKey</key><string>$(tr -d '[:space:]' < "$APP_DIR/sparkle_public_key.txt")</string>
  <key>SUEnableAutomaticChecks</key><true/>
  <key>SUEnableSystemProfiling</key><false/>"
fi

# the scripts the app runs (same files as in the repo)
rsync -a --exclude '__pycache__' --exclude '*.pyc' --exclude '.DS_Store' "$REPO/scripts" "$OUT/Contents/Resources/"
if [[ -n "$PYDIR" ]]; then
  rsync -a "$PYDIR/" "$OUT/Contents/Resources/python/"
fi

# licenses: Clickwheel's own and those of the bundled Python; Credits.html is shown in About Clickwheel
cp "$REPO/LICENSE" "$OUT/Contents/Resources/LICENSE.txt"
cp "$REPO/THIRD_PARTY_NOTICES.txt" "$OUT/Contents/Resources/THIRD_PARTY_NOTICES.txt"
cp "$APP_DIR/Credits.html" "$OUT/Contents/Resources/Credits.html"

# icon
ICONSET="$APP_DIR/build/Clickwheel.iconset"
rm -rf "$ICONSET"; mkdir -p "$ICONSET"
swift "$APP_DIR/make_icon.swift" "$APP_DIR/build/icon_1024.png"
for s in 16 32 128 256 512; do
  sips -z $s $s "$APP_DIR/build/icon_1024.png" --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
  sips -z $((s * 2)) $((s * 2)) "$APP_DIR/build/icon_1024.png" --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$OUT/Contents/Resources/AppIcon.icns"

cat > "$OUT/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>Clickwheel</string>
  <key>CFBundleDisplayName</key><string>Clickwheel</string>
  <key>CFBundleIdentifier</key><string>com.mathijsderuiter.clickwheel</string>
  <key>CFBundleExecutable</key><string>Clickwheel</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$VERSION</string>
  <key>CFBundleVersion</key><string>$BUILD_NUMBER</string>
  <key>NSHumanReadableCopyright</key><string>© $YEAR Mathijs de Ruiter. MIT License. Not affiliated with or endorsed by Apple Inc.; iPod is a trademark of Apple Inc.</string>
  <key>LSMinimumSystemVersion</key><string>14.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSRemovableVolumesUsageDescription</key><string>Clickwheel reads iPod_Control/Device/SysInfo on the iPod to identify the model and firmware version. It never changes files on the iPod.</string>
  $SPARKLE_KEYS
  <key>NSAppleEventsUsageDescription</key><string>Clickwheel asks macOS for administrator rights to read and write the iPod's firmware partition.</string>
</dict>
</plist>
PLIST
# Signature: every Mach-O file inside first, then the app.
SIGN_ID=${CLICKWHEEL_DEV_SIGN_ID:-$(security find-identity -v -p codesigning 2>/dev/null |
  sed -n 's/.*"\(Apple Development: .*\)"/\1/p' | head -1)}
SIGN_ID=${SIGN_ID:--}
if [[ -d "$OUT/Contents/Resources/python" ]]; then
  find "$OUT/Contents/Resources/python" -type f \( -name '*.so' -o -name '*.dylib' -o -perm -u+x \) -print0 |
    while IFS= read -r -d '' f; do
      [[ "$(head -c 4 "$f" | xxd -p)" == cafebabe || "$(head -c 4 "$f" | xxd -p)" == cffaedfe ]] &&
        codesign --force --sign "$SIGN_ID" "$f" >/dev/null
    done
fi
# Sparkle, inside out: its helper tool and app, then the framework
SPK="$OUT/Contents/Frameworks/Sparkle.framework"
codesign --force --sign "$SIGN_ID" "$SPK/Versions/B/Autoupdate" >/dev/null
codesign --force --sign "$SIGN_ID" "$SPK/Versions/B/Updater.app" >/dev/null
codesign --force --sign "$SIGN_ID" "$SPK" >/dev/null
codesign --force --sign "$SIGN_ID" "$OUT" >/dev/null
echo "built $OUT (version $VERSION, $(lipo -archs "$OUT/Contents/MacOS/Clickwheel"), SDK $SDK_VERSION, signed: ${SIGN_ID/#-/ad hoc}, python: $([[ -n "$PYDIR" ]] && echo bundled || echo /usr/bin/python3))"
