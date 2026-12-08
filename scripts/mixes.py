#!/usr/bin/env python3
"""Turn the songs in your mix playlists into podcast episodes, so they show up under Podcasts (Mixes).

Usage:
  mixes.py list IPOD_ROOT                              read-only: the podcast series and episodes
  mixes.py scan IPOD_ROOT [--prefix mix_] [--json]    read-only: playlists named mix_… and what convert would do
  mixes.py convert IPOD_ROOT [--prefix mix_]
                                                      turn the songs in every mix_… playlist into podcast
                                                      episodes of a series named after the playlist (mix_Abriss
                                                      -> "Abriss"); songs already converted are left alone
  mixes.py restore IPOD_ROOT [--also DIR]              put back the database Finder last wrote (before syncing
                                                      in Finder, and to undo): only while the iPod holds
                                                      what Clickwheel wrote
  mixes.py rebuild IPOD_ROOT [--prefix mix_]           the same without that copy: the episodes become songs
                                                      again, in playlists <prefix><series> (mix_Abriss);
                                                      release dates can't come back, so Finder copies the
                                                      mixes that have one again when it syncs
  mixes.py roundtrip ITUNESDB                          read-only check: parse + write gives the same bytes

IPOD_ROOT is the iPod's mount point (/Volumes/iPod) or a test folder with the same layout
(iPod_Control/iTunes/iTunesDB). `convert` changes only the database, never the music files: before
writing it checks the database is the layout Finder writes for an iPod 4G or iPod Video (0x75) and reads
back byte for byte; a copy of the old one goes to the iPod first (a hidden folder .clickwheel on its data
volume, so any Mac can put Finder's version back with `restore`; --backup DIR keeps them elsewhere, --also DIR
looks there too: where earlier versions kept them). Apple's original pictures are kept in the same
hidden folder (.clickwheel/originals, scripts/originals.py).

iTunesDB is a tree of chunks: a 4-byte tag, u32 header length at +4, and at +8 either the total length
(mhbd, mhsd, mhit, mhyp, mhip, mhia, mhii, mhod) or the number of children (the lists mhlt, mhlp,
mhla, mhli). What makes a track a podcast (found by comparing with Finder's own podcast on an iPod
Video, iTunesDB version 0x75):
  mhit  +0xD0 media type 5 (audio + podcast); +0xA5..0xA7 skip when shuffling, remember position,
        podcast flag = 1; +0x120 album id (the series' mhia).
  mhsd type 3: master playlist ("iPod", all tracks) + "Podcasts" (mhyp +0x2A = 1), grouped: a header
        mhip (+0x10 = 0x100, the series name in an mhod type 1) and the episodes (+0x20 = header id).
  mhsd type 2: the same master playlist + a flat "Podcasts" playlist.
  mhsd type 4: an album (mhia) per series.
The master playlist's sort indices (mhod 52) get the new track appended; podcasts don't appear in
the music menus, so their exact place doesn't matter (to be done properly later).
"""
import copy, os, random, re, shutil, struct, sys, time

LISTS = {b'mhlt', b'mhlp', b'mhla', b'mhli'}
MAC_EPOCH = 2082844800  # seconds between 1904-01-01 and 1970-01-01
BACKUP_FOLDER = os.path.join('.clickwheel', 'itunesdb-backups')   # on the iPod's data volume

# Templates for creating the Podcasts playlist when the iPod has none (no podcast was ever synced):
# the header Finder wrote for it on an iPod Video (iTunesDB 0x75), its view settings (mhod 100), and a
# series header item. Ids and dates are replaced when used.
PODCAST_PLAYLIST_HDR = bytes.fromhex(
    '6d687970b8000000e2050000030000000200000000000000886033e7614073de26ea3705000000000100010003000000'
    '000000000000000000000000eb7b5dd1fa961c29614073de26ea37050000000000000b0000000000cd6133e700000000'
    '000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000'
    '00000000000000000000000000000000000000000000000000000000000000000000000000000000')
PODCAST_VIEW_MHOD_HDR = bytes.fromhex('6d686f641800000088020000640000000000000000000000')
PODCAST_VIEW_MHOD = bytes.fromhex(
    '000000000000000000000000000000000000010003000000000000000000000000000000000000000000000000000000'
    '000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000'
    '000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000'
    '000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000'
    '000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000'
    '000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000'
    '000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000'
    '000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000'
    '000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000'
    '000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000'
    '000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000'
    '000000000000000000000000000000008c00000000000000000000000000000000000000000000000000000000000000'
    '000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000')
# The playlists `rebuild` puts back, as Finder wrote them for the mix playlists (iTunesDB 0x75; both
# sections hold the same playlist). Ids and dates are replaced when used; +0x28 and +0x2C are settings.
MIX_PLAYLIST_HDR = (b'mhyp' + struct.pack('<I', 184)).ljust(0x28, b'\0') + struct.pack('<II', 1, 1).ljust(184 - 0x28, b'\0')
MIX_ITEM_HDR = (b'mhip' + struct.pack('<I', 76)).ljust(76, b'\0')
POSITION_MHOD_HDR = bytes.fromhex('6d686f64180000002c000000640000000000000000000000')
GROUP_ITEM_HDR = bytes.fromhex(
    '6d6869704c0000008e0000000100000000010000fa14000000000000000000000000000044b997a716cc4244'
    '0000000000000000000000000000000032118b4a032a8cf00000000000000000')


class Chunk:
    """One chunk: tag, header bytes (with the length/count fields as read), children."""
    def __init__(self, tag, header, children=None, raw=None):
        self.tag, self.header, self.children, self.raw = tag, bytearray(header), children or [], raw

    def u32(self, off): return struct.unpack_from('<I', self.header, off)[0]
    def set32(self, off, v): struct.pack_into('<I', self.header, off, v & 0xFFFFFFFF)
    def kids(self, tag): return [c for c in self.children if c.tag == tag]

    def __repr__(self): return f'<{self.tag.decode()} {len(self.children)}>'


