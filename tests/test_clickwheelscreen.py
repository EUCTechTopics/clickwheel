"""Settings > Clickwheel (scripts/clickwheelscreen.py): its rows, the version that built it, and that a newer
Clickwheel alone doesn't make an extension outdated. Needs a 5G/5.5G firmware copy on this Mac (skipped
without one, as on CI; the emulator tests in tests/native show the screen itself). No device access."""
import glob, os, struct, unittest

from helpers import ROOT, patch  # noqa: F401  (puts scripts/ on sys.path)
import extension as X
import clickwheelscreen as C


def apple_partition():
    """A 5G or 5.5G firmware copy without its extension (any switches on), or None."""
    paths = sorted(glob.glob(os.path.join(ROOT, 'firmware', '*.bin'))) + \
        sorted(glob.glob(os.path.expanduser('~/Library/Application Support/Clickwheel/iPod-5*/ipod.bin')))
    for p in paths:
        with open(p, 'rb') as f:
            buf = f.read()
        if len(buf) not in (0x4000000, 0xA000000):
            continue
        try:
            base = X.strip(buf)
            if C.lines(base, set()) is not None:
                return base
        except X.ExtensionError:
            continue
    return None


BASE = None if os.environ.get('CLICKWHEEL_QUICK_TESTS') else apple_partition()


class Order(unittest.TestCase):
    def test_rows_follow_the_apps_switches(self):
        """The rows are in the order of the app's switches (PatchID.displayOrder), the dark mode second."""
        import re
        with open(os.path.join(ROOT, 'app', 'Sources', 'Clickwheel', 'Models.swift')) as f:
            swift = f.read()
        order = re.search(r'static let displayOrder: \[PatchID\] = \[([^\]]*)\]', swift).group(1)
        order = re.findall(r'\.(\w+)', order)
        self.assertEqual([n for n in C.NAMES if n != 'dark'], order)
        self.assertEqual(list(C.NAMES).index('dark'), 1)


@unittest.skipUnless(BASE, 'needs a 5G/5.5G firmware copy on this Mac')
class ClickwheelScreen(unittest.TestCase):
    def test_version_is_the_first_row_and_read_back(self):
        rows = C.lines(BASE, {'npmenu'}, '0.14.0 (412)')
        self.assertEqual(rows[0], 'Version 0.14.0 (412)')
        self.assertIn('Now Playing menu', rows)
        self.assertEqual(C.lines(BASE, {'npmenu'})[0], rows[1])        # without a version: no such row
        out = X.extend(BASE, {'npmenu'}, '0.14.0 (412)')
        self.assertEqual(C.version_on(out), '0.14.0 (412)')
        self.assertIsNone(C.version_on(X.extend(BASE, {'npmenu'})))
        self.assertIsNone(C.version_on(BASE))
        self.assertEqual(X.strip(out), BASE)

    def test_a_newer_clickwheel_alone_does_not_make_it_outdated(self):
        for version in ('0.14.0 (412)', None):
            self.assertTrue(X.is_current(X.extend(BASE, {'npmenu'}, version)))
        # another screen (here: rows of another build) is outdated
        older = bytearray(X.extend(BASE, {'npmenu'}, '0.14.0 (412)'))
        lay = X.layout(older)
        osos, _ = X.build_osos(bytes(BASE[lay['start']:lay['start'] + lay['apple_len']]), {'npmenu'},
                               X.read_header(bytes(older[lay['start']:lay['start'] + X.OSOS_LEN]))['block_len'],
                               ['Version 0.14.0 (412)', 'Something else'])
        older[lay['start']:lay['start'] + X.OSOS_LEN] = osos
        struct_sum = X.osos_sum(older, lay['start'], X.OSOS_LEN)
        older[X.ENTRY + 28:X.ENTRY + 32] = struct_sum.to_bytes(4, 'little')
        self.assertFalse(X.is_current(bytes(older)))

    def test_only_versions_are_accepted(self):
        for bad in ('', 'a"b', 'x' * 40, '0.14\n'):
            with self.assertRaises(X.ExtensionError):
                X.extend(BASE, {'npmenu'}, bad)

    def test_no_screen_for_firmware_patch_py_cannot_build_for(self):
        broken = bytearray(BASE)
        lay = X.layout(BASE)
        at = lay['start'] + 0x4B1404               # (the English "Genres" string the Labels rename checks)
        broken[at:at + 6] = b'Xxxxxx'
        self.assertIsNone(C.lines(bytes(broken), {'npmenu'}))


