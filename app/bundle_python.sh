#!/bin/zsh
# Makes a universal (arm64 + x86_64) standalone Python for Clickwheel.app, so the app runs on a Mac
# without Apple's developer tools. Downloads two pinned python-build-standalone builds (checked by
# sha256), merges them with lipo and drops what the scripts don't need.
# Usage: app/bundle_python.sh        -> prints the path of the finished Python folder
# The result is cached in app/.cache/python-<version>-universal; delete it to rebuild.
set -euo pipefail
setopt null_glob          # a pattern below that matches nothing is simply skipped
APP_DIR=${0:A:h}
CACHE="$APP_DIR/.cache"

PY=3.13.18              # when changing this, update THIRD_PARTY_NOTICES.txt too
TAG=20261124
typeset -A SHA
SHA[aarch64]=296f0903cccda15a5c9d3d8393cd2204718aeffd9b095a00f812d75c7b1c0967
SHA[x86_64]=bb16e167ec9e38368118ce3e43ba2c7852fea2cdba16e1852555a8997747f78a

OUT="$CACHE/python-$PY-universal"
if [[ -x "$OUT/bin/python3" ]]; then echo "$OUT"; exit 0; fi

mkdir -p "$CACHE/downloads"
WORK=$(mktemp -d "$CACHE/work.XXXXXX")
trap 'rm -rf "$WORK"' EXIT

for arch in aarch64 x86_64; do
  name="cpython-$PY+$TAG-$arch-apple-darwin-install_only_stripped.tar.gz"
  tgz="$CACHE/downloads/$name"
  if [[ ! -f "$tgz" ]]; then
    url="https://github.com/astral-sh/python-build-standalone/releases/download/$TAG/${name//+/%2B}"
    echo "downloading $name" >&2
    curl -fsSL -o "$tgz.part" "$url"
    mv "$tgz.part" "$tgz"
  fi
  got=$(shasum -a 256 "$tgz" | cut -d' ' -f1)
  if [[ "$got" != "${SHA[$arch]}" ]]; then
    echo "sha256 mismatch for $name: $got" >&2
    rm -f "$tgz"; exit 1
  fi
  mkdir -p "$WORK/$arch"
  tar -xzf "$tgz" -C "$WORK/$arch"
done

ARM="$WORK/aarch64/python"; X86="$WORK/x86_64/python"
MERGED="$WORK/universal"

# Drop what the scripts never use (Tk, tests, pip, headers, IDLE, ...), in both trees.
for t in "$ARM" "$X86"; do
  lib="$t/lib/python${PY%.*}"
  # libpython is only for embedding; bin/python3.13 has everything built in (otool -L), 34 MB saved
  rm -rf "$t/include" "$t/share" "$t/lib/pkgconfig" "$t/lib/libpython"* "$t/lib/itcl"* "$t/lib/tcl"* "$t/lib/tk"* \
         "$t/lib/thread"* "$t/lib/libtcl"* "$t/lib/libtk"* \
         "$lib/test" "$lib/idlelib" "$lib/tkinter" "$lib/turtledemo" "$lib/turtle.py" \
         "$lib/ensurepip" "$lib/lib2to3" "$lib/pydoc_data" "$lib/site-packages" "$lib/config-"* \
         "$lib/venv" "$lib/unittest" "$lib/sqlite3" "$lib/curses" "$lib/dbm" \
         "$lib/lib-dynload/_tkinter"* "$lib/lib-dynload/_test"* "$lib/lib-dynload/xxlimited"* \
         "$lib/lib-dynload/_ctypes_test"* "$lib/lib-dynload/_sqlite3"* "$lib/lib-dynload/_curses"* \
         "$lib/lib-dynload/_dbm"* "$lib/lib-dynload/_gdbm"*
  find "$t/bin" -mindepth 1 ! -name "python3" ! -name "python${PY%.*}" -exec rm -rf {} +
  find "$t" -name "__pycache__" -type d -prune -exec rm -rf {} +
done

# Merge: Mach-O files become universal with lipo, everything else comes from the arm64 tree.
(cd "$ARM" && find . -type d) | while read -r d; do mkdir -p "$MERGED/$d"; done
(cd "$ARM" && find . \( -type f -o -type l \)) | while read -r f; do
  src="$ARM/$f"; dst="$MERGED/$f"
  if [[ -L "$src" ]]; then
    cp -P "$src" "$dst"
  elif [[ "$(head -c 4 "$src" | xxd -p)" == cffaedfe ]]; then
    if [[ ! -f "$X86/$f" ]]; then echo "no x86_64 counterpart for $f" >&2; exit 1; fi
    lipo -create "$src" "$X86/$f" -output "$dst"
    chmod "$(stat -f %Lp "$src")" "$dst"
  else
    cp -p "$src" "$dst"
  fi
done

# Precompile the standard library once (the .pyc files are the same on both architectures), so the
# app starts quickly and Python never needs to write into the signed app (the app also passes -B).
"$MERGED/bin/python3" -I -m compileall -q -j 0 "$MERGED/lib/python${PY%.*}" >/dev/null
# Packages none of the scripts use (removed after compileall, which needs multiprocessing).
lib="$MERGED/lib/python${PY%.*}"
rm -rf "$lib/asyncio" "$lib/multiprocessing" "$lib/xmlrpc" "$lib/wsgiref" "$lib/_pyrepl" \
       "$lib/__phello__" "$lib/turtle.py" "$lib/__pycache__/turtle".*

"$MERGED/bin/python3" -I -c 'import argparse, hashlib, json, plistlib, struct, subprocess, tempfile, fcntl, importlib.util' \
  || { echo "the bundled Python can't import the modules the scripts need" >&2; exit 1; }
# Only inspected, not run: running the x86_64 slice here would go through Rosetta, and macOS then warns
# that Clickwheel "will not open in macOS 28". The Intel slice is tested on a real Intel Mac.
lipo "$MERGED/bin/python${PY%.*}" -verify_arch arm64 x86_64 \
  || { echo "the bundled Python is not universal" >&2; exit 1; }

rm -rf "$OUT"; mv "$MERGED" "$OUT"
echo "$OUT"