def parse(db, pos=0):
    """Parse the chunk at pos; returns (chunk, end)."""
    tag = db[pos:pos + 4]
    hlen = struct.unpack_from('<I', db, pos + 4)[0]
    second = struct.unpack_from('<I', db, pos + 8)[0]
    header = db[pos:pos + hlen]
    if tag == b'mhod':
        return Chunk(tag, header, raw=db[pos + hlen:pos + second]), pos + second
    if tag == b'mhsd' and db[pos + hlen:pos + hlen + 2] != b'mh':
        # a section without chunks, kept as Finder wrote it: e.g. type 9, a 32-character hex id
        # (Finder on macOS 27, December 2026)
        return Chunk(tag, header, raw=db[pos + hlen:pos + second]), pos + second
    if tag in LISTS:
        c, p = Chunk(tag, header), pos + hlen
        for _ in range(second):
            child, p = parse(db, p)
            c.children.append(child)
        return c, p
    end = pos + second
    c, p = Chunk(tag, header), pos + hlen
    while p < end:
        child, p = parse(db, p)
        c.children.append(child)
    if p != end:
        raise ValueError(f'{tag} at {pos:#x}: children end at {p:#x}, chunk at {end:#x}')
    return c, end


def serialize(c):
    """Bytes of a chunk, with its total length and counts recalculated."""
    if c.raw is not None:                      # mhod, or a section kept as raw bytes
        c.set32(8, len(c.header) + len(c.raw))
        return bytes(c.header) + c.raw
    body = b''.join(serialize(k) for k in c.children)
    if c.tag in LISTS:
        c.set32(8, len(c.children))
    else:
        c.set32(8, len(c.header) + len(body))
        if c.tag in (b'mhit', b'mhia', b'mhip', b'mhii'):
            c.set32(12, len(c.children))
        elif c.tag == b'mhyp':
            c.set32(12, len(c.kids(b'mhod')))
            c.set32(16, len(c.kids(b'mhip')))
        elif c.tag == b'mhbd':
            c.set32(20, len(c.children))
    return bytes(c.header) + body


def load(path):
    db = open(path, 'rb').read()
    if db[:4] != b'mhbd':
        raise SystemExit('ERROR: not an iTunesDB')
    root, end = parse(db)
    if end != len(db):
        raise SystemExit(f'ERROR: iTunesDB has {len(db) - end} unexpected bytes at the end')
    return db, root


# The database layout mixes.py knows: what Finder writes for an iPod Video (iTunesDB version 0x75).
KNOWN_VERSION = 0x75
KNOWN_HEADERS = {b'mhit': 624, b'mhyp': 184, b'mhip': 76}


def load_for_write(dbpath):
    """Read the database to change it: it must read back byte for byte and be the layout we know."""
    try:
        raw, root = load(dbpath)
    except OSError:
        raise SystemExit('ERROR: no music database on the iPod (sync it with Finder once first)')
    except (ValueError, struct.error):
        raise SystemExit('ERROR: the iPod\'s music database could not be read; not changing it')
    if serialize(load(dbpath)[1]) != raw:
        raise SystemExit('ERROR: this iTunesDB does not read back byte for byte; not changing it')
    if root.u32(0x10) != KNOWN_VERSION:
        raise SystemExit(f'ERROR: this music database (version {root.u32(0x10):#x}) is not one Clickwheel knows; not changing it')
    if any(section(root, t) is None for t in (1, 2, 3, 4)):
        raise SystemExit('ERROR: this music database is missing a part Clickwheel expects; not changing it')

    def walk(c):
        yield c
        for k in c.children:
            yield from walk(k)
    for c in walk(root):
        want = KNOWN_HEADERS.get(c.tag)
        if want and len(c.header) != want:
            raise SystemExit(f'ERROR: unexpected {c.tag.decode()} records in this music database; not changing it')
    return raw, root


def section(root, typ):
    for s in root.kids(b'mhsd'):
        if s.u32(12) == typ:
            return s.children[0] if s.children else None      # (a section kept as raw bytes: none)
    return None


def string_mhod(typ, text):
    """A UTF-16 string mhod (title, artist, album, genre, location, …)."""
    data = text.encode('utf-16-le')
    h = bytearray(40)
    h[0:4] = b'mhod'
    struct.pack_into('<IIIIIIIII', h, 4, 24, 40 + len(data), typ, 0, 0, 1, len(data), 1, 0)
    return Chunk(b'mhod', h[:24], raw=bytes(h[24:]) + data)


def mhod_text(m):
    if len(m.raw) < 16:
        return None
    n, enc = struct.unpack_from('<II', m.raw, 4)
    return m.raw[16:16 + n].decode('utf-8' if enc == 2 else 'utf-16-le', 'replace')


def strings(c):
    return {m.u32(12): mhod_text(m) for m in c.kids(b'mhod') if m.u32(12) < 50}


NUMBER_PREFIX = re.compile(r'^#\d+ - ')


def numbered_title(t, n):
    """The title with its episode number in front, as podcasts do it: "#3 - Title". A number Clickwheel put
    there before is replaced, not repeated."""
    base = NUMBER_PREFIX.sub('', strings(t).get(1) or '')
    return f'#{n} - {base}' if base else f'#{n}'


def title_number(t):
    """The episode number in a title Clickwheel numbered before ("#29 - …"), or None."""
    m = re.match(r'^#(\d+) - ', strings(t).get(1) or '')
    return int(m.group(1)) if m else None


def set_string(t, typ, text, at=0):
    mh = [m for m in t.kids(b'mhod') if m.u32(12) == typ]
    if mh:
        t.children[t.children.index(mh[0])] = string_mhod(typ, text)
    else:
        t.children.insert(at, string_mhod(typ, text))


