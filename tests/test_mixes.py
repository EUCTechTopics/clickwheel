"""scripts/mixes.py (Mixes) on a synthetic iTunesDB: no Apple data, just the structure Finder writes for
an iPod Video (version 0x75) with three songs, a master playlist and a mix_ playlist."""
import os, shutil, struct, subprocess, sys, tempfile, time, unittest
from contextlib import redirect_stdout
import io

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import mixes as m  # noqa: E402

LIBRARY_ID = bytes.fromhex('1122334455667788')


def header(tag, hlen, **fields):
    h = bytearray(hlen)
    h[0:4] = tag
    struct.pack_into('<I', h, 4, hlen)
    for off, v in fields.items():
        struct.pack_into('<I', h, int(off[1:], 16), v)
    return h


def blob_mhod(typ, raw):
    h = header(b'mhod', 24)
    struct.pack_into('<I', h, 12, typ)
    return m.Chunk(b'mhod', h, raw=raw)


def song(tid, title, location, track=0, added=0):
    h = header(b'mhit', 624)
    struct.pack_into('<I', h, 0x10, tid)
    struct.pack_into('<I', h, 0x2c, track)
    struct.pack_into('<I', h, 0x68, added)
    struct.pack_into('<Q', h, 0x70, 0xABC000 + tid)
    struct.pack_into('<I', h, 0x120, 1)          # album id
    h[0x124:0x12c] = LIBRARY_ID
    struct.pack_into('<I', h, 0xD0, 1)           # audio
    return m.Chunk(b'mhit', h, [m.string_mhod(1, title), m.string_mhod(4, 'DJ Test'), m.string_mhod(2, location)])


def item(iid, tid):
    h = header(b'mhip', 76)
    struct.pack_into('<I', h, 0x14, iid)
    struct.pack_into('<I', h, 0x18, tid)
    return m.Chunk(b'mhip', h, [blob_mhod(100, struct.pack('<I', iid) + bytes(16))])


def playlist(name, tids, base, master=False):
    h = header(b'mhyp', 184)
    h[20] = 1 if master else 0
    struct.pack_into('<Q', h, 0x1c, base * 7919)
    mhods = [m.string_mhod(1, name)]
    if master:
        mhods += [blob_mhod(100, bytes(600)), blob_mhod(102, bytes(300)),
                  blob_mhod(52, struct.pack('<II', 3, len(tids)) + bytes(40) + b''.join(struct.pack('<I', i) for i in range(len(tids))))]
    return m.Chunk(b'mhyp', h, mhods + [item(base + i, t) for i, t in enumerate(tids)])


def database(mix_name='mix_Test', track=30):
    now = int(time.time()) + m.MAC_EPOCH
    songs = [song(101, 'Mix One', ':iPod_Control:Music:F00:AAAA.mp3', track=track, added=now - 3600),
             song(102, 'Mix Two', ':iPod_Control:Music:F00:BBBB.mp3', added=now - 7200),
             song(103, 'Just A Song', ':iPod_Control:Music:F01:CCCC.mp3')]
    ids = [101, 102, 103]

    def mhsd(typ, child):
        return m.Chunk(b'mhsd', header(b'mhsd', 96, x0c=typ), [child])

    def lists(base):
        return m.Chunk(b'mhlp', header(b'mhlp', 92), [playlist('iPod', ids, base, master=True),
                                                      playlist(mix_name, [101, 102], base + 50)])
    album = m.Chunk(b'mhia', header(b'mhia', 88, x10=1, x1c=2), [m.string_mhod(200, 'Album')])
    root = m.Chunk(b'mhbd', header(b'mhbd', 244, x10=m.KNOWN_VERSION), [
        mhsd(4, m.Chunk(b'mhla', header(b'mhla', 92), [album])),
        mhsd(1, m.Chunk(b'mhlt', header(b'mhlt', 92), songs)),
        mhsd(3, lists(1000)),
        mhsd(2, lists(2000)),
        mhsd(5, m.Chunk(b'mhlp', header(b'mhlp', 92), [])),
    ])
    root.header[0x24:0x2c] = LIBRARY_ID
    return m.serialize(root)


