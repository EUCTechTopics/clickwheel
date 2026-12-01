#!/usr/bin/env python3
"""Add your own mixes (MP3 files) to an iPod as podcast episodes, so they show up under Podcasts.

PROTOTYPE. Usage:
  mixes.py list IPOD_ROOT                              read-only: the podcast series and episodes
  mixes.py scan IPOD_ROOT [--prefix mix_] [--json]    read-only: playlists named mix_… and what convert would do
  mixes.py convert IPOD_ROOT [--prefix mix_] [--backup DIR]
                                                      turn the songs in every mix_… playlist into podcast
                                                      episodes of a series named after the playlist (mix_Abriss
                                                      -> "Abriss"); songs already converted are left alone
  mixes.py add  IPOD_ROOT FILE.mp3 --title T [--series S] [--artist A] [--backup DIR]
  mixes.py undo IPOD_ROOT --backup DIR                 put back the database from before Clickwheel's last change,
                                                      if the iPod still holds what Clickwheel wrote
  mixes.py roundtrip ITUNESDB                          read-only check: parse + write gives the same bytes

IPOD_ROOT is the iPod's mount point (/Volumes/iPod) or a test folder with the same layout
(iPod_Control/iTunes/iTunesDB, iPod_Control/Music/Fxx). `add` copies the MP3 into
iPod_Control/Music, adds it to iTunesDB as a podcast episode of SERIES (default "Mixes") and writes
the database back (a copy of the old one goes to --backup first), then reads it back as a check.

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
import os, random, re, shutil, struct, subprocess, sys, time

LISTS = {b'mhlt', b'mhlp', b'mhla', b'mhli'}
MAC_EPOCH = 2082844800  # seconds between 1904-01-01 and 1970-01-01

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
    if c.tag == b'mhod':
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
            return s.children[0]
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


def id3_date(path):
    """The episode date from an MP3's ID3v2 tag as a UTC timestamp, or None. In order: RELEASETIME (the
    podcast release time: frame TDRL in ID3v2.4, or TXXX "RELEASETIME" as Mp3tag writes it in v2.3), then
    the recording date (TDRC in v2.4; TYER + TDAT in v2.3). A year alone is not enough."""
    import calendar
    try:
        with open(path, 'rb') as f:
            head = f.read(10)
            if head[:3] != b'ID3':
                return None
            ver = head[3]
            size = (head[6] << 21) | (head[7] << 14) | (head[8] << 7) | head[9]
            tag = f.read(size)
    except OSError:
        return None

    def text(body):
        enc = {0: 'latin-1', 1: 'utf-16', 2: 'utf-16-be', 3: 'utf-8'}.get(body[0], 'latin-1')
        return body[1:].decode(enc, 'replace'), enc

    frames, pos = {}, 0
    while pos + 10 <= len(tag) and tag[pos:pos + 4].strip(b'\0'):
        fid = tag[pos:pos + 4].decode('latin-1', 'replace')
        raw = tag[pos + 4:pos + 8]
        n = ((raw[0] << 21) | (raw[1] << 14) | (raw[2] << 7) | raw[3]) if ver >= 4 else struct.unpack('>I', raw)[0]
        body = tag[pos + 10:pos + 10 + n]
        if body and fid in ('TDRL', 'TDRC', 'TYER', 'TDAT'):
            frames[fid] = text(body)[0].strip('\0 \ufeff')
        elif body and fid == 'TXXX':                   # description NUL value
            value, _ = text(body)
            desc, _, val = value.partition('\0')
            if desc.strip(' \ufeff').upper() == 'RELEASETIME':
                frames['RELEASETIME'] = val.strip('\0 \ufeff')
        pos += 10 + n

    def parse(v):
        # year first: 2026-10-29, 2026/10/29 or 2026.10.29, optionally with a time (T20:00:00Z or 20:00)
        m = re.match(r'(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[T ](\d{1,2}):(\d{2})(?::(\d{2}))?)?', (v or '').strip())
        if not m:
            return None
        y, mo, d = map(int, m.groups()[:3])
        hh, mm, ss = (int(x) if x else 0 for x in m.groups()[3:])
        if m.group(4) is None:
            hh = 12                                    # a date without a time: midday, so no time zone moves the day
        try:
            return calendar.timegm((y, mo, d, hh, mm, ss))
        except (ValueError, OverflowError):
            return None

    for key in ('RELEASETIME', 'TDRL', 'TDRC'):
        t = parse(frames.get(key))
        if t is not None:
            return t
    if re.fullmatch(r'\d{4}', frames.get('TYER', '')) and re.fullmatch(r'\d{4}', frames.get('TDAT', '')):
        return parse(f"{frames['TYER']}-{frames['TDAT'][2:]}-{frames['TDAT'][:2]}")
    return None


def number_title(t):
    """With a track number (mhit +0x2C), the episode title starts with it, as podcasts do it: "#30 - Title".
    Returns True when the title changed."""
    n = t.u32(0x2c)
    title = strings(t).get(1) or ''
    if not n or re.match(rf'#\s*{n}\b', title):
        return False
    new = f'#{n} - {title}' if title else f'#{n}'
    mh = [m for m in t.kids(b'mhod') if m.u32(12) == 1]
    if mh:
        t.children[t.children.index(mh[0])] = string_mhod(1, new)
    else:
        t.children.insert(0, string_mhod(1, new))
    return True


def needs_fix(t):
    """An episode converted by an earlier version: no date yet, or no track number in its title."""
    n = t.u32(0x2c)
    return t.u32(0x8c) == 0 or t.header[0x197] != 1 or bool(n and not re.match(rf'#\s*{n}\b', strings(t).get(1) or ''))


def mark_episode(t):
    """The podcast flags of a track, as Finder sets them on its own podcast episodes: media type 5 (audio +
    podcast), skip when shuffling, remember position, podcast (+0xA5..0xA7), and +0x197 = 1, which keeps
    the episode out of the music menus (Songs, Artists, Albums)."""
    t.set32(0xD0, 5)
    t.header[0xa5], t.header[0xa6], t.header[0xa7] = 1, 1, 1
    t.header[0x197] = 1


def set_podcast_date(t, when_utc):
    """The episode's release date (mhit +0x8C, seconds since 1904 in UTC, as Finder writes it) and the
    podcast byte at +0x92 that Finder sets too."""
    t.set32(0x8c, when_utc + MAC_EPOCH)
    t.header[0x92] = 1


def audio_info(path):
    """Duration (ms), bit rate (kbps) and sample rate (Hz) from macOS's afinfo."""
    out = subprocess.run(['/usr/bin/afinfo', path], capture_output=True, text=True).stdout
    dur = re.search(r'estimated duration:\s*([\d.]+)', out)
    rate = re.search(r'bit rate:\s*(\d+)', out)
    sr = re.search(r'(\d+) Hz', out)
    if not dur:
        raise SystemExit(f'ERROR: macOS could not read {path} as audio')
    return int(float(dur.group(1)) * 1000), int(rate.group(1)) // 1000 if rate else 0, int(sr.group(1)) if sr else 44100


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
        # that is the music library's id, mhbd +0x24); +0x50 onward settings, kept as they are.
        pid = random.getrandbits(64)
        struct.pack_into('<Q', pl.header, 0x1c, pid)
        struct.pack_into('<Q', pl.header, 0x44, pid)
        pl.header[0x3c:0x44] = root.header[0x24:0x2c]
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


