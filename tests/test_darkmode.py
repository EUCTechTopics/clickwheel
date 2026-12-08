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


APP = os.path.expanduser('~/Library/Application Support/Clickwheel')
VIDEO_SIZES = {67_108_864: ('5g', 0x4600, 0x735A00), 167_772_160: ('55g', 0x5000, 0x736000)}


def video_copy(model):
    """A copy of an iPod Video's firmware partition on this Mac (firmware/ or the app's), or None."""
    import functools, glob, subprocess
    @functools.lru_cache(None)
    def fits(p):        # (the nano's partition is 64 MiB too: ask patch.py)
        r = subprocess.run([sys.executable, '-I', '-B', os.path.join(SCRIPTS, 'patch.py'), '--model', model,
                            '-i', p, '--check'], capture_output=True, text=True)
        return r.returncode == 0
    for p in sorted(glob.glob(os.path.join(ROOT, 'firmware', '*.bin'))) + sorted(glob.glob(os.path.join(APP, '*', 'ipod.bin'))):
        if os.path.exists(p + '.sha256') and VIDEO_SIZES.get(os.path.getsize(p), ('',))[0] == model and fits(p):
            return p
    return None


@unittest.skipUnless(video_copy('5g') and video_copy('55g'), 'needs a 5G and a 5.5G firmware copy on this Mac')
class SameOnBothModels(unittest.TestCase):
    """The 5G and 5.5G run the same 1.3 firmware: the dark mode (layouts and extension) must come out
    byte for byte the same on both, so the 5.5G's device tests hold for the 5G."""

    def test_5g_build_equals_55g_build(self):
        import json, subprocess, tempfile
        opts = ['--exact', '--npmenu', 'album,artist,composer,label,shuffle,repeat,sleep,otg',
                '--experiment', 'exp-dark', '--experiment', 'exp-darkbg', '--dark-accent', 'purple']
        out = {}
        with tempfile.TemporaryDirectory() as tmp:
            for model in ('5g', '55g'):
                dst = os.path.join(tmp, model + '.bin')
                r = subprocess.run([sys.executable, '-I', '-B', os.path.join(SCRIPTS, 'patch.py'), '--model', model,
                                    '-i', video_copy(model), '-o', dst, '--json'] + opts, capture_output=True, text=True)
                self.assertTrue(json.loads(r.stdout.strip().splitlines()[-1]).get('ok'), r.stdout[-500:] + r.stderr)
                with open(dst, 'rb') as f:
                    buf = f.read()
                _, start, apple_len = VIDEO_SIZES[len(buf)]
                osos = bytearray(buf[start:start + 0x776000])
                # the extension header's own words that differ by model: Apple's length, the moved block
                self.assertEqual(struct.unpack_from('<I', osos, 0x73600C)[0], apple_len)
                osos[0x73600C:0x736010] = bytes(4)
                osos[0x736014:0x736018] = bytes(4)
                out[model] = bytes(osos)
        self.assertEqual(out['5g'], out['55g'])


if __name__ == '__main__':
    unittest.main()