def comment_date(t):
    """A date mm/dd/yyyy (as the iPod shows dates, e.g. 10/29/2026) in the song's comment (mhod 8, the
    Comments field in Music) as a UTC timestamp at midday, or None."""
    import calendar
    m = re.search(r'(?<!\d)(\d{1,2})/(\d{1,2})/(\d{4})(?!\d)', strings(t).get(8) or '')
    if not m:
        return None
    mo, d, y = map(int, m.groups())
    try:
        return calendar.timegm((y, mo, d, 12, 0, 0)) if 1 <= mo <= 12 and 1 <= d <= 31 else None
    except (ValueError, OverflowError):
        return None


def episode_numbers(tracks, ids):
    """{track id: episode number} for the mixes of one series (ids in their playlist order): by date,
    the oldest #1 (episode_date: the date in its comment, else when it was added to Music), so the numbers
    follow the order the iPod lists them in (newest first). Mixes of the same date: in playlist order."""
    order = sorted(range(len(ids)), key=lambda k: (episode_date(tracks[ids[k]], 0), k))
    return {ids[k]: n + 1 for n, k in enumerate(order)}


def episode_date(t, n):
    """The release date (UTC) an episode gets: the date in its comment (mm/dd/yyyy), else the date it was
    added to Music. Plus its number n in seconds, so mixes of the same date are ordered by it (the iPod
    lists the newest first, so the highest number comes first)."""
    base = comment_date(t)
    if base is None:
        base = t.u32(0x68) - MAC_EPOCH - time.localtime().tm_gmtoff if t.u32(0x68) else int(time.time())
    return base + n


def fix_episode(t, series, n=None, apply=True, source=None):
    """Make t a complete episode of series: podcast flags, the series as its album (the iPod shows it
    under the title while playing) and, with its number n (episode_numbers: by date), "#n - " in the
    title and the release date. Without n (a mix whose playlist is already hidden) the number and date stay
    as they are (a date only if it has none). Returns True if anything changes (apply=False: would)."""
    changed = t.u32(0xD0) != 5 or bytes(t.header[0xa5:0xa8]) != b'\1\1\1' or t.header[0x197] != 1
    changed |= strings(t).get(3) != series
    changed |= source is not None and bytes(t.header[0x124:0x12c]) != source
    when = None
    if n is not None:
        when = episode_date(t, n) + MAC_EPOCH
        changed |= t.u32(0x8c) != when or strings(t).get(1) != numbered_title(t, n)
    elif t.u32(0x8c) == 0:
        when = episode_date(t, 0) + MAC_EPOCH
        changed = True
    if apply and changed:
        mark_episode(t)
        if source is not None:
            t.header[0x124:0x12c] = source
        set_string(t, 3, series, at=1)
        if when is not None:
            set_podcast_date(t, when - MAC_EPOCH)
        if n is not None:
            set_string(t, 1, numbered_title(t, n))
    return changed


def series_of(root):
    """{track id: series name} for the episodes in the grouped Podcasts playlist."""
    (_, pod3), _ = podcast_lists(root)
    out, cur = {}, None
    for ip in (pod3.kids(b'mhip') if pod3 else []):
        if ip.u32(16) & 0x100:
            cur = strings(ip).get(1) or ''
        elif cur is not None:
            out[ip.u32(24)] = cur
    return out


def mixes_source(root):
    """The source-library id Clickwheel gives its mixes (mhit +0x124): derived from the music library's
    (mhbd +0x24) but not equal to it, like Finder's podcasts, which carry the Podcasts library's id. (It
    doesn't keep them out of Songs: the iPod 4G and Video list podcasts there too.)"""
    import hashlib
    return hashlib.sha256(b'Clickwheel Mixes' + bytes(root.header[0x24:0x2c])).digest()[:8]


def mark_episode(t):
    """The podcast flags of a track, as Finder sets them on its own podcast episodes: media type 5 (audio +
    podcast), skip when shuffling, remember position, podcast (+0xA5..0xA7), and +0x197 = 1 (Finder sets
    it on podcasts; the iPod 4G and Video still list them under Songs, as Finder's own podcasts)."""
    t.set32(0xD0, 5)
    t.header[0xa5], t.header[0xa6], t.header[0xa7] = 1, 1, 1
    t.header[0x197] = 1


def set_podcast_date(t, when_utc):
    """The episode's release date (mhit +0x8C, seconds since 1904 in UTC, as Finder writes it) and the
    podcast byte at +0x92 that Finder sets too."""
    t.set32(0x8c, when_utc + MAC_EPOCH)
    t.header[0x92] = 1


# Sort indices (mhod 52) of the master playlists that Clickwheel re-sorts for mixes, because it changes
# the field they sort by: by title (types 3, 29, 30, 31: Songs) and by album (type 4: the series).
TITLE_INDICES = (3, 29, 30, 31)
ALBUM_INDICES = (4,)


def sort_key(text):
    """Roughly how Finder sorts titles in the iPod's indices: case and a leading "The "/"A "/"An " and
    punctuation ignored; letters A–Z first, then everything starting with a digit, by its number
    ("The 11th Hour", "22", "#187 - …", "393", "1991")."""
    t = (text or '').strip().casefold()
    if not t:
        return (3, 0, '')                          # no title / album: at the end, like Finder
    for art in ('the ', 'a ', 'an '):
        if t.startswith(art):
            t = t[len(art):]
            break
    t = t.lstrip('#"\'([{¡¿*-–—.… ')
    m = re.match(r'(\d+)', t)
    if m:
        return (1, int(m.group(1)), t[m.end():])
    return (0, 0, t)


def _jump_entries(j):
    n = struct.unpack_from('<I', j.raw, 4)[0]
    return [list(struct.unpack_from('<III', j.raw, 16 + 12 * k)) for k in range(n)], n


def _set_jump_entries(j, entries, n_old):
    j.raw = j.raw[:4] + struct.pack('<I', len(entries)) + j.raw[8:16] \
        + b''.join(struct.pack('<III', *e) for e in entries) + j.raw[16 + 12 * n_old:]


