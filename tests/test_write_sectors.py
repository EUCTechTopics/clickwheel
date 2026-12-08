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

    def test_io_error_while_writing_is_a_partial_write(self):
        # an I/O error (e.g. the cable) after the first sector: reported as WRITE FAILED, never a traceback
        from unittest import mock
        real, calls = os.pwrite, []

        def failing(fd, data, off):
            calls.append(off)
            if len(calls) > 1:
                raise OSError(5, 'Input/output error')
            return real(fd, data, off)
        with mock.patch.object(write_sectors.os, 'pwrite', failing):
            code, out, after = self.apply(self.a, self.a, self.b)
        self.assertIn('WRITE FAILED at 0x1200 (Input/output error)', str(code))
        self.assertIn(' to write:', out)              # (what the app looks for: the target is kept)
        self.assertEqual(after[512:1024], self.b[512:1024])
        # the next run finishes it
        code, out, after = self.apply(after, self.a, self.b)
        self.assertEqual(code, 0, code)
        self.assertEqual(after, self.b)

    def test_read_errors_before_and_after_writing(self):
        from unittest import mock
        real = os.pread
        state = {'writes': 0}
        real_write = os.pwrite

        def counting_write(fd, data, off):
            state['writes'] += 1
            return real_write(fd, data, off)

        def failing_read(fd, n, off):
            if state['writes'] or state.get('before'):
                raise OSError(5, 'Input/output error')
            return real(fd, n, off)
        with mock.patch.object(write_sectors.os, 'pwrite', counting_write), \
                mock.patch.object(write_sectors.os, 'pread', failing_read):
            code, out, after = self.apply(self.a, self.a, self.b)
            self.assertIn('READBACK FAILED at 0x0 (Input/output error)', str(code))
            self.assertEqual(after, self.b)
            state.update(writes=0, before=True)
            code, out, after = self.apply(self.a, self.a, self.b)
            self.assertIn('ABORT: Input/output error at 0x0; nothing written', str(code))
            self.assertEqual((after, state['writes']), (self.a, 0))

    def test_flushes_the_drive_cache_before_reading_back(self):
        from unittest import mock
        code, out, after = self.apply(self.a, self.a, self.b)
        if hasattr(write_sectors.fcntl, 'F_FULLFSYNC'):                   # (macOS; a plain file supports it)
            self.assertIn('flushed to the iPod (F_FULLFSYNC)', out)
        self.assertLess(out.index('flushed'), out.index('readback'))
        # without F_FULLFSYNC in Python (Linux): the disk ioctl, else fsync alone
        with mock.patch.object(write_sectors, 'fcntl', mock.Mock(spec=['ioctl'], ioctl=mock.Mock(side_effect=OSError(25, 'x')))):
            code, out, after = self.apply(self.a, self.a, self.b)
        self.assertEqual((code, after), (0, self.b))
        self.assertIn('flushed to the iPod (fsync)', out)
        # a device without it: the disk ioctl, else fsync alone
        unsupported = OSError(25, 'Inappropriate ioctl for device')
        with mock.patch.object(write_sectors.fcntl, 'fcntl', side_effect=unsupported), \
                mock.patch.object(write_sectors.fcntl, 'ioctl', side_effect=unsupported):
            code, out, after = self.apply(self.a, self.a, self.b)
        self.assertEqual((code, after), (0, self.b))
        self.assertIn('flushed to the iPod (fsync)', out)
        # an I/O error while flushing: the data may not be on the iPod
        eio = OSError(5, 'Input/output error')
        with mock.patch.object(write_sectors.fcntl, 'fcntl', side_effect=eio), \
                mock.patch.object(write_sectors.fcntl, 'ioctl', side_effect=eio):
            code, out, after = self.apply(self.a, self.a, self.b)
        self.assertIn('WRITE FAILED', str(code))
        self.assertIn('Input/output error', str(code))

    def test_2048_byte_sectors(self):
        code, out, after = self.apply(self.a, self.a, self.b, sec=2048)
        self.assertEqual(code, 0, code)
        self.assertEqual(after, self.b)
        self.assertIn('2 sector(s) differ', out)    # 600 -> 0x0, 5000 -> 0x1000


if __name__ == '__main__':
    unittest.main()