def add_mix(ipod, mp3, title, series='Mixes', artist='', backup=None):
    dbpath = os.path.join(ipod, 'iPod_Control', 'iTunes', 'iTunesDB')
    raw, root = load_for_write(dbpath)
    tracks_list = section(root, 1)
    tracks = tracks_list.kids(b'mhit')
    ensure_podcasts(root, int(time.time()) + MAC_EPOCH)
    (master3, pod3), (master2, pod2) = podcast_lists(root)
    # a track to copy the record layout from: a podcast if there is one, else an MP3 song
    template = next((t for t in tracks if t.u32(0xD0) & 4 and strings(t).get(2, '').lower().endswith('.mp3')), None) \
        or next((t for t in tracks if strings(t).get(2, '').lower().endswith('.mp3')), None) or (tracks[0] if tracks else None)
    if not template:
        raise SystemExit('ERROR: the iPod has no songs yet; sync at least one song with Finder first')

    length_ms, kbps, rate = audio_info(mp3)
    size = os.path.getsize(mp3)
    now = int(time.time()) + MAC_EPOCH

    # copy the file into iPod_Control/Music/Fxx
    music = os.path.join(ipod, 'iPod_Control', 'Music')
    folders = sorted(d for d in os.listdir(music) if re.fullmatch(r'F\d\d', d)) or ['F00']
    folder = random.choice(folders)
    while True:
        name = ''.join(random.choice('ABCDEFGHIJKLMNOPQRSTUVWXYZ') for _ in range(4)) + '.mp3'
        dest = os.path.join(music, folder, name)
        if not os.path.exists(dest):
            break
    location = f':iPod_Control:Music:{folder}:{name}'

    # ids
    track_id = max(t.u32(16) for t in tracks) + 1
    all_mhip = [ip for lst in (section(root, 2), section(root, 3)) for p in lst.kids(b'mhyp') for ip in p.kids(b'mhip')]
    next_ip = max([ip.u32(20) for ip in all_mhip] + [0]) + 1
    albums = section(root, 4)
    dbid = random.getrandbits(64)

    # the series: an existing group in the Podcasts playlist, or a new one with its own album
    group = next((ip for ip in pod3.kids(b'mhip') if ip.u32(16) & 0x100 and strings(ip).get(1) == series), None)
    album = next((a for a in albums.kids(b'mhia') if strings_album(a).get(200) == series and a.u32(0x1c) == 3), None) if albums else None
    if album is None and albums is not None:
        tmpl = next((a for a in albums.kids(b'mhia') if a.u32(16) == template.u32(0x120)), albums.kids(b'mhia')[0])
        album = Chunk(b'mhia', tmpl.header)
        album.set32(0x1c, 3)                           # a podcast series
        album.set32(16, max(a.u32(16) for a in albums.kids(b'mhia')) + 1)
        struct.pack_into('<Q', album.header, 0x14, random.getrandbits(64))
        struct.pack_into('<Q', album.header, 0x20, dbid)
        album.children = [string_mhod(200, series)] + ([string_mhod(201, artist)] if artist else [])
        albums.children.append(album)

    # the track
    t = Chunk(b'mhit', template.header)
    h = t.header
    t.set32(0x10, track_id)
    t.set32(0x20, now)
    t.set32(0x24, size)
    t.set32(0x28, length_ms)
    for off in (0x2c, 0x30, 0x34, 0x40, 0x44, 0x48, 0x4c, 0x50, 0x54, 0x58, 0x5c, 0x60, 0x64, 0x6c, 0x7c, 0x9c, 0xa0,
                0xb8, 0xbc, 0xc0, 0xc8, 0xe0, 0xf0, 0x1b0, 0x1b4, 0x1d0):
        t.set32(off, 0)
    t.set32(0x38, kbps)
    t.set32(0x3c, rate << 16)
    t.set32(0x68, now)
    set_podcast_date(t, id3_date(mp3) or int(time.time()))
    struct.pack_into('<Q', h, 0x70, dbid)
    struct.pack_into('<Q', h, 0xa8, dbid)
    h[0xa4] = 0                                          # no artwork
    mark_episode(t)
    if album is not None:
        t.set32(0x120, album.u32(16))
    t.set32(0x12c, size)
    t.children = [string_mhod(1, title), string_mhod(3, series)] + ([string_mhod(4, artist)] if artist else []) + \
        [string_mhod(5, 'Podcast'), string_mhod(6, 'MPEG audio file'), string_mhod(2, location)]
    index = len(tracks)
    tracks_list.children.append(t)

    def item(tmpl_ip, ref_track, groupref=0, flag=0):
        nonlocal next_ip
        ip = Chunk(b'mhip', tmpl_ip.header)
        ip.set32(16, flag)
        ip.set32(20, next_ip)
        ip.set32(24, ref_track)
        ip.set32(28, now)
        ip.set32(32, groupref)
        if len(ip.header) >= 0x34:
            struct.pack_into('<Q', ip.header, 0x2c, dbid if ref_track else 0)
        pos = Chunk(b'mhod', tmpl_ip.kids(b'mhod')[0].header, raw=bytearray(tmpl_ip.kids(b'mhod')[0].raw)) \
            if tmpl_ip.kids(b'mhod') and tmpl_ip.kids(b'mhod')[0].u32(12) == 100 else None
        if pos is not None:
            struct.pack_into('<I', pos.raw, 0, next_ip)
            ip.children = [pos]
        next_ip += 1
        return ip

    # master playlists (all tracks) and their sort indices
    for master in (master3, master2):
        master.children.append(item(master.kids(b'mhip')[-1], track_id))
        for m in master.kids(b'mhod'):
            if m.u32(12) == 52:
                cnt = struct.unpack_from('<I', m.raw, 4)[0]
                m.raw = bytearray(m.raw)
                struct.pack_into('<I', m.raw, 4, cnt + 1)
                m.raw = bytes(m.raw) + struct.pack('<I', index)

    # the grouped Podcasts playlist (section 3) and the flat one (section 2)
    ep_tmpl = next((ip for ip in pod3.kids(b'mhip') if not ip.u32(16) & 0x100), None) or master3.kids(b'mhip')[0]
    if group is None:
        hdr_tmpl = next((ip for ip in pod3.kids(b'mhip') if ip.u32(16) & 0x100), None) or Chunk(b'mhip', GROUP_ITEM_HDR)
        group = Chunk(b'mhip', hdr_tmpl.header)
        group.set32(20, next_ip); next_ip += 1
        group.set32(24, 0)
        group.children = [string_mhod(1, series)]
        pod3.children.append(group)
    episode = item(ep_tmpl, track_id, groupref=group.u32(20))
    # after the group header and its existing episodes
    kids = pod3.children
    at = kids.index(group) + 1
    while at < len(kids) and kids[at].tag == b'mhip' and kids[at].u32(32) == group.u32(20):
        at += 1
    kids.insert(at, episode)
    pod2.children.append(item((pod2.kids(b'mhip') or master2.kids(b'mhip'))[-1], track_id))

    new = serialize(root)
    check = load_bytes(new)
    found = [x for x in section(check, 1).kids(b'mhit') if x.u32(16) == track_id]
    if len(found) != 1 or strings(found[0]).get(2) != location:
        raise SystemExit('ERROR: the new database did not read back as expected; nothing was changed')

    os.makedirs(os.path.dirname(dest), exist_ok=True)
    try:
        shutil.copyfile(mp3, dest + '.partial')
        os.replace(dest + '.partial', dest)
    except OSError as e:
        for f in (dest + '.partial', dest):
            if os.path.exists(f):
                os.remove(f)
        raise SystemExit(f'ERROR: could not copy the MP3 onto the iPod ({e.strerror}); nothing was changed')
    try:
        write_db(dbpath, root, backup, added_files=[location])
    except BaseException:
        if os.path.exists(dest) and open(dbpath, 'rb').read() == raw:
            os.remove(dest)                            # the database didn't change: don't leave the file
        raise
    print(f'OK: added "{title}" to {series} ({length_ms // 1000} s, {kbps} kbps) as {location}')


