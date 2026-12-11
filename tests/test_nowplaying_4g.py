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
                         + N.method(F['register'], N.integer(3), N.integer(0x6F), N.symbol(F['swallow_release']), owner=app)
                         + b'\x43\x05')
        self.assertEqual(code(self.F, N.SCREEN_4G).rstrip(b'\0'),
                         N.call(F['menu_keys']) + N.call(F['after_push'])
                         + N.method(F['set_background'], N.integer(F['background']), owner=F['renderer'])
                         + N.call(F['show_view'], N.integer(N.VIEW)) + b'\x43\x05')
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
        self.assertEqual(len(rows), 3)
        for new, apple in zip(rows, (settings[2], settings[3], sleep[0])):
            want = bytearray(apple)
            struct.pack_into('<I', want, 4, 0x22)               # shown always: no visibility condition
            struct.pack_into('<H', want, 22, 0)
            self.assertEqual(new, bytes(want))
        hidden = X.extend(G4, {'npmenu', 'np-hide-repeat'})
        lay = X.layout(hidden)
        o = hidden[lay['start']:lay['start'] + lay['profile'].osos_len]
        self.assertEqual([N.u32(r, 24) for r in N.records(X.resource(o, 'Menu', N.MENU))], [0x27B5, 0x27D9])

    def test_screen_and_title(self):
        view = N.records(X.resource(self.osos, 'View', N.VIEW))
        self.assertEqual(N.u32(view[0], 0x5C), N.LIST)
        self.assertEqual(N.u32(X.resource(self.osos, 'View', N.LIST), 16), N.MENU)
        self.assertIn(N.VIEW, [N.u32(r, 12) for r in N.records(X.resource(self.osos, 'View', 0x250D))])
        self.assertEqual(X.resource(self.osos, 'Str ', N.VIEW), b'Now Playing\0')

    def test_only_apples_rows(self):
        with self.assertRaises(X.ExtensionError):
            X.extend(G4, {'npmenu', 'np-hide-album'})
        with self.assertRaises(X.ExtensionError):
            X.extend(G4, {'npmenu', 'np-hide-shuffle', 'np-hide-repeat', 'np-hide-sleep'})


if __name__ == '__main__':
    unittest.main()
