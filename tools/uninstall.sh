#!/bin/bash
# Removes Clickwheel from this Mac: the app, its settings, caches, log and saved window state.
# Everything goes to the Trash (nothing is deleted outright), so you can still put it back.
#
#   bash uninstall.sh          asks before removing the iPod backups
#   bash uninstall.sh --all    also removes the iPod backups without asking
#
# It does not touch an iPod: changes on an iPod stay until you switch them off in Clickwheel and
# Apply (or restore it in Finder), and the iPod's hidden .clickwheel folder (Prepare for Sync)
# stays on the iPod.
set -u

ALL=0
ROOT="${UNINSTALL_TEST_ROOT:-}"     # tests only: a folder that stands in for / (with HOME pointing inside it)
[ "${1:-}" = "--all" ] && ALL=1

TRASH="$HOME/.Trash"
STAMP=$(date +%Y%m%d-%H%M%S)
trash() {   # move one path to the Trash, with a date in the name if that name is taken
    local p="$1" name
    [ -e "$p" ] || [ -L "$p" ] || return 0
    name=$(basename "$p")
    [ -e "$TRASH/$name" ] && name="$name $STAMP"
    if mv "$p" "$TRASH/$name" 2>/dev/null; then
        echo "  moved to the Trash: ${p/#$HOME/~}"
    else
        echo "  could not move ${p/#$HOME/~} (try: sudo mv \"$p\" ~/.Trash/)"
    fi
}

if pgrep -x Clickwheel >/dev/null; then
    echo "Quitting Clickwheel…"
    osascript -e 'quit app "Clickwheel"' 2>/dev/null
    sleep 2
    pkill -x Clickwheel 2>/dev/null
fi

echo "The app:"
for app in "$ROOT/Applications/Clickwheel.app" "$HOME/Applications/Clickwheel.app"; do trash "$app"; done

echo "Settings, caches, log and window state:"
for id in com.mathijsderuiter.clickwheel io.github.clickwheel Clickwheel; do
    defaults delete "$id" >/dev/null 2>&1          # also clears the copy macOS keeps in memory
    trash "$HOME/Library/Preferences/$id.plist"
done
trash "$HOME/Library/Caches/com.mathijsderuiter.clickwheel"
trash "$HOME/Library/HTTPStorages/com.mathijsderuiter.clickwheel"
trash "$HOME/Library/HTTPStorages/com.mathijsderuiter.clickwheel.binarycookies"
trash "$HOME/Library/Saved Application State/com.mathijsderuiter.clickwheel.savedState"
trash "$HOME/Library/WebKit/com.mathijsderuiter.clickwheel"
trash "$HOME/Library/Logs/Clickwheel.log"
for f in "$HOME"/Library/Logs/DiagnosticReports/Clickwheel* "$HOME"/Library/Application\ Support/CrashReporter/Clickwheel_*; do
    trash "$f"
done

DATA="$HOME/Library/Application Support/Clickwheel"
if [ -d "$DATA" ]; then
    echo
    echo "iPod backups: ${DATA/#$HOME/~} ($(du -sh "$DATA" | cut -f1))"
    echo "  Copies of your iPods' software, and Apple's original pictures (needed to put Apple's"
    echo "  logo or \"Do not disconnect\" picture back on an iPod that has your own)."
    if [ $ALL = 1 ]; then
        trash "$DATA"
    else
        read -r -p "  Move them to the Trash too? [y/N] " a
        case "$a" in [yY]*) trash "$DATA" ;; *) echo "  kept" ;; esac
    fi
fi

echo
echo "Done. Empty the Trash to remove it for good."