def sha256(path):
    import hashlib
    return hashlib.sha256(open(path, 'rb').read()).hexdigest()


def write_db(dbpath, root, backup, added_files=()):
    """Write the database back (after a full read-back check), keeping a copy of the old one. Next to the
    copy, <copy>.after records what was written (its sha256, and files copied onto the iPod), so `undo`
    can put the copy back only while the iPod still holds exactly this database."""
    import json
    new = serialize(root)
    load_bytes(new)
    copy = None
    if backup:
        os.makedirs(backup, exist_ok=True)
        copy = os.path.join(backup, time.strftime('iTunesDB-%Y%m%d-%H%M%S'))
        n = 1
        while os.path.exists(copy):
            n += 1
            copy = os.path.join(backup, time.strftime('iTunesDB-%Y%m%d-%H%M%S') + f'-{n}')
        shutil.copy2(dbpath, copy)
    tmp = dbpath + '.clickwheel'
    with open(tmp, 'wb') as f:
        f.write(new)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, dbpath)
    if open(dbpath, 'rb').read() != new:
        raise SystemExit('ERROR: the database on the iPod does not match what was written')
    if copy:
        import hashlib
        with open(copy + '.after', 'w') as f:
            json.dump({'sha256': hashlib.sha256(new).hexdigest(), 'files': list(added_files)}, f)


