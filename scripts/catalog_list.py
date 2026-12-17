#!/usr/bin/env python3
"""Catalog order (iPod Video, iPod 4G): adds a sorted list "by catalog number" to the music database, for the
catalog patch (patch.py --catalog).

The iPod Video builds its album lists in osos 0xD080C from the playlist's sorted list for the album field
(slot 6 = sort number 4, written by Finder). With the catalog patch, an album list with a label (genre)
selected uses slot 0x24 instead (sort number 24, which Finder never writes) when the database has it. This
writes that list: every track in order of the catalog number in its album name ("Unity [AL040]" -> AL, 40;
also "[AL-040]", "[al 40]"), albums without a number last (by name), and within an album Finder's own order
(disc, track). It goes into both master playlists (mhod 52, sort number 24), replacing an earlier one.

Where Finder writes letter jump tables next to its lists (mhod 53: the iPod Video's databases; not the 4G's),
the catalog list gets one too, right after it, as Finder places them: per letter its first place and count.
The letter is the first of the catalog code (AL040: A); albums without a number are one group at the end,
letter 0, as Finder's group without a name. Without it the iPod Video scrolls a label's albums very slowly.

Written like a Mixes change: the database must read back byte for byte and have the known layout, and a
copy of the old one is kept on the iPod, so Clickwheel's Prepare for Sync puts Finder's version back.
Nothing is written when the iPod already has exactly this list.

  python3 scripts/catalog_list.py /Volumes/iPod --dry-run     # shows the order, writes nothing
  python3 scripts/catalog_list.py /Volumes/iPod               # writes the list to the iPod
  python3 scripts/catalog_list.py /Volumes/iPod --check       # is the list there and up to date? (--json)
  python3 scripts/catalog_list.py --file COPY                 # on a copy of an iTunesDB (in place)
"""
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mixes as m  # noqa: E402

SORT_NUMBER = 24                     # the loader maps it to slot 0x24 (osos 0x10A15C); Finder never writes it
ALBUM_INDEX = 4                      # Finder's album list: album, disc, track
CATALOG = re.compile(r'\[\s*([A-Za-z]+)\s*-?\s*(\d+)\s*\]')
ALBUM = 3                            # mhod type of the album name


def catalog(album):
    hit = CATALOG.search(album or '')
    return (hit.group(1).upper(), int(hit.group(2))) if hit else None


def index(master, sort_number):
    for x in master.kids(b'mhod'):
        if x.u32(12) == 52 and len(x.raw) >= 48 and struct.unpack_from('<I', x.raw, 0)[0] == sort_number:
            return x
    return None


def catalog_order(root, master):
    """Track places (in the track list) by catalog number; ties keep Finder's album order."""
    tracks = m.section(root, 1).kids(b'mhit')
    album = index(master, ALBUM_INDEX)
    if album is None:
        raise SystemExit('ERROR: the database has no album list (sort number 4); sync it with Finder first')
    cnt = struct.unpack_from('<I', album.raw, 4)[0]
    finder = list(struct.unpack_from(f'<{cnt}I', album.raw, 48))
    if sorted(finder) != list(range(len(tracks))):
        raise SystemExit('ERROR: the album list does not cover every track once; not changing anything')
    place = {t: n for n, t in enumerate(finder)}

    def key(i):
        name = m.strings(tracks[i]).get(ALBUM) or ''
        c = catalog(name)
        return (0, c[0], c[1], place[i]) if c else (1, m.sort_key(name), '', place[i])
    return sorted(finder, key=key)


def jump(master, sort_number):
    """The letter jump table (mhod 53) of a sorted list, or None."""
    for x in master.kids(b'mhod'):
        if x.u32(12) == 53 and len(x.raw) >= 16 and struct.unpack_from('<I', x.raw, 0)[0] == sort_number:
            return x
    return None


def jump_runs(root, order):
    """The jump table's entries (letter, first place, count) for the catalog list: the catalog code's first
    letter, then one group (letter 0) for the albums without a number."""
    tracks = m.section(root, 1).kids(b'mhit')
    runs = []
    for n, i in enumerate(order):
        c = catalog(m.strings(tracks[i]).get(ALBUM) or '')
        letter = ord(c[0][0]) if c else 0
        if runs and runs[-1][0] == letter:
            runs[-1][2] += 1
        else:
            runs.append([letter, n, 1])
    return [tuple(r) for r in runs]


