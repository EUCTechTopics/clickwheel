"""Settings > Clickwheel (scripts/clickwheelscreen.py): its rows, the version that built it, and that a newer
Clickwheel alone doesn't make an extension outdated. Needs a 5G/5.5G firmware copy on this Mac (skipped
without one, as on CI; the emulator tests in tests/native show the screen itself). No device access."""
import glob, os, unittest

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


if __name__ == '__main__':
    unittest.main()