def undo_candidate(ipod, backup):
    """The newest backup whose .after matches the iPod's database now, or None."""
    import json
    dbpath = os.path.join(ipod, 'iPod_Control', 'iTunes', 'iTunesDB')
    if not backup or not os.path.isdir(backup) or not os.path.exists(dbpath):
        return None
    now = sha256(dbpath)
    for name in sorted(os.listdir(backup), reverse=True):
        if name.endswith('.after'):
            try:
                info = json.load(open(os.path.join(backup, name)))
            except (OSError, ValueError):
                continue
            if info.get('sha256') == now and os.path.exists(os.path.join(backup, name[:-6])):
                return os.path.join(backup, name[:-6]), info
    return None


def undo(ipod, backup):
    """Put back the database from before Clickwheel's last change (and remove MP3s it added then)."""
    found = undo_candidate(ipod, backup)
    if not found:
        raise SystemExit('ERROR: nothing to undo: the iPod\'s database changed since Clickwheel last wrote it (for example a sync in Finder)')
    copy, info = found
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
    for rel in info.get('files', []):
        path = os.path.join(ipod, *rel.strip(':').split(':'))
        if os.path.exists(path):
            os.remove(path)
    os.remove(copy + '.after')
    print(f'OK: put back the database from {os.path.basename(copy)}')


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
    lib = bytes(root.header[0x24:0x2c])
    ids = [ip.u32(24) for ip in (pod3.kids(b'mhip') if pod3 else []) if not ip.u32(16) & 0x100]
    return [tracks[i] for i in ids if i in tracks and tracks[i].u32(0xD0) & 4 and bytes(tracks[i].header[0x124:0x12c]) == lib]


