"""write_sectors.apply() against a plain file standing in for the iPod's firmware partition."""
import io, os, tempfile, unittest
from contextlib import redirect_stdout

from helpers import write_sectors

SIZE = 64 * 1024


class WriteSectors(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dev = os.path.join(self.tmp.name, 'device')
        self.a = bytes(range(256)) * (SIZE // 256)
        b = bytearray(self.a)
        b[600] ^= 1                    # sector 0x200
        b[5000] ^= 1                   # sector 0x1200
        self.b = bytes(b)

    def tearDown(self):
        self.tmp.cleanup()

    def device(self, data):
        with open(self.dev, 'wb') as f:
            f.write(data)
        return os.open(self.dev, os.O_RDWR)

    def apply(self, data, a, b, limit=SIZE, sec=512):
        fd = self.device(data)
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                write_sectors.apply(fd, a, b, limit, 'FROM', 'TO', sec)
            code = 0
        except SystemExit as e:
            code = e.code
        finally:
            os.close(fd)
        with open(self.dev, 'rb') as f:
            return code, out.getvalue(), f.read()

    def test_writes_only_differing_sectors(self):
        code, out, after = self.apply(self.a, self.a, self.b)
        self.assertEqual(code, 0, code)
        self.assertEqual(after, self.b)
        self.assertIn('2 sector(s) differ', out)
        self.assertIn('readback', out)

    def test_finishes_an_interrupted_write(self):
        half = bytearray(self.a)
        half[512:1024] = self.b[512:1024]          # first sector already written
        code, out, after = self.apply(bytes(half), self.a, self.b)
        self.assertEqual(code, 0, code)
        self.assertEqual(after, self.b)
        self.assertIn('(already done)', out)

    def test_refuses_a_device_that_is_neither_image(self):
        other = bytearray(self.a)
        other[30000] ^= 0xFF                        # a sector the images agree on
        code, out, after = self.apply(bytes(other), self.a, self.b)
        self.assertIn('ABORT', str(code))
        self.assertEqual(after, bytes(other), 'nothing may be written')
        other = bytearray(self.a)
        other[600] ^= 0x80                          # a differing sector holding neither version
        code, out, after = self.apply(bytes(other), self.a, self.b)
        self.assertIn('ABORT', str(code))
        self.assertEqual(after, bytes(other))

    def test_refuses_changes_beyond_the_limit(self):
        code, out, after = self.apply(self.a, self.a, self.b, limit=4096)
        self.assertIn('beyond', str(code))
        self.assertEqual(after, self.a)

    def test_refuses_identical_images(self):
        code, out, after = self.apply(self.a, self.a, self.a)
        self.assertIn('identical', str(code))

    def test_2048_byte_sectors(self):
        code, out, after = self.apply(self.a, self.a, self.b, sec=2048)
        self.assertEqual(code, 0, code)
        self.assertEqual(after, self.b)
        self.assertIn('2 sector(s) differ', out)    # 600 -> 0x0, 5000 -> 0x1000


if __name__ == '__main__':
    unittest.main()
