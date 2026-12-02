"""scripts/catalog_list.py (the catalog order for patch.py --catalog) on a synthetic iTunesDB: no Apple data."""
import os, struct, sys, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
import mixes as m          # noqa: E402
import catalog_list as c   # noqa: E402
from test_mixes import blob_mhod, database, song  # noqa: E402

ALBUMS = ['Unity [AL040]', 'Smoke [AL101]', 'Colossal [AL095]', 'Days Gone [AL010]', 'Plain Album', 'Unity [AL040]']


def library():
    """Six songs with these albums (two on Unity, Finder's order: song 6 before song 1), Finder's album list."""
    root = m.load_bytes(database())
    lt = m.section(root, 1)
    lt.children = []
    for n, album in enumerate(ALBUMS):
        s = song(201 + n, f'Song {n + 1}', f':iPod_Control:Music:F00:S{n}.mp3')
        s.children.append(m.string_mhod(3, album))
        lt.children.append(s)
    finder = sorted(range(len(ALBUMS)), key=lambda i: (m.sort_key(ALBUMS[i]), -i))   # 6 before 1 within Unity
    for typ in (3, 2):
        master = next(p for p in m.section(root, typ).kids(b'mhyp') if p.header[20] == 1)
        master.children = [x for x in master.children if not (x.tag == b'mhod' and x.u32(12) == 52)]
        at = max(i for i, x in enumerate(master.children) if x.tag == b'mhod') + 1
        master.children.insert(at, blob_mhod(52, struct.pack('<II', 4, len(ALBUMS)) + bytes(40)
                                             + b''.join(struct.pack('<I', i) for i in finder)))
    return root


def entries(root, typ, number):
    master = next(p for p in m.section(root, typ).kids(b'mhyp') if p.header[20] == 1)
    x = c.index(master, number)
    if x is None:
        return None
    cnt = struct.unpack_from('<I', x.raw, 4)[0]
    return list(struct.unpack_from(f'<{cnt}I', x.raw, 48))


class Catalog(unittest.TestCase):
    def test_catalog_number(self):
        self.assertEqual(c.catalog('Unity [AL040]'), ('AL', 40))
        self.assertEqual(c.catalog('x [al-7]'), ('AL', 7))
        self.assertEqual(c.catalog('x [ AL 105 ]'), ('AL', 105))
        self.assertIsNone(c.catalog('Plain Album'))

    def test_order(self):
        root = library()
        self.assertFalse(c.current(root))
        c.add_catalog_list(root)
        self.assertTrue(c.current(root))
        for typ in (3, 2):
            order = entries(root, typ, 24)
            # AL010, AL040 (song 6 then 1, as in Finder's list), AL095, AL101, then without a number
            self.assertEqual(order, [3, 5, 0, 2, 1, 4])
            self.assertEqual(entries(root, typ, 4), sorted(range(6), key=lambda i: (m.sort_key(ALBUMS[i]), -i)))

    def test_replaces_and_reads_back(self):
        root = library()
        c.add_catalog_list(root)
        c.add_catalog_list(root)                     # again: replaced, not added twice
        for typ in (3, 2):
            master = next(p for p in m.section(root, typ).kids(b'mhyp') if p.header[20] == 1)
            self.assertEqual(sum(1 for x in master.kids(b'mhod') if x.u32(12) == 52), 2)
        raw = m.serialize(root)
        self.assertEqual(m.serialize(m.load_bytes(raw)), raw)

    def test_runs_like_the_app(self):
        # the app runs the scripts with python -I (the script's folder isn't on the import path)
        import json, subprocess, tempfile
        with tempfile.TemporaryDirectory() as ipod:
            os.makedirs(os.path.join(ipod, 'iPod_Control', 'iTunes'))
            open(os.path.join(ipod, 'iPod_Control', 'iTunes', 'iTunesDB'), 'wb').write(m.serialize(library()))
            scripts = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts')
            r = subprocess.run([sys.executable, '-I', '-B', os.path.join(scripts, 'mixes.py'), 'scan', ipod, '--json'],
                               capture_output=True, text=True, cwd=ipod)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIs(json.loads(r.stdout)['catalog'], False)
            r = subprocess.run([sys.executable, '-I', '-B', os.path.join(scripts, 'catalog_list.py'), ipod],
                               capture_output=True, text=True, cwd=ipod)
            self.assertIn('OK: wrote the catalog list', r.stdout, r.stderr)
            r = subprocess.run([sys.executable, '-I', '-B', os.path.join(scripts, 'mixes.py'), 'scan', ipod, '--json'],
                               capture_output=True, text=True, cwd=ipod)
            self.assertIs(json.loads(r.stdout)['catalog'], True)

    def test_needs_finders_album_list(self):
        root = m.load_bytes(database())              # its master playlists have no sort number 4 list
        with self.assertRaises(SystemExit):
            c.add_catalog_list(root)


if __name__ == '__main__':
    unittest.main()