def resort_mixes(root, positions):
    """Put mixes (their places in the track list) where Finder would sort their new title and album in the
    title and album indices (mhod 52), keeping the letter jump tables (mhod 53: per letter its first entry
    and number of entries) right. The iPod Video lists Songs in that order; podcasts are listed there too,
    so a "#n - …" mix lands with the numbers at the end, like Finder's own podcasts. Returns True if an
    index changed."""
    tracks = section(root, 1).kids(b'mhit')
    positions = [p for p in positions if 0 <= p < len(tracks)]
    if not positions:
        return False
    changed = False
    for typ in (2, 3):
        lst = section(root, typ)
        for pl in (lst.kids(b'mhyp') if lst else []):
            if pl.header[20] != 1:
                continue
            jumps = {struct.unpack_from('<I', x.raw, 0)[0]: x for x in pl.kids(b'mhod') if x.u32(12) == 53 and len(x.raw) >= 16}
            for x in pl.kids(b'mhod'):
                if x.u32(12) != 52 or len(x.raw) < 48:
                    continue
                st, cnt = struct.unpack_from('<II', x.raw, 0)
                field = 1 if st in TITLE_INDICES else 3 if st in ALBUM_INDICES else None
                if field is None:
                    continue
                old = list(struct.unpack_from(f'<{cnt}I', x.raw, 48))
                def key(i):
                    if i >= len(tracks):
                        return (4, 0, '')
                    k = sort_key(strings(tracks[i]).get(field))
                    # without an album, Finder sorts by title (as it does without a title: the end)
                    return k + (sort_key(strings(tracks[i]).get(1)),) if k[0] == 3 and field == 3 else k
                mine = set(positions)
                j = jumps.get(st)
                entries, n_old = _jump_entries(j) if j is not None else ([], 0)
                letter = {}                            # Finder's letter of each track (from the old jump table)
                for l, start, count in entries:
                    for k in range(start, min(start + count, len(old))):
                        letter[old[k]] = l
                new = [v for v in old if v not in mine]
                for p in sorted(mine, key=key):        # after the last entry that sorts before or with it
                    k = key(p)
                    at = 0
                    for n, v in enumerate(new):
                        if key(v) <= k:
                            at = n + 1
                    new.insert(at, p)
                    if k[0] == 3:
                        letter[p] = 0                  # no title / album: Finder's own group, letter 0
                        continue
                    # its letter: that of a neighbour in the same group (letters / numbers), the next one first
                    around = [new[n] for n in (at + 1, at - 1) if 0 <= n < len(new) and new[n] in letter]
                    same = [v for v in around if key(v)[0] == k[0]]
                    if same or around:
                        letter[p] = letter[(same or around)[0]]
                if new != old:
                    changed = True
                    x.raw = x.raw[:4] + struct.pack('<I', len(new)) + x.raw[8:48] \
                        + b''.join(struct.pack('<I', v) for v in new) + x.raw[48 + 4 * cnt:]
                    if j is not None:
                        runs = []                      # the jump table again: each letter's first place and count
                        for n, v in enumerate(new):
                            l = letter.get(v)
                            if runs and runs[-1][0] == l:
                                runs[-1][2] += 1
                            else:
                                runs.append([l, n, 1])
                        if all(r[0] is not None for r in runs) and len({r[0] for r in runs}) == len(runs):
                            _set_jump_entries(j, runs, n_old)
    return changed


def podcast_lists(root):
    """(master and Podcasts playlists in section 3, the same in section 2)."""
    out = []
    for typ in (3, 2):
        lst = section(root, typ)
        pls = lst.kids(b'mhyp') if lst else []
        master = next((p for p in pls if p.header[20] == 1), None)
        pod = next((p for p in pls if struct.unpack_from('<H', p.header, 42)[0] == 1), None)
        out.append((master, pod))
    return out


def ensure_podcasts(root, now):
    """The Podcasts playlists of sections 3 and 2, created after the master playlist if missing."""
    made = []
    for typ in (3, 2):
        lst = section(root, typ)
        pls = lst.kids(b'mhyp')
        if any(struct.unpack_from('<H', p.header, 42)[0] == 1 for p in pls):
            continue
        master = next(p for p in pls if p.header[20] == 1)
        pl = Chunk(b'mhyp', PODCAST_PLAYLIST_HDR)
        # Header fields (from Finder's own Podcasts playlist): +0x18 and +0x6c dates; +0x1c and +0x44 the
        # playlist's persistent id (twice); +0x3c the id of the library its tracks come from (for songs
        # would be the music library's id, mhbd +0x24; for mixes: mixes_source); +0x50 onward settings, kept.
        pid = random.getrandbits(64)
        struct.pack_into('<Q', pl.header, 0x1c, pid)
        struct.pack_into('<Q', pl.header, 0x44, pid)
        pl.header[0x3c:0x44] = mixes_source(root)
        pl.set32(0x18, now)
        pl.set32(0x6c, now)
        view = Chunk(b'mhod', PODCAST_VIEW_MHOD_HDR, raw=PODCAST_VIEW_MHOD)
        extra = [Chunk(b'mhod', m.header, raw=m.raw) for m in master.kids(b'mhod') if m.u32(12) == 102]
        pl.children = [string_mhod(1, 'Podcasts'), view] + extra
        lst.children.insert(lst.children.index(master) + 1, pl)
        made.append(typ)
    return made


def list_mixes(root):
    tracks = {t.u32(16): t for t in section(root, 1).kids(b'mhit')}
    (_, pod3), _ = podcast_lists(root)
    if not pod3:
        print('no Podcasts playlist')
        return
    groups = {}
    for ip in pod3.kids(b'mhip'):
        if ip.u32(16) & 0x100:
            groups[ip.u32(20)] = strings(ip).get(1, '?')
            print(f'series: {groups[ip.u32(20)]}')
        else:
            t = tracks.get(ip.u32(24))
            s = strings(t) if t else {}
            print(f'  episode: {s.get(1, "?")}  ({s.get(2, "?")})')