def g4_partition():
    """A 4G 3.1.1 firmware copy without its extension, or None."""
    for p in sorted(glob.glob(os.path.expanduser('~/Library/Application Support/Clickwheel/*/ipod.bin'))):
        with open(p, 'rb') as f:
            buf = f.read()
        if len(buf) != 0x2000000:
            continue
        try:
            base = X.strip(buf)
            if X.layout(base)['profile'].name == '4g' and C.lines(base, set()) is not None:
                return base
        except X.ExtensionError:
            continue
    return None


G4 = None if os.environ.get('CLICKWHEEL_QUICK_TESTS') else g4_partition()


@unittest.skipUnless(G4, 'needs a 4G firmware copy on this Mac')
class ClickwheelScreen4G(unittest.TestCase):
    """On the 4G the screen's scripts are Apple's own Settings scripts (2138 opens Settings, 2139 is its
    screen) with the title, the screen and the view swapped: the emulator only runs the Video's firmware."""

    def built(self):
        out = X.extend(G4, {'exp-layout'}, '0.14.0 (412)')
        lay = X.layout(out)
        osos = out[lay['start']:lay['start'] + lay['profile'].osos_len]
        N = C._load('nowplaying', 'nowplaying.py')
        return osos, N, N.script_functions(X.resource(osos, 'TCmd', 0x2380))

    def code(self, functions, atom):
        r = functions[atom]
        return r[10:10 + struct.unpack_from('<H', r, 8)[0]]

    def test_scripts_are_apples_settings_scripts(self):
        osos, N, F = self.built()
        s_open, s_screen, s_nothing = C.FIRMWARE['4g']['scripts']
        apple_open, ours = self.code(F, 2138), self.code(F, s_open)
        title_at = len(N.symbol(0x76B) + b'\x39' + N.integer(0x80))
        self.assertEqual(apple_open[title_at:title_at + 3], N.op(0x3C, 0xE9))   # Apple's title: a constant
        self.assertEqual(ours[title_at:title_at + 3], N.integer(C.S_TITLE))
        self.assertEqual(ours[:title_at] + ours[title_at + 3:],
                         (apple_open[:title_at] + apple_open[title_at + 3:]).replace(N.symbol(2139), N.symbol(s_screen)))
        self.assertEqual(self.code(F, s_screen), self.code(F, 2139).replace(N.integer(0x278E), N.integer(C.VIEW)))
        self.assertEqual(self.code(F, s_nothing)[:2], b'\x43\x05')

    def test_settings_row_and_screen(self):
        osos, N, F = self.built()
        apple = N.records(X.resource(X.strip(X.extend(G4, {'exp-layout'}))[0x4600:0x4600 + 0x356F14], 'Menu', 0x278D))
        rows = N.records(X.resource(osos, 'Menu', 0x278D))
        self.assertEqual(rows[:1] + rows[2:], apple)
        new = rows[1]
        self.assertEqual(struct.unpack_from('<I', new, 12)[0], C.FIRMWARE['4g']['scripts'][0] * 4 + 2)
        self.assertEqual(struct.unpack_from('<HH', new, 20), (C.S_TITLE, 0))
        self.assertEqual(new[24:32], apple[0][24:32])                     # About's arrow
        text = N.records(X.resource(osos, 'Menu', C.MENU))
        self.assertEqual(len(text), len(C.lines(G4, {'exp-layout'}, '0.14.0 (412)')))
        for r in text:
            self.assertEqual(struct.unpack_from('<II', r, 24), (0, 0x5001))   # as Apple's leaf rows
        strings = [X.resource(osos, 'Str ', C.S_ROWS + i).rstrip(b'\0').decode() for i in range(len(text))]
        self.assertEqual(strings[0], 'Version 0.14.0 (412)')
        view = N.records(X.resource(osos, 'View', C.VIEW))
        self.assertEqual(struct.unpack_from('<I', view[0], 0x5C)[0], C.LIST)
        root = N.records(X.resource(osos, 'View', 0x250D))
        self.assertIn(C.VIEW, [struct.unpack_from('<I', r, 12)[0] for r in root])


if __name__ == '__main__':
    unittest.main()
