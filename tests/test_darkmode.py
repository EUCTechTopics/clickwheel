"""The dark mode tables (scripts/darkmode.py): well formed, and on a real iPod Video dump (where there
is one on this Mac) the edits match Apple's 1.3 bytes and touch only layout and font resources."""
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # (also when run on its own)
from helpers import ROOT, SCRIPTS  # noqa: F401  (puts scripts/ on sys.path)
import darkmode

GRADIENT_END = darkmode.APPLE_GRADIENT[4:]
BACKUP_55G = os.path.join(ROOT, 'firmware', 'ipod55g_fw_backup.bin')


def spans(edits):
    return sorted((o, o + len(old)) for o, old, new in edits)


class Tables(unittest.TestCase):
    def test_well_formed(self):
        self.assertEqual(len(darkmode.TEXT_FLAGS), len(darkmode.TEXT_FLAGS_APPLE))
        for name, xs in (('GRADIENT', darkmode.GRADIENT), ('TEXT_FLAGS', darkmode.TEXT_FLAGS),
                         ('WORDS', [o for o, _, _ in darkmode.WORDS])):
            self.assertEqual(xs, sorted(set(xs)), f'{name} is sorted and has no repeats')
            self.assertTrue(all(o % 4 == 0 for o in xs), f'{name}: word aligned')
        self.assertNotIn(0x0C, darkmode.TEXT_FLAGS_APPLE)
        for o, old, new in darkmode.WORDS:
            self.assertEqual(len(bytes.fromhex(old)), 4)
            self.assertEqual(len(bytes.fromhex(new)), 4)
            self.assertNotEqual(old, new)

    def test_every_accent_builds_edits_that_do_not_overlap(self):
        for accent, colours in darkmode.ACCENTS.items():
            self.assertEqual(len(colours), 8)
            self.assertNotEqual(colours, darkmode.APPLE_GRADIENT)
            for start in (0x4600, 0x5000):
                e = darkmode.edits(accent, start)
                s = spans(e)
                for (a, b), (c, d) in zip(s, s[1:]):
                    self.assertLessEqual(b, c, f'{accent}: overlap at {a:#x}')
                for o, old, new in e:
                    self.assertEqual(len(old), len(new))
                    self.assertNotEqual(old, new)


class Pictures(unittest.TestCase):
    def test_background_is_a_4bit_full_screen_picture(self):
        (k, p), = darkmode.background().items()
        self.assertEqual(k, darkmode.BACKGROUND_ID)
        fmt, row, bpp, _, _, h, w, n = struct.unpack_from('<IHHIIIII', p)
        self.assertEqual((fmt, bpp, w, h, row, n, len(p)), (4, 4, 320, 240, 160, 38400, 28 + 38400))

    def test_recolour_keeps_the_picture_shape(self):
        w, h = 7, 3
        pixels = b''.join(struct.pack('<H', (x * 9 + y * 4) & 0xFFFF) for y in range(h) for x in range(w))
        pic = struct.pack('<IHHIIIII', 0x565, 2 * w, 16, 0, 0, h, w, len(pixels)) + pixels
        for mode in ('dark', 'accent'):
            out = darkmode.recolour(pic, mode)
            self.assertEqual(len(out), len(pic))
            self.assertEqual(out[:28], pic[:28])
        with self.assertRaises(ValueError):
            darkmode.recolour(struct.pack('<I', 4) + pic[4:], 'dark')


@unittest.skipUnless(os.path.exists(BACKUP_55G), 'no 5.5G firmware dump on this Mac')
class OnApple13(unittest.TestCase):
    def setUp(self):
        with open(BACKUP_55G, 'rb') as f:
            self.buf = f.read()
        self.osos = self.buf[0x5000:0x5000 + 0x736000]

    def test_accent_is_read_back(self):
        self.assertIsNone(darkmode.accent_on(self.buf, 0x5000))           # Apple's blue is no accent
        for accent in darkmode.ACCENTS:
            buf = bytearray(self.buf)
            for o, old, new in darkmode.edits(accent, 0x5000):
                buf[o:o + len(new)] = new
            self.assertEqual(darkmode.accent_on(buf, 0x5000), accent)

    def test_old_bytes_are_apples(self):
        for o, old, new in darkmode.edits('blue', 0x5000):
            self.assertEqual(self.buf[o:o + len(old)], old, f'{o:#x}')
        for o in darkmode.GRADIENT:
            self.assertEqual(self.osos[o + 4:o + 8], GRADIENT_END)

    def test_only_layout_and_font_resources(self):
        # main resource block at osos 0x331DA0: every edit lies inside a View or Type payload
        root = 0x331DA0
        z, _, n = struct.unpack_from('<III', self.osos, root)
        self.assertEqual((z, n), (3, 8))
        secs = [struct.unpack_from('<4sIII', self.osos, root + 12 + 16 * k) for k in range(n)]
        data = root + 12 + 16 * n + 12 * sum(s[1] for s in secs)
        ranges = []
        for t, count, _, start in secs:
            if t[::-1] in (b'View', b'Type'):
                for x in range(count):
                    _, _, off, size = struct.unpack_from('<hHII', self.osos, root + start + 12 * x)
                    ranges.append((data + off, data + off + size))
        ranges.sort()
        import bisect
        starts = [a for a, _ in ranges]
        for o, old, new in darkmode.edits('blue', 0):
            i = bisect.bisect_right(starts, o) - 1
            self.assertTrue(i >= 0 and ranges[i][0] <= o and o + len(old) <= ranges[i][1], f'{o:#x}')


if __name__ == '__main__':
    unittest.main()