def sha256(path):
    import hashlib
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def backup_dir(ipod, backup=None):
    """Where the copies of the database are kept: on the iPod itself, in a hidden folder, so Prepare for Sync
    works from any Mac (and survives a cleaned-up Application Support folder), unless a folder is given."""
    return backup or os.path.join(ipod, BACKUP_FOLDER)


def write_db(dbpath, root, backup, added_files=()):
    """Write the database back (after a full read-back check), keeping a copy of the old one. Next to the
    copy, <copy>.after records what was written (its sha256, and files copied onto the iPod), so `undo`
    can put the copy back only while the iPod still holds exactly this database. The record is written
    before the database: if Clickwheel stops in between, an unused record is harmless (pruned later),
    while a database without its record could never be put back to Finder's."""
    import hashlib, json
    new = serialize(root)
    load_bytes(new)
    copy = None
    if backup:
        copy = os.path.join(backup, time.strftime('iTunesDB-%Y%m%d-%H%M%S'))
        n = 1
        while os.path.exists(copy):
            n += 1
            copy = os.path.join(backup, time.strftime('iTunesDB-%Y%m%d-%H%M%S') + f'-{n}')
        try:
            os.makedirs(backup, exist_ok=True)
            shutil.copy2(dbpath, copy)
            with open(copy, 'rb+') as f:           # (Finder's version: on the disk before anything changes)
                os.fsync(f.fileno())
            with open(copy + '.after', 'w') as f:
                json.dump({'sha256': hashlib.sha256(new).hexdigest(), 'files': list(added_files)}, f)
                f.flush()
                os.fsync(f.fileno())
        except OSError as e:
            raise SystemExit(f'ERROR: could not keep a copy of the database in {backup} ({e.strerror}); not changing it')
    tmp = dbpath + '.clickwheel'
    with open(tmp, 'wb') as f:
        f.write(new)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, dbpath)
    if open(dbpath, 'rb').read() != new:
        raise SystemExit('ERROR: the database on the iPod does not match what was written')


def finder_version(ipod, backup=None, also=()):
    """The copy of the database Finder last wrote, from before all of Clickwheel's changes since: follow
    the backups back from the iPod's database now (each <copy>.after records what Clickwheel wrote over
    that copy) until a copy Clickwheel didn't write. None if the iPod's database isn't Clickwheel's (e.g.
    Finder synced since), or there are no backups. The copies are on the iPod (backup_dir); `also` are
    folders to look in too (read only: where earlier versions kept them, on the Mac)."""
    import json
    dbpath = os.path.join(ipod, 'iPod_Control', 'iTunes', 'iTunesDB')
    if not os.path.exists(dbpath):
        return None
    wrote = {}                                         # sha256 Clickwheel wrote -> the copy from before
    for folder in (backup_dir(ipod, backup), *also):
        if not folder or not os.path.isdir(folder):
            continue
        for name in os.listdir(folder):
            if name.endswith('.after') and os.path.exists(os.path.join(folder, name[:-6])):
                try:
                    with open(os.path.join(folder, name)) as f:
                        wrote.setdefault(json.load(f)['sha256'], os.path.join(folder, name[:-6]))
                except (OSError, ValueError, KeyError):
                    continue
    cur, found, chain = sha256(dbpath), None, []
    while cur in wrote and wrote[cur] not in chain:
        found = wrote[cur]
        chain.append(found)
        cur = sha256(found)
    return (found, chain) if found else None


def prune_backups(ipod, keep=()):
    """Remove the copies in the iPod's own folder that no restore can use any more (a sync in Finder wrote
    its own database since), apart from the chain the iPod's database now leads back through."""
    folder = backup_dir(ipod)
    if not os.path.isdir(folder):
        return
    keep = set(keep) | set((finder_version(ipod) or (None, []))[1])
    for name in os.listdir(folder):
        if name.startswith('iTunesDB-') and os.path.join(folder, name.removesuffix('.after')) not in keep:
            os.remove(os.path.join(folder, name))


def restore_finder(ipod, backup=None, also=()):
    """Put back the database Finder last wrote, so a sync in Finder sees its own database (it would copy
    every converted mix again otherwise). Also the way to undo the Mixes."""
    found = finder_version(ipod, backup, also)
    if not found:
        raise SystemExit('ERROR: nothing to put back: the iPod\'s database is not one Clickwheel wrote (for example after a sync in Finder)')
    copy, chain = found
    raw, _ = load(copy)                                 # the copy must be a readable database
    dbpath = os.path.join(ipod, 'iPod_Control', 'iTunes', 'iTunesDB')
    tmp = dbpath + '.clickwheel'
    with open(tmp, 'wb') as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, dbpath)
    if open(dbpath, 'rb').read() != raw:
        raise SystemExit('ERROR: the database on the iPod does not match the copy that was put back')
    for c in chain:
        if os.path.exists(c + '.after'):
            os.remove(c + '.after')
        if os.path.dirname(c) == backup_dir(ipod):      # the iPod's database is this copy now
            os.remove(c)
    prune_backups(ipod)
    print(f'OK: put back the database Finder wrote ({os.path.basename(copy)}, {len(chain)} change(s) undone)')


def check_prefix(prefix):
    """The playlist name prefix must have text: an empty one would match (and convert, and hide) every
    playlist."""
    if not prefix or not prefix.strip():
        raise SystemExit('ERROR: the playlist prefix is empty; it would match every playlist')


def mix_playlists(root, prefix):
    """[(series, [track ids])] for the regular playlists whose name starts with prefix (case-insensitive)."""
    out = []
    for p in section(root, 2).kids(b'mhyp'):
        name = strings(p).get(1) or ''
        if p.header[20] == 1 or struct.unpack_from('<H', p.header, 42)[0] == 1:
            continue                                   # the master playlist, the Podcasts playlist
        if name.lower().startswith(prefix.lower()):
            series = name[len(prefix):].strip(' _-') or name
            out.append((series, [ip.u32(24) for ip in p.kids(b'mhip') if not ip.u32(16) & 0x100]))
    return out


