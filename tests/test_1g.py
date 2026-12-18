"""The iPod 1G 1.5 (firmware/ipod1g.bin on this Mac; skipped without it): the extension (layout, Settings >
Clickwheel, the Now Playing menu with Apple's own rows) and the in-place patches (music order, label ->
albums / composers, title). docs/REVERSE_ENGINEERING.md, "iPod 1G". No device access."""
import os, struct, subprocess, sys, tempfile, unittest

from helpers import ROOT
import extension as X
import nowplaying as N
import clickwheelscreen as C

PATH = os.path.join(ROOT, 'firmware', 'ipod1g.bin')
BASE = open(PATH, 'rb').read() if os.path.exists(PATH) else None


def osos(buf):
    lay = X.layout(buf)
    return buf[lay['start']:lay['start'] + lay['profile'].osos_len]


@unittest.skipUnless(BASE, 'needs a 1G firmware dump (firmware/ipod1g.bin)')
class Extension1G(unittest.TestCase):
    def test_layout(self):
        lay = X.layout(BASE)
        self.assertEqual((lay['profile'].name, lay['start'], lay['osos_end']), ('1g', 0x4400, 0x31A000))
        out = X.extend(BASE, {'exp-layout'})
        self.assertEqual(X.strip(out), BASE)
        self.assertEqual(X.verify(out), {'exp-layout'})
        d = X.layout(out)['dir']
        self.assertEqual([(t, o, n) for t, _, o, n in d], [('osos', 0x4400, 0x338000), ('aupd', 0x33C400, 0x1BB7D5)])
        o = osos(out)
        h = X.read_header(o)
        # the startup words point at the new marker; Apple's marker cleared; +0xE8 (code on the 1G) untouched
        self.assertEqual(struct.unpack_from('<I', o, 0x450)[0], 0x04000000 + h['end'] - 4)
        self.assertEqual(struct.unpack_from('<I', o, 0x1014)[0], 0x04000000 + h['end'] - 4)
        self.assertEqual(o[h['end'] - 4:h['end']], X.MARKER)
        self.assertEqual(o[0xE8:0xEC], BASE[0x4400 + 0xE8:0x4400 + 0xEC])
        self.assertEqual(struct.unpack_from('<I', o, 0x315AA4)[0], 0)
        self.assertLess(0x338000, 0x347380)                 # below the firmware's data

    def test_screen_and_now_playing(self):
        out = X.extend(BASE, {'npmenu'}, '0.15.0 (500)')
        self.assertEqual(X.strip(out), BASE)
        o = osos(out)
        settings = N.records(X.resource(o, 'Menu', 0x278E))
        apple = N.records(X.resource(BASE[0x4400:0x4400 + 0x315AA8], 'Menu', 0x278E))
        self.assertEqual(settings[:-1], apple)                  # Apple's rows in their places (settings by place?)
        self.assertEqual(struct.unpack_from('<I', settings[-1], 12)[0], 1575 * 4 + 2)     # Clickwheel at the end
        self.assertEqual(X.resource(o, 'Str ', C.S_ROWS + 1), b'Now Playing menu\0')
        rows = N.records(X.resource(o, 'Menu', N.MENU))
        self.assertEqual([struct.unpack_from('<I', r, 12)[0] // 4 for r in rows[:4]], [N.ALBUM_1G, N.ARTIST_1G,
                                                                                    N.COMPOSER_1G, N.LABEL_1G])
        self.assertEqual([struct.unpack_from('<I', r, 24)[0] for r in rows[4:]], [0x27A5, 0x27A9, 0x27C9])
        # Browse: the select methods' table words point at the code, Apple's selects there before
        blob, meta = N.code_1g()
        self.assertEqual(o[meta['address']:meta['address'] + len(blob)], blob)
        for w, (apple, name) in N.METHODS_1G.items():
            self.assertEqual(struct.unpack_from('<I', BASE, 0x4400 + w)[0], apple)
            self.assertEqual(struct.unpack_from('<I', o, w)[0], meta['symbols'][name])
        F = N.script_functions(X.resource(o, 'TCmd', 0x2380))
        A = N.script_functions(X.resource(BASE[0x4400:0x4400 + 0x315AA8], 'TCmd', 0x2380))
        # hold Center = mode 2 of key 0x6F (0x6E is Menu: Apple's backlight hold, script 1375)
        reg = (N.method(0x5F, N.integer(3), N.integer(0x6F), owner=0x05F5)
               + N.method(0x5E, N.integer(2), N.integer(0x6F), N.symbol(N.OPEN_1G), owner=0x05F5))
        size = lambda r: struct.unpack_from('<H', r, 8)[0]
        self.assertEqual(F[1313][10:10 + size(F[1313])].rstrip(b'\0'), (reg + A[1313][10:10 + size(A[1313])]).rstrip(b'\0'))
        # new scripts from the table's top: 1525-1574 are the firmware's globals (the app is 0x5F5 = 1525)
        self.assertEqual(sorted(set(F) - set(A)), list(range(1575, 1588)))
        # each Browse script: the native browse (-2, -3), the rebuilt history, then Apple's picked script's tail
        for atom, kind in ((N.ALBUM_1G, 'album'), (N.ARTIST_1G, 'artist'), (N.COMPOSER_1G, 'composer'),
                           (N.LABEL_1G, 'genre')):
            picked, prop, targets = N.PICKED_1G[kind]
            c = F[atom][10:10 + size(F[atom])]
            self.assertIn(N.call(0x4CC, N.integer(0x3300), N.integer(prop)) + N.call(targets[0], N.integer(0)), c)
            self.assertIn(N.call(N.PARENTS_1G), c)
        # Center: the press arms the release (1308: 0x4C0(1324) -> 0x4C0(ARM)); the release starts the scrubbing
        self.assertEqual(A[1308][10:10 + size(A[1308])].rstrip(b'\0'), N.call(0x4C0, N.symbol(1324)))
        self.assertEqual(F[1308][10:10 + size(F[1308])].rstrip(b'\0'), N.call(0x4C0, N.symbol(N.ARM_1G)))
        self.assertEqual(F[N.ENTER_1G][10:10 + size(F[N.ENTER_1G])].rstrip(b'\0'),
                         N.method(0x5F, N.integer(3), N.integer(0x6F), owner=0x05F5) + N.call(1324) + b'\x43\x05')
        self.assertNotIn(N.integer(0x6E), F[1313])                # Menu's hold stays Apple's (backlight)
        for atom in A:
            if atom not in (1313, 1316, 1308):
                self.assertEqual(F[atom], A[atom], atom)
        hidden = osos(X.extend(BASE, {'npmenu', 'np-hide-repeat'}))
        self.assertEqual(len(N.records(X.resource(hidden, 'Menu', N.MENU))), 6)


    def test_releases(self):
        out = X.extend(BASE, {'releases', 'npmenu'})
        self.assertEqual(X.strip(out), BASE)
        o = osos(out)
        for k, apple in X._RELEASES['1g'].items():
            self.assertEqual(X.resource(BASE[0x4400:0x4400 + 0x315AA8], 'Str ', k), apple)
            self.assertEqual(X.resource(o, 'Str ', k), apple.replace(b'Albums', b'Releases'))


