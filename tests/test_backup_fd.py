"""backup_fd.py's verified read (read_verified), on a temporary file instead of an iPod: two reads, or one
when the first equals the verified copy already there. No device access."""
import hashlib, io, os, tempfile, unittest
from contextlib import redirect_stdout
from unittest import mock

from helpers import write_sectors  # noqa: F401  (puts scripts/ on sys.path)
import backup_fd

SIZE = 3 * backup_fd.CHUNK + 512


class VerifiedRead(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = os.path.join(self.tmp.name, 'ipod.bin')
        self.device(b'A')

    def device(self, fill):
        """The 'partition' the read gets: a file of SIZE bytes."""
        path = os.path.join(self.tmp.name, 'device')
        self.data = os.urandom(SIZE // 2) + fill * (SIZE - SIZE // 2)
        with open(path, 'wb') as f:
            f.write(self.data)
        self.path = path

    def read(self):
        log = io.StringIO()
        fd = os.open(self.path, os.O_RDONLY)
        try:
            with redirect_stdout(log):
                backup_fd.read_verified('disk9s2', SIZE, self.out, 'OK: read verified', replace=True, fd=fd)
        finally:
            os.close(fd)
        return log.getvalue()

    def saved(self):
        with open(self.out, 'rb') as f:
            data = f.read()
        with open(self.out + '.sha256') as f:
            said = f.read().split()[0]
        self.assertEqual(said, hashlib.sha256(data).hexdigest())
        return data

    def test_first_read_reads_twice(self):
        log = self.read()
        self.assertIn('second time', log)
        self.assertIn('OK: read verified', log)
        self.assertEqual(self.saved(), self.data)

    def test_same_as_the_verified_copy_reads_once(self):
        self.read()
        log = self.read()
        self.assertNotIn('second time', log)
        self.assertIn('Same as the last verified copy', log)
        self.assertIn('OK: read verified', log)
        self.assertEqual(self.saved(), self.data)

    def test_changed_ipod_reads_twice(self):
        self.read()
        self.device(b'B')
        log = self.read()
        self.assertIn('second time', log)
        self.assertEqual(self.saved(), self.data)

    def test_copy_without_its_sha256_or_with_other_content_reads_twice(self):
        self.read()
        os.unlink(self.out + '.sha256')
        self.assertIn('second time', self.read())
        # the copy changed on the Mac after it was verified (its .sha256 no longer matches it)
        os.chmod(self.out, 0o644)
        with open(self.out, 'r+b') as f:
            f.write(b'\xff')
        self.assertIn('second time', self.read())
        self.assertEqual(self.saved(), self.data)

    def test_reads_that_differ_are_refused(self):
        real = os.pread
        calls = []

        def flaky(fd, n, off):
            calls.append(off)
            b = real(fd, n, off)
            return b if calls.count(0) < 2 or off else bytes([b[0] ^ 0xFF]) + b[1:]     # the second pass differs
        with mock.patch('os.pread', flaky), self.assertRaises(SystemExit):
            self.read()
        self.assertFalse(os.path.exists(self.out))
        self.assertFalse(os.path.exists(self.out + '.partial'))


if __name__ == '__main__':
    unittest.main()
