"""The Now Playing menu on the iPod 4G 3.1.1 (nowplaying.changes_4g): Apple's own rows (Shuffle, Repeat, Sleep
Timer) and scripts built only from the 4G counterparts of the Video's (docs/REVERSE_ENGINEERING.md, "iPod 4G
3.1.1"). The emulator runs only the Video's firmware, so these tests check the build byte for byte against
Apple's own scripts and rows. Needs a 4G firmware copy on this Mac (skipped without one). No device access."""
import os, struct, unittest

from helpers import ROOT  # noqa: F401  (puts scripts/ on sys.path)
import extension as X
import nowplaying as N
from test_clickwheelscreen import G4


def code(functions, atom):
    r = functions[atom]
    return r[10:10 + struct.unpack_from('<H', r, 8)[0]]


@unittest.skipUnless(G4, 'needs a 4G firmware copy on this Mac')
class NowPlaying4G(unittest.TestCase):
    def setUp(self):
        self.out = X.extend(G4, {'npmenu'})
        lay = X.layout(self.out)
        self.osos = self.out[lay['start']:lay['start'] + lay['profile'].osos_len]
        self.apple = G4[0x4600:0x4600 + 0x356F14]
        self.F = N.script_functions(X.resource(self.osos, 'TCmd', 0x2380))
        self.A = N.script_functions(X.resource(self.apple, 'TCmd', 0x2380))

    def test_round_trip(self):
        self.assertEqual(X.strip(self.out), G4)
        self.assertTrue(X.is_current(self.out))
        self.assertEqual(X.verify(self.out), {'npmenu'})

    def test_the_counterparts_have_the_videos_shape(self):
        F = N.G4
        app = N.symbol(F['app'])
        # 2030 (the Video's 4252) starts: if APP.0x81(Now Playing's activation 2015) is on top
        self.assertTrue(code(self.A, F['reset_controls']).startswith(app + N.op(0x35, 0x81) + b'\x39' + N.symbol(F['activate'])))
        self.assertEqual(struct.unpack_from('<H', self.A[F['reset_controls']], 2)[0], 1)      # one parameter, as 4252
        # 1888 (4008): if the global holds a handler, register it for (3, 0x6F)
        c = code(self.A, F['swallow_release'])
        self.assertIn(app + N.op(0x35, F['register']) + b'\x39' + N.integer(3) + N.integer(0x6F), c)
        # 1892 (4012): two calls, the second Apple's 0x75D(0x744) as in About
        self.assertTrue(code(self.A, F['menu_keys']).endswith(N.call(0x75D, N.symbol(0x744)) + b'\x43\x05'))
        # 2015 / 2019 (4244 / 4239): the pair starts with 0x7C6 / 0x7C7, as the Video's with 0x1006 / 0x1007
        self.assertTrue(code(self.A, F['activate']).startswith(N.call(0x7C6)))
        self.assertTrue(code(self.A, F['cleanup']).startswith(N.call(0x7C7)))
        # the background and view calls as Apple's Settings screen (2139) makes them
        self.assertEqual(code(self.A, 2139).rstrip(b'\0'), N.method(F['set_background'], N.integer(F['background']), owner=F['renderer'])
                         + N.call(F['show_view'], N.integer(0x278E)) + b'\x43\x05')

    def test_scripts(self):
        F = N.G4
        app = F['app']
        self.assertEqual(code(self.F, N.OPEN_4G).rstrip(b'\0'),
                         N.call(F['reset_controls'], b'\x42') + N.call(F['title'], N.integer(0x80), N.integer(N.VIEW))
                         + N.method(F['push'], N.symbol(N.SCREEN_4G), owner=app)
                         + N.method(0xEA, N.integer(-16), owner=N.MUSIC_4G)          # the top row
                         + N.method(F['register'], N.integer(3), N.integer(0x6F), N.symbol(F['swallow_release']), owner=app)
                         + b'\x43\x05')
        self.assertEqual(code(self.F, N.SCREEN_4G).rstrip(b'\0'),
                         N.call(F['menu_keys']) + N.call(F['after_push'])
                         + N.method(F['set_background'], N.integer(F['background']), owner=F['renderer'])
                         + N.call(F['show_view'], N.method(0xEA, N.integer(-5), owner=N.MUSIC_4G, keep=True))
                         + b'\x43\x05')
        # Add / Remove: the native operation, then on success Apple's flash of the selected row (as script 2078)
        flash = N.method(0xAF, N.method(0xAA, owner=F['renderer'], keep=True), owner=F['renderer'])
        apple = code(self.A, 2078)        # Apple's: the selected row (0xAA) kept in a local, then 0xAF of it
        self.assertIn(N.symbol(F['renderer']) + N.op(0x35, 0xAA), apple)
        self.assertIn(N.symbol(F['renderer']) + N.op(0x35, 0xAF) + b'\x39' + N.op(0x56, 0) + N.op(0x3A, 1), apple)
        for atom, operation in ((N.ADD_4G, -6), (N.REMOVE_4G, -7)):
            body = N.method(0xEA, N.integer(operation), owner=N.MUSIC_4G, keep=True)
            self.assertEqual(code(self.F, atom).rstrip(b'\0'), body + N.op(0x07, 3 + len(flash)) + flash + b'\x43\x05')
        # Apple's activation and cleanup: a prefix, then their own code unchanged
        for atom, prefix in ((F['activate'], N.method(F['register'], N.integer(2), N.integer(0x6F), N.symbol(N.OPEN_4G), owner=app)),
                             (F['cleanup'], N.method(F['remove'], N.integer(2), N.integer(0x6F), owner=app))):
            self.assertEqual(code(self.F, atom).rstrip(b'\0'), (prefix + code(self.A, atom)).rstrip(b'\0'))
            self.assertEqual(self.F[atom][2:6], self.A[atom][2:6])            # parameters and locals
        # every other script is Apple's (the Clickwheel screen's are new too)
        for atom, r in self.A.items():
            if atom not in (F['activate'], F['cleanup']):
                self.assertEqual(self.F[atom], r, atom)

    def test_rows_are_apples(self):
        rows = N.records(X.resource(self.osos, 'Menu', N.MENU))
        settings = N.records(X.resource(self.apple, 'Menu', 0x278D))
        sleep = [r for r in N.records(X.resource(self.apple, 'Menu', 0x4581)) if N.u32(r, 12) == 2160 * 4 + 2]
        self.assertEqual(len(rows), 8)
        # On-The-Go: a plain row (no arrow, as the main menu's Shuffle Songs) in the Add and Remove copies
        for menu, atom, label in ((N.MENU, N.ADD_4G, N.S_ADD), (N.REMOVE_MENU, N.REMOVE_4G, N.S_REMOVE)):
            last = N.records(X.resource(self.osos, 'Menu', menu))[-1]
            self.assertEqual((N.u32(last, 12), struct.unpack_from('<H', last, 20)[0], N.u32(last, 24), N.u32(last, 28)),
                             (atom * 4 + 2, label, 0, 0x5001))
            self.assertEqual(N.records(X.resource(self.osos, 'Menu', menu))[:-1], rows[:-1])
        self.assertEqual(N.records(X.resource(self.osos, 'Menu', N.EMPTY_MENU)), rows[:-1])
        self.assertEqual(X.resource(self.osos, 'Str ', N.S_ADD), b'Add to On-The-Go\0')
        self.assertEqual(X.resource(self.osos, 'Str ', N.S_REMOVE), b'Remove from On-The-Go\0')
        # Browse: About's row (with its arrow), the command and label changed
        for new, atom, label in zip(rows, (N.ALBUM_4G, N.ARTIST_4G, N.COMPOSER_4G, N.LABEL_4G),
                                    (N.S_ALBUM, N.S_ARTIST, N.S_COMPOSER, N.S_LABEL)):
            want = bytearray(settings[0])
            struct.pack_into('<I', want, 4, 0x22)
            struct.pack_into('<I', want, 12, atom * 4 + 2)
            struct.pack_into('<HH', want, 20, label, 0)
            struct.pack_into('<I', want, 32, label)
            self.assertEqual(new, bytes(want))
        for new, apple in zip(rows[4:], (settings[2], settings[3], sleep[0])):
            want = bytearray(apple)
            struct.pack_into('<I', want, 4, 0x22)               # shown always: no visibility condition
            struct.pack_into('<H', want, 22, 0)
            self.assertEqual(new, bytes(want))
        hidden = X.extend(G4, {'npmenu', 'np-hide-repeat'})
        lay = X.layout(hidden)
        o = hidden[lay['start']:lay['start'] + lay['profile'].osos_len]
        self.assertEqual([N.u32(r, 24) for r in N.records(X.resource(o, 'Menu', N.MENU))][4:6], [0x27B5, 0x27D9])

    def test_screen_and_title(self):
        view = N.records(X.resource(self.osos, 'View', N.VIEW))
        self.assertEqual(N.u32(view[0], 0x5C), N.LIST)
        lst = X.resource(self.osos, 'View', N.LIST)
        self.assertEqual(N.u32(lst, 16), N.MENU)
        # no setting keeps its selected row (Apple's Settings list: 0x2B00), so it opens on the top row
        self.assertEqual(N.u32(X.resource(self.apple, 'View', 0xFFFFFF09), 20), 0x2B00)
        self.assertEqual(N.u32(lst, 20), 0xFFFFFFFF)
        self.assertEqual(lst[24:], X.resource(self.apple, 'View', 0xFFFFFF09)[24:])
        for view in (N.VIEW, N.REMOVE_VIEW, N.EMPTY_VIEW):
            self.assertIn(view, [N.u32(r, 12) for r in N.records(X.resource(self.osos, 'View', 0x250D))])
        self.assertEqual(X.resource(self.osos, 'Str ', N.VIEW), b'Now Playing\0')

    def test_back_screens_follow_the_hidden_rows(self):
        out = X.extend(G4, {'npmenu', X.NP_HIDE + 'album', X.NP_HIDE + 'composer'})
        lay = X.layout(out)
        F = N.script_functions(X.resource(out[lay['start']:lay['start'] + lay['profile'].osos_len], 'TCmd', 0x2380))
        screen = code(F, N.SCREEN_4G).rstrip(b'\0')[:-2]
        for name, row in (('artist', 0), ('label', 1)):         # the rows now: artist, label, shuffle, ...
            self.assertEqual(code(F, N.BACK_4G[name]).rstrip(b'\0'),
                             screen + N.method(0xEA, N.integer(-16 - row), owner=N.MUSIC_4G) + b'\x43\x05')

    def test_only_its_rows(self):
        every = {'npmenu'} | {X.NP_HIDE + r for r in N.ROWS_4G}
        with self.assertRaises(X.ExtensionError):
            X.extend(G4, every)
        with self.assertRaises(X.ExtensionError):           # On-The-Go alone isn't enough
            X.extend(G4, every - {X.NP_HIDE + 'otg'})
        self.assertEqual(X.verify(X.extend(G4, every - {X.NP_HIDE + 'album'})), every - {X.NP_HIDE + 'album'})

    def test_browse_scripts_are_apples_picked_scripts_after_the_native_browse(self):
        F = N.G4
        music = N.MUSIC_4G
        for atom, kind in ((N.ALBUM_4G, 'album'), (N.ARTIST_4G, 'artist'), (N.COMPOSER_4G, 'composer'),
                           (N.LABEL_4G, 'genre')):
            picked, prop, targets = N.PICKED_4G[kind]
            apple = code(self.A, picked).rstrip(b'\0')
            title = N.call(F['title'], N.integer(0x3300), N.integer(prop))
            target = [t for t in targets if apple.endswith(title + N.call(t, N.op(0x54, 0)) + b'\x43\x05')]
            self.assertEqual(len(target), 1, kind)                    # Apple's own title and next list
            sel = N.SELECT_4G[kind]
            tail = title + N.call(target[0], N.integer(0))
            parents = N.PARENTS_4G['label' if kind == 'genre' else kind]
            body = (N.call(F['without_drawing'], N.symbol(parents), b'\x43')
                    + N.method(sel, N.integer(-3), owner=music, keep=True) + N.op(0x07, 3 + len(tail)) + tail)
            want = N.method(sel, N.integer(-2), owner=music, keep=True) + N.op(0x07, 3 + len(body)) + body + b'\x43\x05'
            self.assertEqual(code(self.F, atom).rstrip(b'\0'), want, kind)
        # each rebuilds Home, Now Playing and the menu's screen for its row: the menu as hold Center shows it,
        # then that row selected (operation -16 - row of the album method: actions_4g.c)
        screen = code(self.F, N.SCREEN_4G).rstrip(b'\0')
        for row, name in enumerate(('album', 'artist', 'composer', 'label')):
            self.assertEqual(code(self.F, N.PARENTS_4G[name]).rstrip(b'\0'),
                             N.call(1855) + N.call(2012) + N.call(F['title'], N.integer(0x80), N.integer(N.VIEW))
                             + N.method(F['push'], N.symbol(N.BACK_4G[name]), owner=F['app']) + b'\x43\x05')
            self.assertEqual(code(self.F, N.BACK_4G[name]).rstrip(b'\0'),
                             screen[:-2] + N.method(0xEA, N.integer(-16 - row), owner=music) + b'\x43\x05')
        # Apple's history scripts: 1869 (as the Video's 3986), 1855 Home, 2012 the main menu's Now Playing
        self.assertEqual(struct.unpack_from('<2H', self.A[1869], 2), (2, 1))

    def test_select_methods_point_at_the_browse_code(self):
        blob, meta = N.code_4g()
        self.assertEqual(self.osos[meta['address']:meta['address'] + len(blob)], blob)
        for o, (apple, name) in N.METHODS_4G.items():
            self.assertEqual(N.u32(self.apple, o), apple)
            self.assertEqual(N.u32(self.osos, o), meta['symbols'][name])