def own_episodes(root):
    """Episodes in the Podcasts playlist that came from the music library (+0x124 = the music library's id,
    mhbd +0x24), i.e. mixes, not podcasts Finder synced from the Podcasts app."""
    tracks = {t.u32(16): t for t in section(root, 1).kids(b'mhit')}
    (_, pod3), _ = podcast_lists(root)
    ours = {bytes(root.header[0x24:0x2c]), mixes_source(root)}   # (older conversions kept the music library's)
    ids = [ip.u32(24) for ip in (pod3.kids(b'mhip') if pod3 else []) if not ip.u32(16) & 0x100]
    return [tracks[i] for i in ids if i in tracks and tracks[i].u32(0xD0) & 4 and bytes(tracks[i].header[0x124:0x12c]) in ours]


def scan(root, prefix, ipod=None):
    check_prefix(prefix)
    tracks = {t.u32(16): t for t in section(root, 1).kids(b'mhit')}
    (_, pod3), (_, pod2) = podcast_lists(root)
    in_pod = {ip.u32(24) for ip in pod3.kids(b'mhip')} if pod3 else set()
    result, seen = [], set()
    for series, ids in mix_playlists(root, prefix):
        # a song in two mix playlists becomes an episode of the first one only (as in convert)
        audio = [i for i in ids if i in tracks and tracks[i].u32(0xD0) & 1 and i not in seen]
        seen.update(audio)
        pos = episode_numbers(tracks, audio)            # the episode numbers: by date, the oldest #1
        todo = [i for i in audio if not (tracks[i].u32(0xD0) & 4 and i in in_pod) or fix_episode(tracks[i], series, pos[i], apply=False, source=mixes_source(root))]
        result.append({'series': series, 'tracks': len(audio), 'todo': len(todo)})
    series, cur = [], None                             # what the Podcasts menu shows, for the app's preview
    for ip in (pod3.kids(b'mhip') if pod3 else []):
        if ip.u32(16) & 0x100:
            cur = {'name': strings(ip).get(1) or '', 'episodes': []}
            series.append(cur)
        elif cur is not None and ip.u32(24) in tracks:
            cur.setdefault('_eps', []).append(tracks[ip.u32(24)])
    for x in series:                                   # as the iPod lists them: newest first
        eps = sorted(x.pop('_eps', []), key=lambda t: -t.u32(0x8c))
        x['episodes'] = [strings(t).get(1) or '' for t in eps]
    names = series_of(root)                            # mixes converted earlier (their playlist is hidden):
    fix = sum(1 for t in own_episodes(root) if t.u32(16) not in seen   # numbered by their title
              and fix_episode(t, names.get(t.u32(16), ''), title_number(t), apply=False, source=mixes_source(root)))
    return {'playlists': result, 'podcasts_playlist': bool(pod3 and pod2), 'series': series, 'fix': fix,
            'episodes': len(own_episodes(root))}