def scan(root, prefix):
    tracks = {t.u32(16): t for t in section(root, 1).kids(b'mhit')}
    (_, pod3), (_, pod2) = podcast_lists(root)
    in_pod = {ip.u32(24) for ip in pod3.kids(b'mhip')} if pod3 else set()
    result = []
    for series, ids in mix_playlists(root, prefix):
        audio = [i for i in ids if i in tracks and tracks[i].u32(0xD0) & 1]
        todo = [i for i in audio if not (tracks[i].u32(0xD0) & 4 and i in in_pod) or needs_fix(tracks[i])]
        result.append({'series': series, 'tracks': len(audio), 'todo': len(todo)})
    series, cur = [], None                             # what the Podcasts menu shows, for the app's preview
    for ip in (pod3.kids(b'mhip') if pod3 else []):
        if ip.u32(16) & 0x100:
            cur = {'name': strings(ip).get(1) or '', 'episodes': []}
            series.append(cur)
        elif cur is not None and ip.u32(24) in tracks:
            cur['episodes'].append(strings(tracks[ip.u32(24)]).get(1) or '')
    fix = sum(1 for t in own_episodes(root) if needs_fix(t))   # mixes converted by an earlier version
    return {'playlists': result, 'podcasts_playlist': bool(pod3 and pod2), 'series': series, 'fix': fix}


