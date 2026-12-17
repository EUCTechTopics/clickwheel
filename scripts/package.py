#!/usr/bin/env python3
"""A folder to change an iPod on another Mac (one Clickwheel can't reach: an older macOS, FireWire, ...).

From a firmware backup made on that Mac and the new firmware patch.py built from it, it writes:
  firmware-backup.bin, firmware-new.bin   the two partition images
  write.sh                                puts the new firmware on the iPod
  restore.sh                              puts the backup back (undoes write.sh)
  README.txt                              how to use them
The scripts need only bash, dd, shasum and diskutil (all part of macOS since long before 10.15). Like
Clickwheel's own Apply they refuse to write unless the partition is the iPod's firmware partition (type
Apple_MDFW, the model's size) and its contents are exactly the image they start from (sha256), write only the
sectors that differ (in the model's sector size), then read everything back and compare. A second run does
nothing.

  python3 scripts/package.py --model 1g --backup FIRMWARE.bin --new BUILT.bin -o FOLDER [--json]
"""
import argparse, hashlib, json, os, shutil, stat, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import patch  # noqa: E402

SCRIPT = '''#!/bin/bash
# {title}
# Made by Clickwheel for {model_name}.
# Usage: sudo ./{name} diskNsM      (the iPod's firmware partition, type Apple_MDFW: see  diskutil list)
#        sudo ./{name} diskNsM --overwrite   writes the whole partition from {target_file} whatever is on it now
#        (no check that it is {from_what}; the type, size and read-back checks stay)
# It only writes when that partition is exactly {from_what} (sha256), writes only the {count} sector(s)
# that differ, then reads everything back and compares. Run it again and it says there's nothing to do.
set -u
cd "$(dirname "$0")"
PART="${{1:-}}"
OVERWRITE="${{2:-}}"
NEW={target_file}
NEW_SHA={target_sha}
FROM_SHA={from_sha}
SIZE_WANTED={part_size}
BS={sector}
SECTORS="{sectors}"
case "$PART" in disk[0-9]*s[0-9]*) ;; *) echo "Usage: sudo $0 diskNsM   (the Apple_MDFW partition, from: diskutil list)"; exit 1;; esac
[ "$(id -u)" = 0 ] || {{ echo "Run it with sudo."; exit 1; }}
[ "$(shasum -a 256 "$NEW" | cut -d' ' -f1)" = "$NEW_SHA" ] || {{ echo "$NEW is damaged or not the right file: nothing written."; exit 1; }}
INFO=$(diskutil info "$PART" 2>/dev/null)
echo "$INFO" | grep -q "Apple_MDFW" || {{ echo "$PART is not an iPod firmware partition (Apple_MDFW): nothing written."; exit 1; }}
SIZE=$(echo "$INFO" | sed -n 's/.*Disk Size:.*(\\([0-9]*\\) Bytes).*/\\1/p')
[ "$SIZE" = "$SIZE_WANTED" ] || {{ echo "$PART is $SIZE bytes, expected $SIZE_WANTED: nothing written."; exit 1; }}
DISK=${{PART%s*}}
diskutil unmountDisk "$DISK" >/dev/null || {{ echo "Couldn't unmount $DISK (is something using the iPod?): nothing written."; exit 1; }}
echo "Reading the iPod's firmware..."
NOW=$(dd if=/dev/r$PART bs=1m 2>/dev/null | shasum -a 256 | cut -d' ' -f1)
if [ "$NOW" = "$NEW_SHA" ]; then echo "OK: the iPod already has this firmware. Nothing to do."; exit 0; fi
if [ "$OVERWRITE" = "--overwrite" ]; then
  echo "Overwriting the whole firmware partition with $NEW (what is on it now is not checked)..."
  dd if="$NEW" of=/dev/r$PART bs=1m conv=notrunc 2>/dev/null || {{ echo "WRITE FAILED: do not unplug the iPod; run this script again (with --overwrite)."; exit 1; }}
  echo "Reading back..."
  AFTER=$(dd if=/dev/r$PART bs=1m 2>/dev/null | shasum -a 256 | cut -d' ' -f1)
  if [ "$AFTER" = "$NEW_SHA" ]; then
    echo "OK: {done}. Eject the iPod (diskutil eject $DISK), then restart it."; exit 0
  fi
  echo "MISMATCH after writing: do not unplug the iPod; run this script again (with --overwrite)."; exit 1
fi
[ -n "$OVERWRITE" ] && {{ echo "Unknown option $OVERWRITE (only --overwrite): nothing written."; exit 1; }}
if [ "$NOW" != "$FROM_SHA" ]; then
  # An earlier run stopped part way? Then the iPod differs from {target_file} only in the sectors this
  # script writes: a copy of it with those sectors from {target_file} must be {target_file} exactly.
  TMP=$(mktemp /tmp/clickwheel.XXXXXX) || exit 1
  dd if=/dev/r$PART of="$TMP" bs=1m 2>/dev/null
  for S in $SECTORS; do dd if="$NEW" of="$TMP" bs=$BS skip=$S seek=$S count=1 conv=notrunc 2>/dev/null; done
  MIX=$(shasum -a 256 "$TMP" | cut -d' ' -f1); rm -f "$TMP"
  [ "$MIX" = "$NEW_SHA" ] || {{ echo "The iPod's firmware is not {from_what}: nothing written."; exit 1; }}
  echo "An earlier run stopped part way: finishing it."
fi
echo "Writing {count} sector(s)..."
for S in $SECTORS; do
  dd if="$NEW" of=/dev/r$PART bs=$BS skip=$S seek=$S count=1 conv=notrunc 2>/dev/null || {{ echo "WRITE FAILED at sector $S: do not unplug the iPod; run this script again."; exit 1; }}
done
echo "Reading back..."
AFTER=$(dd if=/dev/r$PART bs=1m 2>/dev/null | shasum -a 256 | cut -d' ' -f1)
if [ "$AFTER" = "$NEW_SHA" ]; then
  echo "OK: {done}. Eject the iPod (diskutil eject $DISK), then restart it."
else
  echo "MISMATCH after writing: do not unplug the iPod; run this script again."; exit 1
fi
'''

