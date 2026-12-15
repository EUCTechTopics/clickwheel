"""Albums -> Releases (extension feature 'releases'): the English "Albums" Str entries point at longer copies in
the extension, on Apple's firmware copies on this Mac (iPod Video and 4G; skipped without them). No device
access."""
import os, subprocess, sys, tempfile, unittest

from helpers import ROOT  # noqa: F401  (puts scripts/ on sys.path)
import extension as X
import nowplaying as N
from test_clickwheelscreen import BASE, G4


def osos(out):
    lay = X.layout(out)
    return out[lay['start']:lay['start'] + lay['profile'].osos_len]


class Releases(unittest.TestCase):
    def check(self, base, table):
        for features in ({'releases'}, {'releases', 'npmenu'}):
            out = X.extend(base, features)
            self.assertEqual(X.verify(out), features)
            self.assertEqual(X.strip(out), base)                       # Apple's bytes stay as they were
            o = osos(out)
            for k, apple in X._RELEASES[table].items():
                self.assertEqual(X.resource(o, 'Str ', k), apple.replace(b'Albums', b'Releases'))
            lay = X.layout(base)
            apple = base[lay['start']:lay['start'] + lay['apple_len']]
            for k, text in X._RELEASES[table].items():               # Apple's text, each once
                self.assertEqual(X.resource(apple, 'Str ', k), text)
            if 'npmenu' in features:
                self.assertEqual(X.resource(o, 'Str ', N.S_ALBUM), b'Browse Release\0')
            # without it: Apple's strings
            plain = osos(X.extend(base, {'npmenu'}))
            self.assertEqual(X.resource(plain, 'Str ', N.S_ALBUM), b'Browse Album\0')
            for k, text in X._RELEASES[table].items():
                self.assertEqual(X.resource(plain, 'Str ', k), text)

    @unittest.skipUnless(G4, 'needs a 4G firmware copy on this Mac')
    def test_4g(self):
        self.check(G4, '4g')

    @unittest.skipUnless(BASE, 'needs an iPod Video firmware copy on this Mac')
    def test_video(self):
        self.check(BASE, 'video')
        out = osos(X.extend(BASE, {'releases', 'npmenu'}))
        self.assertEqual(X.resource(out, 'Str ', N.S_ALBUM_TITLE), b'Release Songs\0')

    @unittest.skipUnless(G4, 'needs a 4G firmware copy on this Mac')
    def test_other_text_is_refused(self):
        lay = X.layout(G4)
        apple = bytearray(G4)
        start = lay['start']
        # one of the strings changed (e.g. another firmware build): refused, nothing built
        o, s = [(o, s) for k, o, s in X.resource_dirs(apple[start:start + lay['apple_len']])['Str '][2] if k == 0x3315][0]
        apple[start + o] ^= 0x20
        with self.assertRaises(X.ExtensionError):
            X.build_osos(bytes(apple[start:start + lay['apple_len']]), {'releases'})

    @unittest.skipUnless(G4, 'needs a 4G firmware copy on this Mac')
    def test_patch_py(self):
        with tempfile.TemporaryDirectory() as d:
            src, out = os.path.join(d, 'in.bin'), os.path.join(d, 'out.bin')
            with open(src, 'wb') as f:
                f.write(G4)
            run = lambda *a: subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'patch.py'), *a],
                                            capture_output=True, text=True)
            r = run('-i', src, '-o', out, '--releases', '--built-by', 'test', '--json')
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            r = run('-i', out, '--check', '--json')
            self.assertIn('"releases": {"state": "applied"', r.stdout)
            with open(out, 'rb') as f:
                built = f.read()
            self.assertEqual(X.strip(built), G4)          # only the extension: Apple's bytes as on the input
            self.assertEqual(X.verify(built), {'releases'})


if __name__ == '__main__':
    unittest.main()