def convert(ipod, prefix='mix_', backup=None):
    check_prefix(prefix)
    own, backup = backup is None, backup_dir(ipod, backup)
    dbpath = os.path.join(ipod, 'iPod_Control', 'iTunes', 'iTunesDB')
    raw, root = load_for_write(dbpath)
    tracks = {t.u32(16): t for t in section(root, 1).kids(b'mhit')}
    now = int(time.time()) + MAC_EPOCH
    created = ensure_podcasts(root, now)
    src = mixes_source(root)
    (master3, pod3), (master2, pod2) = podcast_lists(root)
    ep_tmpl = next((ip for ip in pod3.kids(b'mhip') if not ip.u32(16) & 0x100), None) or master3.kids(b'mhip')[0]
    hdr_tmpl = next((ip for ip in pod3.kids(b'mhip') if ip.u32(16) & 0x100), None) or Chunk(b'mhip', GROUP_ITEM_HDR)
    all_mhip = [ip for lst in (section(root, 2), section(root, 3)) for p in lst.kids(b'mhyp') for ip in p.kids(b'mhip')]
    ids = iter(range(max([ip.u32(20) for ip in all_mhip] + [0]) + 1, 1 << 31))
    now = int(time.time()) + MAC_EPOCH
    in3 = {ip.u32(24) for ip in pod3.kids(b'mhip')}
    in2 = {ip.u32(24) for ip in pod2.kids(b'mhip')}
    done, seen = 0, set()
    for series, track_ids in mix_playlists(root, prefix):
        group = next((ip for ip in pod3.kids(b'mhip') if ip.u32(16) & 0x100 and strings(ip).get(1) == series), None)
        if group is None:
            group = Chunk(b'mhip', hdr_tmpl.header)
            group.set32(20, next(ids))
            group.set32(24, 0)
            group.set32(28, now)
            group.children = [string_mhod(1, series)]
            struct.pack_into('<Q', group.header, 0x24, random.getrandbits(64))
            struct.pack_into('<Q', group.header, 0x3c, random.getrandbits(64))
            pod3.children.append(group)
        eps = []                                       # the songs that become episodes here
        for tid in track_ids:
            t = tracks.get(tid)
            if t is None or tid in seen or not t.u32(0xD0) & 1:
                continue                               # missing, in two mix playlists, or not audio
            seen.add(tid)
            eps.append(tid)
        number = episode_numbers(tracks, eps)          # the episode numbers: by date, the oldest #1
        for tid in eps:
            t = tracks[tid]
            place = number[tid]
            if t.u32(0xD0) & 4 and tid in in3:
                if fix_episode(t, series, place, source=src):  # already converted: number, date, series as now
                    done += 1
                continue                               # already a podcast episode
            fix_episode(t, series, place, source=src)
            dbid = struct.unpack_from('<Q', t.header, 0x70)[0]
            def item(tmpl, groupref):
                ip = Chunk(b'mhip', tmpl.header)
                n = next(ids)
                ip.set32(16, 0); ip.set32(20, n); ip.set32(24, tid); ip.set32(28, now); ip.set32(32, groupref)
                if len(ip.header) >= 0x34:
                    struct.pack_into('<Q', ip.header, 0x2c, dbid)
                pm = tmpl.kids(b'mhod')
                if pm and pm[0].u32(12) == 100:
                    pos = Chunk(b'mhod', pm[0].header, raw=bytearray(pm[0].raw))
                    struct.pack_into('<I', pos.raw, 0, n)
                    pos.raw = bytes(pos.raw)
                    ip.children = [pos]
                return ip
            if tid not in in3:
                kids = pod3.children
                at = kids.index(group) + 1
                while at < len(kids) and kids[at].tag == b'mhip' and kids[at].u32(32) == group.u32(20):
                    at += 1
                kids.insert(at, item(ep_tmpl, group.u32(20)))
                in3.add(tid)
            if tid not in in2:
                pod2.children.append(item(pod2.kids(b'mhip')[-1] if pod2.kids(b'mhip') else master2.kids(b'mhip')[0], 0))
                in2.add(tid)
            done += 1
    # Mixes converted by an earlier version (their playlist is already hidden): complete them.
    names = series_of(root)
    for t in own_episodes(root):
        if t.u32(16) not in seen and fix_episode(t, names.get(t.u32(16), ''), title_number(t), source=src):
            done += 1
    # The iPod Video lists podcasts under Songs too, in the order of the title index: put the mixes where
    # their "#n - …" title belongs (with the numbers, at the end), and under their series in the album index.
    order = {t.u32(16): i for i, t in enumerate(section(root, 1).kids(b'mhit'))}
    if resort_mixes(root, [order[t.u32(16)] for t in own_episodes(root) if t.u32(16) in order]):
        done = done or 1
    # The mix playlists themselves are no longer needed on the iPod: their songs are under the series now.
    # (A Finder sync brings them back; the next convert hides them again.)
    hidden = 0
    for typ in (2, 3):
        lst = section(root, typ)
        keep = []
        for p in lst.children:
            name = strings(p).get(1) or '' if p.tag == b'mhyp' else ''
            regular = p.tag == b'mhyp' and p.header[20] != 1 and struct.unpack_from('<H', p.header, 42)[0] != 1
            if regular and name.lower().startswith(prefix.lower()):
                hidden += typ == 2
                continue
            keep.append(p)
        lst.children = keep
    if done or hidden:
        if own:
            prune_backups(ipod)
        write_db(dbpath, root, backup)
    print(f'OK: converted {done} track(s) into Mixes episodes, hid {hidden} mix playlist(s)'
          + (' (created the Podcasts playlist)' if created and done else ''))


def unmark_episode(t, library, series):
    """Make an episode a song again, as fix_episode made it one: the reverse of mark_episode and
    set_podcast_date, the number out of the title, the series out of the album. What convert replaced is
    gone: the album the song had (the series is removed, so it has none; most mixes have none), and its
    release date (a sync in Finder writes both again)."""
    t.set32(0xD0, 1)
    t.header[0xa5], t.header[0xa6], t.header[0xa7] = 0, 0, 0
    t.header[0x92] = t.header[0x197] = 0
    t.set32(0x8c, 0)
    t.header[0x124:0x12c] = library
    if strings(t).get(1) is not None:
        set_string(t, 1, NUMBER_PREFIX.sub('', strings(t)[1]))
    t.children = [c for c in t.children if not (c.tag == b'mhod' and c.u32(12) == 3 and mhod_text(c) == series)]


def drop_episodes(root, tids):
    """Take these tracks out of the Podcasts playlists, and the series headers left without episodes. A
    Podcasts playlist Clickwheel made (its source is the mixes') goes when it holds nothing else."""
    ours = {bytes(root.header[0x24:0x2c]), mixes_source(root)}
    for typ in (3, 2):
        lst = section(root, typ)
        for pl in lst.kids(b'mhyp'):
            if struct.unpack_from('<H', pl.header, 42)[0] != 1:
                continue
            gone = [c for c in pl.kids(b'mhip') if not c.u32(16) & 0x100 and c.u32(24) in tids]
            pl.children = [c for c in pl.children if not any(c is g for g in gone)]
            left = {c.u32(32) for c in pl.kids(b'mhip') if not c.u32(16) & 0x100}
            emptied = {g.u32(32) for g in gone} - left
            pl.children = [c for c in pl.children if not (c.tag == b'mhip' and c.u32(16) & 0x100 and c.u32(20) in emptied)]
            if not pl.kids(b'mhip') and bytes(pl.header[0x3c:0x44]) in ours:
                lst.children.remove(pl)


def mix_playlist(root, name, episodes, ids, now):
    """The playlist Finder wrote for a mix playlist, holding these tracks in this order (ids: the item ids
    to use, an iterator). The view settings (mhod 100, 102) are the master playlist's, as Finder writes."""
    pl = Chunk(b'mhyp', MIX_PLAYLIST_HDR)
    pid = random.getrandbits(64)
    struct.pack_into('<Q', pl.header, 0x1c, pid)
    struct.pack_into('<Q', pl.header, 0x44, pid)
    pl.header[0x3c:0x44] = root.header[0x24:0x2c]       # the music library's id: these are songs again
    pl.set32(0x18, now)
    pl.set32(0x58, now)
    master = next(p for p in section(root, 3).kids(b'mhyp') if p.header[20] == 1)
    views = [Chunk(b'mhod', x.header, raw=x.raw) for x in master.kids(b'mhod') if x.u32(12) in (100, 102)]
    if len(views) != 2:
        raise SystemExit('ERROR: the master playlist lacks the view settings Finder writes; not changing the database')
    pl.children = [string_mhod(1, name)] + views
    for t in episodes:
        ip = Chunk(b'mhip', MIX_ITEM_HDR)
        n = next(ids)
        ip.set32(0x14, n)
        ip.set32(0x18, t.u32(16))
        ip.set32(0x1c, now)
        ip.header[0x2c:0x34] = t.header[0x70:0x78]      # the song's persistent id
        struct.pack_into('<Q', ip.header, 0x3c, random.getrandbits(64))
        ip.children = [Chunk(b'mhod', POSITION_MHOD_HDR, raw=struct.pack('<I', n) + bytes(16))]
        pl.children.append(ip)
    return pl