def convert(ipod, prefix='mix_', backup=None):
    dbpath = os.path.join(ipod, 'iPod_Control', 'iTunes', 'iTunesDB')
    raw, root = load_for_write(dbpath)
    tracks = {t.u32(16): t for t in section(root, 1).kids(b'mhit')}
    now = int(time.time()) + MAC_EPOCH
    created = ensure_podcasts(root, now)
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
        for tid in track_ids:
            t = tracks.get(tid)
            if t is None or tid in seen or not t.u32(0xD0) & 1:
                continue                               # missing, in two mix playlists, or not audio
            seen.add(tid)
            if t.u32(0xD0) & 4 and tid in in3:
                if needs_fix(t):                       # converted by an earlier version: add what's missing
                    if t.u32(0x8c) == 0:
                        loc = strings(t).get(2, '')
                        path = os.path.join(ipod, *loc.strip(':').split(':')) if loc else ''
                        added = t.u32(0x68) - MAC_EPOCH - time.localtime().tm_gmtoff if t.u32(0x68) else int(time.time())
                        set_podcast_date(t, id3_date(path) or added)
                    number_title(t)
                    mark_episode(t)
                    done += 1
                continue                               # already a podcast episode
            mark_episode(t)
            number_title(t)
            loc = strings(t).get(2, '')
            path = os.path.join(ipod, *loc.strip(':').split(':')) if loc else ''
            added = t.u32(0x68) - MAC_EPOCH - (time.localtime().tm_gmtoff if t.u32(0x68) else 0)
            set_podcast_date(t, id3_date(path) or (added if t.u32(0x68) else int(time.time())))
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
    # Mixes converted by an earlier version (their playlist is already hidden): add what's missing.
    for t in own_episodes(root):
        if needs_fix(t):
            if t.u32(0x8c) == 0:
                loc = strings(t).get(2, '')
                path = os.path.join(ipod, *loc.strip(':').split(':')) if loc else ''
                added = t.u32(0x68) - MAC_EPOCH - time.localtime().tm_gmtoff if t.u32(0x68) else int(time.time())
                set_podcast_date(t, id3_date(path) or added)
            number_title(t)
            mark_episode(t)
            done += 1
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
        write_db(dbpath, root, backup)
    print(f'OK: converted {done} track(s) into Mixes episodes, hid {hidden} mix playlist(s)'
          + (' (created the Podcasts playlist)' if created and done else ''))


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
    elif len(a) >= 2 and a[0] == 'undo':
        undo(a[1], options(a[2:]).get('--backup'))
    elif len(a) >= 2 and a[0] in ('scan', 'convert'):
        opts = options(a[2:])
        prefix = opts.get('--prefix', 'mix_')
        if a[0] == 'convert':
            convert(a[1], prefix, opts.get('--backup'))
        else:
            r = scan(load(os.path.join(a[1], 'iPod_Control', 'iTunes', 'iTunesDB'))[1], prefix)
            r['undo'] = undo_candidate(a[1], opts.get('--backup')) is not None
            if opts.get('--json'):
                import json
                print(json.dumps(r))
            else:
                for p in r['playlists']:
                    print(f'{p["series"]}: {p["tracks"]} tracks, {p["todo"]} to convert')
    elif len(a) == 2 and a[0] == 'list':
        list_mixes(load(os.path.join(a[1], 'iPod_Control', 'iTunes', 'iTunesDB'))[1])
    elif len(a) >= 3 and a[0] == 'add':
        opts = options(a[3:])
        if '--title' not in opts:
            raise SystemExit(__doc__)
        add_mix(a[1], a[2], opts['--title'], opts.get('--series', 'Mixes'), opts.get('--artist', ''), opts.get('--backup'))
    else:
        raise SystemExit(__doc__)


if __name__ == '__main__':
    main()