def quiet(f, *a, **k):
    with redirect_stdout(io.StringIO()) as out:
        f(*a, **k)
    return out.getvalue()


class MixesTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.ipod = os.path.join(self.dir, 'ipod')
        os.makedirs(os.path.join(self.ipod, 'iPod_Control', 'iTunes'))
        for f in ('F00', 'F01'):
            os.makedirs(os.path.join(self.ipod, 'iPod_Control', 'Music', f))
        self.db = os.path.join(self.ipod, 'iPod_Control', 'iTunes', 'iTunesDB')
        self.backup = os.path.join(self.dir, 'backups')
        open(self.db, 'wb').write(database())

    def tearDown(self):
        shutil.rmtree(self.dir)

    def root(self):
        return m.load(self.db)[1]

    def test_roundtrip(self):
        raw, root = m.load(self.db)
        self.assertEqual(m.serialize(root), raw)

    def test_scan(self):
        r = m.scan(self.root(), 'MIX_')            # any capitals
        self.assertEqual(r['playlists'], [{'series': 'Test', 'tracks': 2, 'todo': 2}])

    def test_convert(self):
        quiet(m.convert, self.ipod, 'mix_', self.backup)
        root = self.root()
        tracks = {t.u32(16): t for t in m.section(root, 1).kids(b'mhit')}
        for tid in (101, 102):
            t = tracks[tid]
            self.assertEqual(t.u32(0xD0), 5)
            self.assertEqual(bytes(t.header[0xa5:0xa8]), b'\1\1\1')
            self.assertEqual(t.header[0x197], 1, 'kept out of Songs, Artists and Albums')
            self.assertNotEqual(t.u32(0x8c), 0, 'an episode needs a release date')
        self.assertEqual(tracks[103].u32(0xD0), 1, 'songs outside mix playlists stay songs')
        self.assertEqual(m.strings(tracks[101])[1], '#30 - Mix One')
        self.assertEqual(m.strings(tracks[102])[1], 'Mix Two')
        for typ in (3, 2):
            names = [m.strings(p).get(1) for p in m.section(root, typ).kids(b'mhyp')]
            self.assertEqual(names, ['iPod', 'Podcasts'], 'Podcasts right after the master; mix playlist hidden')
            pod = m.section(root, typ).kids(b'mhyp')[1]
            h = pod.header
            # what made Finder refuse the database when it was wrong
            self.assertEqual(h[0x1c:0x24], h[0x44:0x4c], 'the playlist id is stored twice')
            self.assertEqual(bytes(h[0x3c:0x44]), LIBRARY_ID, 'source library = the music library')
            for a, b in ((0x50, 0x6c), (0x70, 0xb8)):     # +0x6c is a date
                self.assertEqual(bytes(h[a:b]), m.PODCAST_PLAYLIST_HDR[a:b], 'settings kept as Finder writes them')
            self.assertEqual(struct.unpack_from('<H', h, 42)[0], 1)
        grouped = m.section(root, 3).kids(b'mhyp')[1].kids(b'mhip')
        self.assertTrue(grouped[0].u32(16) & 0x100)
        self.assertEqual(m.strings(grouped[0])[1], 'Test')
        self.assertEqual([ip.u32(32) for ip in grouped[1:]], [grouped[0].u32(20)] * 2)
        raw = open(self.db, 'rb').read()
        quiet(m.convert, self.ipod, 'mix_', self.backup)
        self.assertEqual(open(self.db, 'rb').read(), raw, 'a second run changes nothing')

    def test_other_prefix(self):
        open(self.db, 'wb').write(database('Mixtape_Summer'))
        self.assertEqual(m.scan(self.root(), 'mix_')['playlists'], [])
        quiet(m.convert, self.ipod, 'mixtape_', self.backup)
        self.assertIn('series: Summer', quiet(m.list_mixes, self.root()))

    def test_undo(self):
        before = open(self.db, 'rb').read()
        quiet(m.convert, self.ipod, 'mix_', self.backup)
        self.assertIsNotNone(m.undo_candidate(self.ipod, self.backup))
        quiet(m.undo, self.ipod, self.backup)
        self.assertEqual(open(self.db, 'rb').read(), before)
        with self.assertRaises(SystemExit):
            m.undo(self.ipod, self.backup)

    def test_no_undo_after_another_change(self):
        quiet(m.convert, self.ipod, 'mix_', self.backup)
        d = bytearray(open(self.db, 'rb').read())
        d[0x30] ^= 1                                   # e.g. a sync in Finder
        open(self.db, 'wb').write(d)
        with self.assertRaises(SystemExit):
            m.undo(self.ipod, self.backup)
        self.assertEqual(open(self.db, 'rb').read(), bytes(d))

    def test_refuses_unknown_layout(self):
        d = bytearray(open(self.db, 'rb').read())
        struct.pack_into('<I', d, 0x10, 0x30)
        open(self.db, 'wb').write(d)
        with self.assertRaises(SystemExit):
            m.convert(self.ipod, 'mix_', self.backup)
        self.assertEqual(open(self.db, 'rb').read(), bytes(d))

    def test_id3_dates(self):
        def tag(ver, frames):
            def ss(n): return bytes([(n >> 21) & 127, (n >> 14) & 127, (n >> 7) & 127, n & 127])
            body = b''.join(fid + (ss(len(b)) if ver == 4 else struct.pack('>I', len(b))) + b'\0\0' + b for fid, b in frames)
            return bytes([0x49, 0x44, 0x33, ver, 0, 0]) + ss(len(body)) + body
        cases = [
            (tag(4, [(b'TDRL', b'\x032008-01-21T12:55:54Z'), (b'TDRC', b'\x032001-01-01')]), (2008, 1, 21, 12, 55)),
            (tag(3, [(b'TXXX', b'\x00RELEASETIME\x002026/10/29')]), (2026, 10, 29, 12, 0)),
            (tag(3, [(b'TXXX', b'\x01' + 'RELEASETIME'.encode('utf-16') + b'\0\0' + '2026-10-01 20:00'.encode('utf-16'))]), (2026, 10, 1, 20, 0)),
            (tag(3, [(b'TYER', b'\x002024'), (b'TDAT', b'\x001503')]), (2024, 3, 15, 12, 0)),
            (tag(4, [(b'TDRC', b'\x032025')]), None),
            (tag(3, [(b'TXXX', b'\x00RELEASETIME\x0029/10/2026')]), None),
        ]
        for i, (t, want) in enumerate(cases):
            p = os.path.join(self.dir, f'{i}.mp3')
            open(p, 'wb').write(t + bytes(100))
            got = m.id3_date(p)
            self.assertEqual(time.gmtime(got)[:5] if got else None, want, f'case {i}')

    @unittest.skipUnless(shutil.which('afinfo'), 'needs macOS afinfo')
    def test_add_mix(self):
        mp3 = os.path.join(self.dir, 'mix.mp3')
        frame = bytes.fromhex('fffb9064') + bytes(413)  # MPEG-1 layer III, 128 kbps, 44.1 kHz, silent
        open(mp3, 'wb').write(frame * 400)
        quiet(m.add_mix, self.ipod, mp3, 'Dropped', 'Test', '', self.backup)
        root = self.root()
        added = [t for t in m.section(root, 1).kids(b'mhit') if m.strings(t).get(1) == 'Dropped']
        self.assertEqual(len(added), 1)
        loc = m.strings(added[0])[2]
        self.assertTrue(os.path.exists(os.path.join(self.ipod, *loc.strip(':').split(':'))))
        quiet(m.undo, self.ipod, self.backup)
        self.assertFalse(os.path.exists(os.path.join(self.ipod, *loc.strip(':').split(':'))), 'undo removes the MP3')


if __name__ == '__main__':
    unittest.main()