def jump_raw(runs):
    return struct.pack('<II', SORT_NUMBER, len(runs)) + bytes(8) + b''.join(struct.pack('<III', *r) for r in runs)


def current(root):
    """Whether both master playlists hold exactly the catalog list for this database (and its jump table,
    where Finder writes them)."""
    for typ in (3, 2):
        lst = m.section(root, typ)
        master = next((p for p in (lst.kids(b'mhyp') if lst else []) if p.header[20] == 1), None)
        x = index(master, SORT_NUMBER) if master else None
        if x is None:
            return False
        cnt = struct.unpack_from('<I', x.raw, 4)[0]
        try:
            order = catalog_order(root, master)
            if list(struct.unpack_from(f'<{cnt}I', x.raw, 48)) != order:
                return False
        except SystemExit:
            return False
        j = jump(master, SORT_NUMBER)
        if jump(master, ALBUM_INDEX) is not None:
            if j is None or j.raw != jump_raw(jump_runs(root, order)):
                return False
        elif j is not None:
            return False
    return True


def add_catalog_list(root):
    """Adds (or replaces) the catalog list in both master playlists. Returns the order (track places)."""
    order = None
    for typ in (3, 2):
        lst = m.section(root, typ)
        master = next((p for p in (lst.kids(b'mhyp') if lst else []) if p.header[20] == 1), None)
        if master is None:
            raise SystemExit(f'ERROR: no master playlist in section {typ}; not changing anything')
        order = catalog_order(root, master)
        for old in (index(master, SORT_NUMBER), jump(master, SORT_NUMBER)):
            if old is not None:
                master.children.remove(old)
        template = index(master, ALBUM_INDEX)        # same header as Finder's own lists
        raw = struct.pack('<II', SORT_NUMBER, len(order)) + bytes(40) + b''.join(struct.pack('<I', v) for v in order)
        new = m.Chunk(b'mhod', bytes(template.header), raw=raw)
        last = max(i for i, c in enumerate(master.children) if c.tag == b'mhod')
        master.children.insert(last + 1, new)
        finder_jump = jump(master, ALBUM_INDEX)      # Finder writes jump tables here: one after the list too
        if finder_jump is not None:
            master.children.insert(last + 2, m.Chunk(b'mhod', bytes(finder_jump.header),
                                                     raw=jump_raw(jump_runs(root, order))))
    return order


def main():
    a = sys.argv[1:]
    if not a or a[0] in ('-h', '--help'):
        raise SystemExit(__doc__)
    ipod = None if a[0] == '--file' else a[0]
    path = a[1] if a[0] == '--file' else os.path.join(ipod, 'iPod_Control', 'iTunes', 'iTunesDB')
    if '--check' in a:
        root = m.load(path)[1]
        ok = current(root)
        if '--json' in a:
            import json
            print(json.dumps({'present': ok}))
        else:
            print('OK: the catalog list is up to date' if ok else 'the catalog list is missing or out of date')
        return
    raw, root = m.load_for_write(path)
    if current(root):
        print('OK: the catalog list is already up to date; nothing written')
        return
    order = add_catalog_list(root)
    tracks = m.section(root, 1).kids(b'mhit')
    albums = []
    for i in order:
        name = m.strings(tracks[i]).get(ALBUM) or ''
        if not albums or albums[-1] != name:
            albums.append(name)
    print(f'catalog list (sort number {SORT_NUMBER}): {len(order)} tracks, {len(albums)} albums, '
          f'{sum(1 for x in albums if catalog(x))} with a catalog number')
    print('   first: ' + ' | '.join(albums[:6]))
    if '--dry-run' in a:
        print('dry run: nothing written')
        return
    if ipod:
        m.write_db(path, root, m.backup_dir(ipod))
        print('OK: wrote the catalog list. Prepare for Sync in Clickwheel puts Finder\'s version back.')
    else:
        new = m.serialize(root)
        m.load_bytes(new)
        open(path, 'wb').write(new)
        print(f'OK: wrote the catalog list to {path}')


if __name__ == '__main__':
    main()