if __name__ == '__main__':
    unittest.main()


@unittest.skipUnless(G4, 'needs a 4G firmware copy on this Mac')
class Catalog4G(unittest.TestCase):
    """The 4G's catalog order: an extension feature (its code in actions_4g.bin; the emulator runs it:
    tests/native/test_4g_native.py, Catalog4G)."""

    def test_two_of_apples_instructions_branch_to_the_code(self):
        blob, meta = N.code_4g()
        for features in ({'catalog'}, {'catalog', 'npmenu'}):
            out = X.extend(G4, features)
            self.assertEqual(X.strip(out), G4)
            self.assertTrue(X.is_current(out))
            lay = X.layout(out)
            osos = out[lay['start']:lay['start'] + lay['profile'].osos_len]
            self.assertEqual(osos[meta['address']:meta['address'] + len(blob)], blob)
            for at, name, op in ((0x4A224, 'catalog4g_albums', 0xEB), (0x79418, 'catalog4g_songs', 0xEA)):
                w = N.u32(osos, at)
                off = w & 0xFFFFFF
                off = off - (1 << 24) if off & 0x800000 else off
                self.assertEqual((w >> 24, at + 8 + 4 * off), (op, meta['symbols'][name]))
        lay = X.layout(X.extend(G4, {'npmenu'}))
        osos = X.extend(G4, {'npmenu'})[lay['start']:lay['start'] + 0x380000]
        self.assertEqual((N.u32(osos, 0x4A224), N.u32(osos, 0x79418)), (0xE3A0B006, 0xE5900A74))   # Apple's