def rebuild(ipod, prefix='mix_', backup=None):
    """Put the mixes back in their playlists without a copy of Finder's database: every episode Clickwheel
    made becomes a song again, in a playlist <prefix><series> in the order of its number (#n), and leaves
    the Podcasts playlists. For an iPod whose copy of Finder's database is gone (restore needs it)."""
    check_prefix(prefix)
    own, backup = backup is None, backup_dir(ipod, backup)
    dbpath = os.path.join(ipod, 'iPod_Control', 'iTunes', 'iTunesDB')
    raw, root = load_for_write(dbpath)
    tracks = section(root, 1).kids(b'mhit')
    order = {t.u32(16): i for i, t in enumerate(tracks)}
    names = series_of(root)
    groups = {}
    for t in own_episodes(root):
        groups.setdefault(names.get(t.u32(16)) or strings(t).get(3) or 'Mixes', []).append(t)
    if not groups:
        print('OK: no Mixes episodes on this iPod; nothing to rebuild')
        return
    for series, eps in groups.items():                  # the playlist order is the number in the title
        eps.sort(key=lambda t: (title_number(t) is None, title_number(t) or 0, order[t.u32(16)]))
        for t in eps:
            unmark_episode(t, bytes(root.header[0x24:0x2c]), series)
    songs = {t.u32(16) for eps in groups.values() for t in eps}
    drop_episodes(root, songs)
    now = int(time.time()) + MAC_EPOCH
    all_mhip = [ip for typ in (2, 3) for p in section(root, typ).kids(b'mhyp') for ip in p.kids(b'mhip')]
    ids = iter(range(max([ip.u32(20) for ip in all_mhip] + [0]) + 1, 1 << 31))
    made = 0
    for series in sorted(groups, key=str.casefold):
        pl = mix_playlist(root, prefix + series, groups[series], ids, now)
        for typ in (3, 2):                              # Finder writes the playlist into both sections
            lst = section(root, typ)
            have = next((p for p in lst.kids(b'mhyp') if p.header[20] != 1 and (strings(p).get(1) or '').lower() == (prefix + series).lower()), None)
            if have is None:
                lst.children.append(copy.deepcopy(pl))
            else:                                       # a mix playlist that came back with a sync: add what's missing
                present = {ip.u32(24) for ip in have.kids(b'mhip')}
                have.children += [copy.deepcopy(ip) for ip in pl.kids(b'mhip') if ip.u32(24) not in present]
        made += 1
    resort_mixes(root, [order[i] for i in songs])       # titles and albums changed back: back in the sorted lists
    if own:
        prune_backups(ipod)
    write_db(dbpath, root, backup)
    print(f'OK: rebuilt {made} playlist(s) with {len(songs)} song(s)')


def strings_album(a):
    return {m.u32(12): mhod_text(m) for m in a.kids(b'mhod')}


def load_bytes(b):
    root, end = parse(b)
    if end != len(b):
        raise ValueError('trailing bytes')
    return root


def options(args):
    """--name value pairs, plus --json as a flag without a value."""
    out, i = {}, 0
    while i < len(args):
        if args[i] == '--json':
            out['--json'] = True
            i += 1
        elif args[i].startswith('--') and i + 1 < len(args):
            out[args[i]] = args[i + 1]
            i += 2
        else:
            raise SystemExit(f'ERROR: unexpected argument {args[i]!r}')
    return out


def main():
    a = sys.argv[1:]
    if len(a) >= 2 and a[0] == 'roundtrip':
        raw, root = load(a[1])
        print('OK: identical' if serialize(root) == raw else 'DIFFERENT')
    elif len(a) >= 2 and a[0] == 'restore':
        opts = options(a[2:])
        restore_finder(a[1], opts.get('--backup'), [opts['--also']] if '--also' in opts else [])
    elif len(a) >= 2 and a[0] in ('scan', 'convert', 'rebuild'):
        opts = options(a[2:])
        prefix = opts.get('--prefix', 'mix_')
        if a[0] == 'convert':
            convert(a[1], prefix, opts.get('--backup'))
        elif a[0] == 'rebuild':
            rebuild(a[1], prefix, opts.get('--backup'))
        else:
            r = scan(load(os.path.join(a[1], 'iPod_Control', 'iTunes', 'iTunesDB'))[1], prefix, a[1])
            r['undo'] = finder_version(a[1], opts.get('--backup'), [opts['--also']] if '--also' in opts else []) is not None
            r['sha256'] = sha256(os.path.join(a[1], 'iPod_Control', 'iTunes', 'iTunesDB'))
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # (the app runs python -I)
            import catalog_list                     # the catalog order (patch.py --catalog), for the app
            r['catalog'] = catalog_list.current(load(os.path.join(a[1], 'iPod_Control', 'iTunes', 'iTunesDB'))[1])
            if opts.get('--json'):
                import json
                print(json.dumps(r))
            else:
                for p in r['playlists']:
                    print(f'{p["series"]}: {p["tracks"]} tracks, {p["todo"]} to convert')
    elif len(a) == 2 and a[0] == 'list':
        list_mixes(load(os.path.join(a[1], 'iPod_Control', 'iTunes', 'iTunesDB'))[1])
    else:
        raise SystemExit(__doc__)


if __name__ == '__main__':
    main()