README = '''Clickwheel: change an iPod on another Mac
==========================================

{model_name}
New firmware: {applied}

On the Mac the iPod connects to, in Terminal:

1. Connect the iPod and find its firmware partition (type Apple_MDFW, {part_mb} MB):
       diskutil list
   Say it's disk3s2.

2. Put the new firmware on:
       cd "<this folder>"
       sudo ./write.sh disk3s2
   It only writes when the iPod's firmware is exactly the backup this folder was made from.
   No backup of this iPod? sudo ./write.sh disk3s2 --overwrite writes the whole partition anyway (only the
   partition type, size and the read-back are checked). restore.sh then puts firmware-backup.bin back,
   not what this iPod had before (with --overwrite too).

3. When it says OK: eject the iPod and restart it.

To go back: sudo ./restore.sh disk3s2  (puts firmware-backup.bin back).
If the iPod doesn't start properly, put it in disk mode and run restore.sh.
'''


def sha(b):
    return hashlib.sha256(b).hexdigest()


def script(name, title, model, target_file, target, source, from_what, done):
    m = patch.MODELS[model]
    sec = m.get('sector', 0x200)
    sectors = sorted({i // sec for i in range(len(target)) if target[i] != source[i]})
    # the image directory's sector last (as write_fd.py): when the extension goes on or off the images move,
    # and the directory names their new places only once they are there
    d = patch.extension.ENTRY // sec
    if d in sectors:
        sectors = [x for x in sectors if x != d] + [d]
    text = SCRIPT.format(title=title, model_name=m['name'], name=name, from_what=from_what,
                         count=len(sectors), target_file=target_file, target_sha=sha(target),
                         from_sha=sha(source), part_size=m['part_size'], sector=sec,
                         sectors=' '.join(map(str, sectors)), done=done)
    # check: these sectors turn the source into the target
    x = bytearray(source)
    for s in sectors:
        x[s * sec:(s + 1) * sec] = target[s * sec:(s + 1) * sec]
    if bytes(x) != target:
        raise SystemExit('ERROR: internal check failed (sectors); nothing made')
    return text, len(sectors)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--model', required=True, choices=sorted(patch.MODELS))
    ap.add_argument('--backup', required=True, help='the firmware partition as read from the iPod')
    ap.add_argument('--new', required=True, help='the firmware patch.py built from it')
    ap.add_argument('-o', '--output', required=True, help='the folder to make (must not exist yet)')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    m = patch.MODELS[a.model]
    backup, new = open(a.backup, 'rb').read(), open(a.new, 'rb').read()

    def fail(msg):
        if a.json:
            print(json.dumps({'ok': False, 'error': msg}))
            sys.exit(1)
        sys.exit(f'ERROR: {msg}\nNothing was made.')
    if len(backup) != m['part_size'] or len(new) != m['part_size']:
        fail(f'both images must be {m["part_size"]} bytes ({m["name"]})')
    for what, b in (('backup', backup), ('new firmware', new)):
        if a.model not in patch.detect(b):
            fail(f'the {what} is not a valid {m["name"]} firmware partition (checksum, layout)')
    if backup == new:
        fail('the new firmware is the same as the backup: nothing to change')
    if os.path.exists(a.output):
        fail(f'{a.output} exists already')
    states = patch.all_states(new, patch.MODELS[a.model]['patches'])
    on = [n for n, s in states.items() if s not in ('original', 'mismatch')]
    try:                                        # the extension's features (none on firmware it doesn't know)
        on += sorted(f for f in patch.extension.features(new) if not f.startswith(patch.extension.NP_HIDE))
    except patch.extension.ExtensionError:
        pass
    applied = ', '.join(on) or 'Apple\'s original'

    os.makedirs(a.output)
    for name, data in (('firmware-backup.bin', backup), ('firmware-new.bin', new)):
        with open(os.path.join(a.output, name), 'wb') as f:
            f.write(data)
        os.chmod(os.path.join(a.output, name), 0o444)
    w, n_w = script('write.sh', f'Puts the new firmware ({applied}) on the iPod.', a.model, 'firmware-new.bin',
                    new, backup, 'the backup this folder was made from', 'the new firmware is on the iPod')
    r, n_r = script('restore.sh', 'Puts the backup back (undoes write.sh).', a.model, 'firmware-backup.bin',
                    backup, new, 'the new firmware from this folder', 'the backup is back on the iPod')
    for name, text in (('write.sh', w), ('restore.sh', r)):
        path = os.path.join(a.output, name)
        with open(path, 'w') as f:
            f.write(text)
        os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    with open(os.path.join(a.output, 'README.txt'), 'w') as f:
        f.write(README.format(model_name=m['name'], applied=applied, part_mb=m['part_size'] // 1048576))
    rep = {'ok': True, 'folder': a.output, 'model': a.model, 'applied': applied, 'sectors': n_w}
    print(json.dumps(rep) if a.json else f'OK: made {a.output} ({applied}; write.sh changes {n_w} sector(s))')


if __name__ == '__main__':
    main()