@unittest.skipUnless(BASE, 'needs a 1G firmware dump (firmware/ipod1g.bin)')
class Patches1G(unittest.TestCase):
    def run_patch(self, *a):
        r = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'patch.py'), '--model', '1g', *a, '--json'],
                           capture_output=True, text=True)
        import json
        return r.returncode, json.loads(r.stdout or '{}')

    def test_build_and_remove(self):
        with tempfile.TemporaryDirectory() as d:
            out, off = os.path.join(d, 'out.bin'), os.path.join(d, 'off.bin')
            code, rep = self.run_patch('-i', PATH, '-o', out, '--albums', '--title', 'Clicks', '--musicorder',
                                       'albums,songs,artists', '--npmenu', '--built-by', 'test')
            self.assertEqual(code, 0, rep)
            code, rep = self.run_patch('-i', out, '--check')
            p = rep['patches']
            self.assertEqual((p['albums']['state'], p['title']['name'], p['musicorder']['shown'], rep['extension']),
                             ('applied', 'Clicks', 3, ['npmenu']))
            self.assertEqual(rep['npmenu_rows_available'], ['album', 'artist', 'composer', 'label', 'shuffle', 'repeat', 'sleep'])
            code, rep = self.run_patch('-i', out, '-o', off, '--exact')
            self.assertEqual(open(off, 'rb').read(), BASE)


if __name__ == '__main__':
    unittest.main()
