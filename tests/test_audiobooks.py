"""patch.py --audiobooks (iPod 1st generation): the English Audiobooks menus get a name, on synthetic firmware."""
import os, tempfile, unittest

from helpers import patch, read, run, synth, without_picture_patches, write

EDITS = patch.MODELS['1g']['patches']['audiobooks']['edits']


class Audiobooks(unittest.TestCase):
    def build(self, d, *args):
        src = write(os.path.join(d, 'in.bin'), bytes(synth('1g')))
        out = os.path.join(d, 'out.bin')
        code, rep = run('--model', '1g', '-i', src, '-o', out, *args, '--json')
        return code, rep, out

    def test_default_and_own_name(self):
        with without_picture_patches(), tempfile.TemporaryDirectory() as d:
            for args, name in ((('--audiobooks',), b'Mixies'), (('--audiobooks', 'DJ Sets'), b'DJ Sets')):
                with self.subTest(name=name):
                    code, rep, out = self.build(d, *args)
                    self.assertEqual(code, 0, rep)
                    b = read(out)
                    for off, old, _ in EDITS:
                        self.assertEqual(b[off:off + len(old)], name.ljust(len(old), b'\0'))
                    states = patch.all_states(b, patch.MODELS['1g']['patches'])
                    self.assertEqual(states['audiobooks'], 'applied')
                    os.remove(out)

    def test_too_long_is_refused(self):
        with without_picture_patches(), tempfile.TemporaryDirectory() as d:
            code, rep, out = self.build(d, '--audiobooks', 'Eleven Char')
            self.assertNotEqual(code, 0)
            self.assertFalse(os.path.exists(out))


if __name__ == '__main__':
    unittest.main()
