"""BMP reading/writing and the picture helpers in patch.py (no firmware needed)."""
import os, struct, tempfile, unittest

from helpers import bmp, patch


def rgb565(r, g, b):
    return (r * 31 // 255) << 11 | (g * 63 // 255) << 5 | b * 31 // 255


class Pictures(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def path(self, name):
        return os.path.join(self.tmp.name, name)

    def px(self, data, x, y, w):
        return struct.unpack_from('<H', data, (y * w + x) * 2)[0]

    def test_24_and_32_bit_bottom_up_and_top_down(self):
        colour = lambda x, y: (255, 0, 0) if (x, y) == (0, 0) else (0, 0, 255) if (x, y) == (61, 77) else (10, 200, 30)
        for bpp in (24, 32):
            for top_down in (False, True):
                with self.subTest(bpp=bpp, top_down=top_down):
                    p = bmp(self.path(f'{bpp}{top_down}.bmp'), 62, 78, bpp=bpp, top_down=top_down, pixel=colour)
                    d = patch.read_bmp(p, 62, 78)
                    self.assertEqual(len(d), 62 * 78 * 2)
                    self.assertEqual(self.px(d, 0, 0, 62), 0xF800)            # red, top left
                    self.assertEqual(self.px(d, 61, 77, 62), 0x001F)          # blue, bottom right
                    self.assertEqual(self.px(d, 5, 5, 62), rgb565(10, 200, 30))

    def test_16_bit_rgb555(self):
        p = bmp(self.path('16.bmp'), 100, 100, bpp=16, pixel=lambda x, y: (255, 255, 255) if x == 0 else (0, 0, 0))
        d = patch.read_bmp(p, 100, 100)
        self.assertEqual(self.px(d, 0, 0, 100), 0xFFFF)
        self.assertEqual(self.px(d, 1, 0, 100), 0x0000)

    def test_wrong_size_is_refused(self):
        p = bmp(self.path('small.bmp'), 50, 50)
        with self.assertRaises(SystemExit) as e:
            patch.read_bmp(p, 100, 100)
        self.assertIn('exactly 100x100', str(e.exception.code))

    def test_not_a_bmp_is_refused(self):
        with open(self.path('x.bmp'), 'wb') as f:
            f.write(b'PNG' + bytes(100))
        with self.assertRaises(SystemExit):
            patch.read_bmp(self.path('x.bmp'), 100, 100)

    def test_write_then_read_round_trip(self):
        # read_bmp rounds down like iPodWizard (so builds match its dumps byte for byte), so a
        # picture saved by write_bmp (the app's preview) comes back at most 1 step off per channel.
        src = patch.read_bmp(bmp(self.path('a.bmp'), 78, 100), 78, 100)
        patch.write_bmp(self.path('b.bmp'), src, 78, 100, 156)
        back = patch.read_bmp(self.path('b.bmp'), 78, 100)
        self.assertEqual(len(back), len(src))
        for i in range(0, len(src), 2):
            a, b = struct.unpack_from('<H', src, i)[0], struct.unpack_from('<H', back, i)[0]
            for shift, mask in ((11, 0x1F), (5, 0x3F), (0, 0x1F)):
                self.assertLessEqual(abs((a >> shift & mask) - (b >> shift & mask)), 1, f'pixel {i // 2}')

    def test_flip_and_mirror(self):
        rows = bytes(range(12))                              # 3 rows of 2 pixels (4 bytes each)
        self.assertEqual(patch.flip_rows(rows, 4, 3), bytes([8, 9, 10, 11, 4, 5, 6, 7, 0, 1, 2, 3]))
        self.assertEqual(patch.flip_rows(patch.flip_rows(rows, 4, 3), 4, 3), rows)
        self.assertEqual(patch.mirror_rows(rows, 4, 3, 2), bytes([2, 3, 0, 1, 6, 7, 4, 5, 10, 11, 8, 9]))

    def test_rc4_known_answer(self):
        # RFC 6229-style vector: key "Key" -> keystream eb 9f 77 81 b7 34 ca 72 a7 19
        self.assertEqual(patch.rc4(b'Key', 10).hex(), 'eb9f7781b734ca72a719')


if __name__ == '__main__':
    unittest.main()
