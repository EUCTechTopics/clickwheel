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

    def test_empty_prefix_is_refused(self):
        raw = open(self.db, 'rb').read()
        for prefix in ('', '  '):
            for f in (lambda: m.scan(self.root(), prefix), lambda: m.convert(self.ipod, prefix, self.backup),
                      lambda: m.rebuild(self.ipod, prefix, self.backup)):
                with self.assertRaises(SystemExit) as e:
                    quiet(f)
                self.assertIn('prefix is empty', str(e.exception))
        self.assertEqual(open(self.db, 'rb').read(), raw)

    def test_section_without_chunks(self):
        # Finder (macOS 27) adds an mhsd type 9 holding just a 32-character hex id: kept byte for byte
        raw = bytearray(open(self.db, 'rb').read())
        extra = header(b'mhsd', 96, x08=96 + 32, x0c=9) + b'a84f0cddefdf4480938d77f96800c0e2'
        raw += extra
        struct.pack_into('<I', raw, 8, len(raw))
        struct.pack_into('<I', raw, 0x14, struct.unpack_from('<I', raw, 0x14)[0] + 1)
        open(self.db, 'wb').write(raw)
        loaded, root = m.load(self.db)
        self.assertEqual(m.serialize(root), loaded)
        self.assertIsNone(m.section(root, 9))                 # (no chunks in it)
        self.assertEqual(m.scan(root, 'mix_')['playlists'], [{'series': 'Test', 'tracks': 2, 'todo': 2}])
        quiet(m.convert, self.ipod, 'mix_', self.backup)
        self.assertTrue(open(self.db, 'rb').read().endswith(bytes(extra)))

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
            self.assertEqual(t.header[0x197], 1, 'as on Finder\'s podcasts')
            self.assertEqual(bytes(t.header[0x124:0x12c]), m.mixes_source(root), 'own source, like Finder\'s podcasts')
            self.assertNotEqual(bytes(t.header[0x124:0x12c]), LIBRARY_ID)
            self.assertNotEqual(t.u32(0x8c), 0, 'an episode needs a release date')
        self.assertEqual(tracks[103].u32(0xD0), 1, 'songs outside mix playlists stay songs')
        for tid in (101, 102):
            self.assertEqual(m.strings(tracks[tid])[3], 'Test', 'the series is the album: shown while playing')
        # numbered by date, the oldest #1 (Mix Two was added to Music first), not by the playlist's order
        # or the track number (Mix One has 30)
        self.assertEqual(m.strings(tracks[102])[1], '#1 - Mix Two')
        self.assertEqual(m.strings(tracks[101])[1], '#2 - Mix One')
        self.assertGreater(tracks[101].u32(0x8c), tracks[102].u32(0x8c), '#2 is the newer: listed first')
        for typ in (3, 2):
            names = [m.strings(p).get(1) for p in m.section(root, typ).kids(b'mhyp')]
            self.assertEqual(names, ['iPod', 'Podcasts'], 'Podcasts right after the master; mix playlist hidden')
            pod = m.section(root, typ).kids(b'mhyp')[1]
            h = pod.header
            # what made Finder refuse the database when it was wrong
            self.assertEqual(h[0x1c:0x24], h[0x44:0x4c], 'the playlist id is stored twice')
            self.assertEqual(bytes(h[0x3c:0x44]), m.mixes_source(root), 'source = the mixes source, as on the episodes')
            for a, b in ((0x50, 0x6c), (0x70, 0xb8)):     # +0x6c is a date
                self.assertEqual(bytes(h[a:b]), m.PODCAST_PLAYLIST_HDR[a:b], 'settings kept as Finder writes them')
            self.assertEqual(struct.unpack_from('<H', h, 42)[0], 1)
        tracks = m.section(root, 1).kids(b'mhit')
        for typ in (3, 2):                              # re-sorted in the title index: "#n - …" with the numbers
            master = m.section(root, typ).kids(b'mhyp')[0]
            idx = next(x for x in master.kids(b'mhod') if x.u32(12) == 52 and struct.unpack_from('<I', x.raw, 0)[0] == 3)
            cnt = struct.unpack_from('<I', idx.raw, 4)[0]
            order = [m.strings(tracks[i]).get(1) for i in struct.unpack_from(f'<{cnt}I', idx.raw, 48)]
            self.assertEqual(sorted(order, key=m.sort_key), order)
        grouped = m.section(root, 3).kids(b'mhyp')[1].kids(b'mhip')
        self.assertTrue(grouped[0].u32(16) & 0x100)
        self.assertEqual(m.strings(grouped[0])[1], 'Test')
        self.assertEqual([ip.u32(32) for ip in grouped[1:]], [grouped[0].u32(20)] * 2)
        raw = open(self.db, 'rb').read()
        quiet(m.convert, self.ipod, 'mix_', self.backup)
        self.assertEqual(open(self.db, 'rb').read(), raw, 'a second run changes nothing')

    def test_order_by_place(self):
        # added at the same moment, no date in the comment: the later place in the playlist is the newer episode
        raw, root = m.load(self.db)
        ts = {t.u32(16): t for t in m.section(root, 1).kids(b'mhit')}
        ts[102].set32(0x68, ts[101].u32(0x68))
        open(self.db, 'wb').write(m.serialize(root))
        quiet(m.convert, self.ipod, 'mix_', self.backup)
        ts = {t.u32(16): t for t in m.section(self.root(), 1).kids(b'mhit')}
        self.assertGreater(ts[102].u32(0x8c), ts[101].u32(0x8c), '#2 above #1 (newest first)')

    def test_numbers_follow_the_dates(self):
        # the dates in the comments decide (mm/dd/yyyy), whatever the playlist's order or the dates added;
        # the same date: the playlist's order
        day = m.MAC_EPOCH + 1_780_000_000            # (added to Music in 2026, days apart)
        tracks = {1: song(1, 'A', ':x', added=day + 5 * 86400), 2: song(2, 'B', ':x', added=day),
                  3: song(3, 'C', ':x', added=day + 9 * 86400)}
        self.assertEqual(m.episode_numbers(tracks, [1, 2, 3]), {2: 1, 1: 2, 3: 3})
        m.set_string(tracks[3], 8, 'recorded 01/02/2020')
        m.set_string(tracks[1], 8, '10/29/2026')
        self.assertEqual(m.episode_numbers(tracks, [1, 2, 3]), {3: 1, 2: 2, 1: 3})
        m.set_string(tracks[2], 8, '10/29/2026')
        self.assertEqual(m.episode_numbers(tracks, [1, 2, 3]), {3: 1, 1: 2, 2: 3})
        for typ in (1, 2, 3):
            self.assertEqual(m.episode_date(tracks[typ], 0) + 1, m.episode_date(tracks[typ], 1))

    def test_renumbering(self):
        # a number Clickwheel put there before is replaced, not repeated
        raw, root = m.load(self.db)
        t = next(t for t in m.section(root, 1).kids(b'mhit') if t.u32(16) == 101)
        m.set_string(t, 1, '#7 - Mix One')
        self.assertEqual(m.numbered_title(t, 3), '#3 - Mix One')

    def test_comment_date(self):
        raw, root = m.load(self.db)
        ts = {t.u32(16): t for t in m.section(root, 1).kids(b'mhit')}
        ts[101].children.append(m.string_mhod(8, 'Recorded live 10/29/2026'))
        ts[102].children.append(m.string_mhod(8, '29/10/2026'))          # not mm/dd: the date added
        open(self.db, 'wb').write(m.serialize(root))
        quiet(m.convert, self.ipod, 'mix_', self.backup)
        ts = {t.u32(16): t for t in m.section(self.root(), 1).kids(b'mhit')}
        self.assertEqual(time.gmtime(ts[101].u32(0x8c) - m.MAC_EPOCH)[:3], (2026, 10, 29))
        self.assertNotEqual(time.gmtime(ts[102].u32(0x8c) - m.MAC_EPOCH)[:3], (2026, 10, 29))

    def test_other_prefix(self):
        open(self.db, 'wb').write(database('Mixtape_Summer'))
        self.assertEqual(m.scan(self.root(), 'mix_')['playlists'], [])
        quiet(m.convert, self.ipod, 'mixtape_', self.backup)
        self.assertIn('series: Summer', quiet(m.list_mixes, self.root()))

    def test_restore_finder_version(self):
        finder = open(self.db, 'rb').read()             # what Finder wrote
        quiet(m.convert, self.ipod, 'mix_', self.backup)
        raw, root = m.load(self.db)                     # a second change on top (e.g. a new playlist name)
        t = next(t for t in m.section(root, 1).kids(b'mhit') if t.u32(16) == 103)
        m.set_string(t, 1, 'Changed')
        m.write_db(self.db, root, self.backup)
        self.assertIsNotNone(m.finder_version(self.ipod, self.backup))
        quiet(m.restore_finder, self.ipod, self.backup)
        self.assertEqual(open(self.db, 'rb').read(), finder, "back to Finder's own database, before both changes")
        self.assertIsNone(m.finder_version(self.ipod, self.backup))
        with self.assertRaises(SystemExit):
            m.restore_finder(self.ipod, self.backup)

    def test_stopped_between_record_and_database(self):
        # the record of what is written comes first, so wherever Clickwheel stops, Finder's version can be
        # put back: before the database is replaced the iPod is as it was (an unused record does no
        # harm); right after, the record is already there
        from unittest import mock
        finder = open(self.db, 'rb').read()
        real = os.replace
        with mock.patch.object(m.os, 'replace', side_effect=OSError(5, 'Input/output error')):
            with self.assertRaises(OSError):
                quiet(m.convert, self.ipod, 'mix_', self.backup)
        self.assertEqual(open(self.db, 'rb').read(), finder)
        self.assertIsNone(m.finder_version(self.ipod, self.backup))

        def replace_then_stop(a, b):
            real(a, b)
            raise KeyboardInterrupt                     # (stopped right after the database was replaced)
        with mock.patch.object(m.os, 'replace', side_effect=replace_then_stop):
            with self.assertRaises(KeyboardInterrupt):
                quiet(m.convert, self.ipod, 'mix_', self.backup)
        self.assertNotEqual(open(self.db, 'rb').read(), finder)
        self.assertIsNotNone(m.finder_version(self.ipod, self.backup))
        quiet(m.restore_finder, self.ipod, self.backup)
        self.assertEqual(open(self.db, 'rb').read(), finder)

    def test_no_restore_after_a_sync(self):
        quiet(m.convert, self.ipod, 'mix_', self.backup)
        d = bytearray(open(self.db, 'rb').read())
        d[0x30] ^= 1                                   # a sync in Finder wrote its own database
        open(self.db, 'wb').write(d)
        self.assertIsNone(m.finder_version(self.ipod, self.backup))
        with self.assertRaises(SystemExit):
            m.restore_finder(self.ipod, self.backup)
        self.assertEqual(open(self.db, 'rb').read(), bytes(d))

    def finder_podcast(self, root):
        """A podcast Finder synced (its own source library, its own series) next to the mixes."""
        t = song(104, 'Some Show #1', ':iPod_Control:Music:F01:DDDD.mp3')
        t.header[0x124:0x12c] = bytes.fromhex('99aabbccddeeff00')
        m.mark_episode(t)
        m.section(root, 1).children.append(t)
        group = m.Chunk(b'mhip', m.GROUP_ITEM_HDR, [m.string_mhod(1, 'Some Show')])
        group.set32(20, 777)
        for typ in (3, 2):
            pod = next(p for p in m.section(root, typ).kids(b'mhyp') if struct.unpack_from('<H', p.header, 42)[0] == 1)
            ep = item(778, 104)
            ep.set32(32, 777 if typ == 3 else 0)
            pod.children += [group, ep] if typ == 3 else [ep]

    def test_rebuild_playlists_without_a_backup(self):
        original = self.root()
        quiet(m.convert, self.ipod, 'mix_', self.backup)
        shutil.rmtree(self.backup)                      # the copy of Finder's database is gone
        self.assertIsNone(m.finder_version(self.ipod, self.backup))
        self.assertEqual(m.scan(self.root(), 'mix_')['episodes'], 2)
        out = quiet(m.rebuild, self.ipod, 'mix_', self.backup)
        self.assertIn('OK: rebuilt 1 playlist(s) with 2 song(s)', out)
        root = self.root()
        self.assertEqual(m.scan(root, 'mix_')['episodes'], 0)
        tracks = {t.u32(16): t for t in m.section(root, 1).kids(b'mhit')}
        before = {t.u32(16): t for t in m.section(original, 1).kids(b'mhit')}
        for tid in (101, 102):
            t = tracks[tid]
            self.assertEqual(t.u32(0xD0), 1)
            self.assertEqual(bytes(t.header[0xa5:0xa8]), b'\0\0\0')
            self.assertEqual(t.header[0x197], 0)
            self.assertEqual(bytes(t.header[0x124:0x12c]), LIBRARY_ID, 'the music library\'s songs again')
            self.assertEqual(m.strings(t), m.strings(before[tid]), 'title back without the number, no album')
            a, b = bytes(t.header), bytes(before[tid].header)
            self.assertEqual([i for i in range(len(a)) if a[i] != b[i]], [], 'the track is back to what Finder wrote')
        for typ in (3, 2):
            pls = m.section(root, typ).kids(b'mhyp')
            self.assertEqual([m.strings(p).get(1) for p in pls], ['iPod', 'mix_Test'], 'the empty Podcasts playlist goes')
            pl = pls[1]
            self.assertEqual([ip.u32(24) for ip in pl.kids(b'mhip')], [102, 101], 'in the order of the numbers (by date)')
            h = pl.header
            self.assertEqual(h[0x1c:0x24], h[0x44:0x4c], 'the playlist id is stored twice')
            self.assertEqual(bytes(h[0x3c:0x44]), LIBRARY_ID)
            self.assertEqual(h[20], 0)
            self.assertEqual(struct.unpack_from('<H', h, 42)[0], 0, 'a regular playlist, not Podcasts')
            self.assertEqual([c.u32(12) for c in pl.kids(b'mhod')], [1, 100, 102], 'as Finder writes it, view settings from the master')
            for ip in pl.kids(b'mhip'):
                self.assertEqual(ip.children[0].u32(12), 100)
                self.assertEqual(struct.unpack_from('<I', ip.children[0].raw, 0)[0], ip.u32(20), 'its position is its own id')
                self.assertEqual(ip.header[0x2c:0x34], before[ip.u32(24)].header[0x70:0x78], 'the song\'s persistent id')
        for typ in (2, 3):
            ids = [ip.u32(20) for p in m.section(root, typ).kids(b'mhyp') for ip in p.kids(b'mhip')]
            self.assertEqual(len(ids), len(set(ids)), 'item ids are unique')
        self.assertEqual(m.scan(root, 'mix_')['playlists'], [{'series': 'Test', 'tracks': 2, 'todo': 2}], 'ready for Make Mixes')
        raw = open(self.db, 'rb').read()
        self.assertIn('nothing to rebuild', quiet(m.rebuild, self.ipod, 'mix_', self.backup))
        self.assertEqual(open(self.db, 'rb').read(), raw, 'a second run changes nothing')
        self.assertTrue(os.path.exists(self.backup) and os.listdir(self.backup), 'a copy of the database from before is kept')

    def test_rebuild_puts_the_sorted_lists_back(self):
        raw, root = m.load(self.db)                     # song 103 has an album; the mixes (positions 0, 1) have none
        t = {t.u32(16): t for t in m.section(root, 1).kids(b'mhit')}[103]
        t.children.append(m.string_mhod(3, 'Zed'))
        for typ in (2, 3):
            master = m.section(root, typ).kids(b'mhyp')[0]
            master.children += [blob_mhod(52, struct.pack('<II', 4, 3) + bytes(40) + struct.pack('<III', 2, 0, 1)),
                                blob_mhod(53, struct.pack('<II', 4, 2) + bytes(8) + struct.pack('<IIIIII', ord('Z'), 0, 1, 0, 1, 2))]
        # Finder's order: Zed first, then the songs without an album by title, under letter 0
        for typ in (2, 3):
            idx = [c for c in m.section(root, typ).kids(b'mhyp')[0].kids(b'mhod') if c.u32(12) == 52 and c.raw[0] == 4][0]
            idx.raw = idx.raw[:48] + struct.pack('<III', 2, 0, 1)
        open(self.db, 'wb').write(m.serialize(root))
        original = self.root()
        quiet(m.convert, self.ipod, 'mix_', self.backup)
        converted = self.root()
        self.assertNotEqual([bytes(c.raw) for c in m.section(converted, 3).kids(b'mhyp')[0].kids(b'mhod')],
                            [bytes(c.raw) for c in m.section(original, 3).kids(b'mhyp')[0].kids(b'mhod')])
        quiet(m.rebuild, self.ipod, 'mix_', self.backup)
        for typ in (2, 3):
            a, b = (m.section(r, typ).kids(b'mhyp')[0].kids(b'mhod') for r in (original, self.root()))
            self.assertEqual([bytes(c.raw) for c in a if c.u32(12) in (52, 53) and c.raw[0] == 4],
                             [bytes(c.raw) for c in b if c.u32(12) in (52, 53) and c.raw[0] == 4],
                             'Finder\'s album list and its letter 0 for songs without an album')

    def test_rebuild_leaves_podcasts_alone(self):
        raw, root = m.load(self.db)
        quiet(m.convert, self.ipod, 'mix_', self.backup)
        raw, root = m.load(self.db)
        self.finder_podcast(root)
        open(self.db, 'wb').write(m.serialize(root))
        before_scan = m.scan(self.root(), 'mix_')
        self.assertEqual(before_scan['episodes'], 2, 'only the mixes count, not Finder\'s podcast')
        quiet(m.rebuild, self.ipod, 'mix_', self.backup)
        root = self.root()
        tracks = {t.u32(16): t for t in m.section(root, 1).kids(b'mhit')}
        self.assertEqual(tracks[104].u32(0xD0), 5)
        self.assertEqual(bytes(tracks[104].header[0x124:0x12c]), bytes.fromhex('99aabbccddeeff00'))
        for typ in (3, 2):
            pls = m.section(root, typ).kids(b'mhyp')
            self.assertEqual([m.strings(p).get(1) for p in pls], ['iPod', 'Podcasts', 'mix_Test'], 'Podcasts stays: it holds a podcast')
            kids = pls[1].kids(b'mhip')
            self.assertEqual([ip.u32(24) for ip in kids if not ip.u32(16) & 0x100], [104])
            if typ == 3:
                self.assertEqual([m.strings(ip)[1] for ip in kids if ip.u32(16) & 0x100], ['Some Show'], 'the mixes\' series are gone')

    def test_rebuild_adds_to_a_playlist_that_came_back(self):
        quiet(m.convert, self.ipod, 'mix_', self.backup)
        raw, root = m.load(self.db)
        for typ in (2, 3):                              # a Finder sync wrote the (still empty) playlist again
            lst = m.section(root, typ)
            lst.children.append(playlist('MIX_Test', [], 5000))
        open(self.db, 'wb').write(m.serialize(root))
        quiet(m.rebuild, self.ipod, 'mix_', self.backup)
        for typ in (2, 3):
            pls = m.section(self.root(), typ).kids(b'mhyp')
            self.assertEqual([m.strings(p).get(1) for p in pls], ['iPod', 'MIX_Test'], 'one playlist, not two')
            self.assertEqual([ip.u32(24) for ip in pls[1].kids(b'mhip')], [102, 101])   # (numbered by date)

    def test_rebuild_refuses_unknown_layout(self):
        quiet(m.convert, self.ipod, 'mix_', self.backup)
        d = bytearray(open(self.db, 'rb').read())
        struct.pack_into('<I', d, 0x10, 0x30)
        open(self.db, 'wb').write(d)
        with self.assertRaises(SystemExit):
            m.rebuild(self.ipod, 'mix_', self.backup)
        self.assertEqual(open(self.db, 'rb').read(), bytes(d))

    def kept(self):
        folder = os.path.join(self.ipod, '.clickwheel', 'itunesdb-backups')
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else []

    def test_copies_are_kept_on_the_ipod(self):
        finder = open(self.db, 'rb').read()
        quiet(m.convert, self.ipod, 'mix_')             # no folder given: on the iPod itself, hidden
        files = self.kept()
        self.assertEqual(len(files), 2)
        self.assertTrue(files[0].startswith('iTunesDB-') and files[1] == files[0] + '.after')
        self.assertFalse(os.path.exists(self.backup), 'nothing on this Mac')
        self.assertIsNotNone(m.finder_version(self.ipod), 'so any Mac can put it back')
        self.assertTrue(m.scan(self.root(), 'mix_', self.ipod)['episodes'])
        quiet(m.restore_finder, self.ipod)
        self.assertEqual(open(self.db, 'rb').read(), finder)
        self.assertEqual(self.kept(), [], 'the copies it used are removed: the iPod has little room')

    def test_copies_from_earlier_versions_on_the_mac(self):
        finder = open(self.db, 'rb').read()
        quiet(m.convert, self.ipod, 'mix_', self.backup)    # where earlier versions kept them
        self.assertIsNone(m.finder_version(self.ipod))
        self.assertIsNotNone(m.finder_version(self.ipod, None, [self.backup]))
        quiet(m.restore_finder, self.ipod, None, [self.backup])
        self.assertEqual(open(self.db, 'rb').read(), finder)
        self.assertIsNone(m.finder_version(self.ipod, None, [self.backup]))

    def test_old_copies_go_after_a_sync(self):
        quiet(m.convert, self.ipod, 'mix_')
        synced = database(track=31)
        open(self.db, 'wb').write(synced)                   # a sync in Finder wrote its own database
        self.assertIsNone(m.finder_version(self.ipod))
        quiet(m.convert, self.ipod, 'mix_')
        files = self.kept()
        self.assertEqual(len(files), 2, 'the copy from before the sync is gone: no restore can use it')
        self.assertEqual(open(os.path.join(self.ipod, '.clickwheel', 'itunesdb-backups', files[0]), 'rb').read(), synced)
        quiet(m.restore_finder, self.ipod)
        self.assertEqual(open(self.db, 'rb').read(), synced)

    def test_chain_of_copies_survives_a_second_change(self):
        finder = open(self.db, 'rb').read()
        quiet(m.convert, self.ipod, 'mix_')
        raw, root = m.load(self.db)
        t = next(t for t in m.section(root, 1).kids(b'mhit') if t.u32(16) == 103)
        m.set_string(t, 1, 'Changed')
        m.write_db(self.db, root, m.backup_dir(self.ipod))
        quiet(m.rebuild, self.ipod, 'mix_')                 # prunes, but keeps what the chain needs
        self.assertEqual(len(self.kept()), 6)
        quiet(m.restore_finder, self.ipod)
        self.assertEqual(open(self.db, 'rb').read(), finder, 'back to Finder\'s database through all three changes')
        self.assertEqual(self.kept(), [])

    def test_no_copy_no_change(self):
        raw = open(self.db, 'rb').read()
        blocked = os.path.join(self.dir, 'a file')
        open(blocked, 'w').write('x')                       # a copy can't be made here
        with self.assertRaises(SystemExit) as e:
            m.convert(self.ipod, 'mix_', os.path.join(blocked, 'backups'))
        self.assertIn('could not keep a copy', str(e.exception))
        self.assertEqual(open(self.db, 'rb').read(), raw, 'the database is only changed once its copy is safe')

    def test_refuses_unknown_layout(self):
        d = bytearray(open(self.db, 'rb').read())
        struct.pack_into('<I', d, 0x10, 0x30)
        open(self.db, 'wb').write(d)
        with self.assertRaises(SystemExit):
            m.convert(self.ipod, 'mix_', self.backup)
        self.assertEqual(open(self.db, 'rb').read(), bytes(d))


if __name__ == '__main__':
    unittest.main()
