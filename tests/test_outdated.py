"""A patch with an earlier version ('earlier' in MODELS): the iPod reads 'outdated', and a build updates it."""
import os, tempfile, unittest

from helpers import fix_checksum, patch, read, run, synth, without_picture_patches, write


class Outdated(unittest.TestCase):
    def test_earlier_version_is_outdated_then_updated(self):
        with without_picture_patches(), tempfile.TemporaryDirectory() as d:
            for model in ('5g', '55g'):
                p = patch.MODELS[model]['patches']['catalog']
                buf = bytearray(synth(model))
                for o, old, new in p['earlier'][0]:          # only the first version on the "iPod"
                    buf[o:o + len(new)] = new
                fix_checksum(buf, model)
                src = write(os.path.join(d, f'{model}.bin'), bytes(buf))
                code, rep = run('--model', model, '-i', src, '--check', '--json')
                self.assertEqual(code, 0, rep)
                self.assertTrue(rep['patchable'])
                self.assertEqual(rep['patches']['catalog']['state'], 'outdated')
                out = os.path.join(d, f'{model}-new.bin')
                code, rep = run('--model', model, '-i', src, '-o', out, '--exact', '--catalog', '--json')
                self.assertEqual(code, 0, rep)
                self.assertEqual(rep['result_states']['catalog'], 'applied')
                built = read(out)
                for o, old, new in p['edits']:
                    self.assertEqual(built[o:o + len(new)], new)
                off = os.path.join(d, f'{model}-off.bin')
                code, rep = run('--model', model, '-i', src, '-o', off, '--exact', '--json')
                self.assertEqual(code, 0, rep)
                self.assertEqual(read(off), bytes(synth(model)), 'removing an outdated patch gives the original back')


class Replaces(unittest.TestCase):
    def test_albums_replaces_composers(self):
        with without_picture_patches(), tempfile.TemporaryDirectory() as d:
            for model in ('5g', '55g'):
                comp = write(os.path.join(d, f'{model}-c.bin'), bytes(synth(model, applied=['composers'])))
                code, rep = run('--model', model, '-i', comp, '--check', '--json')
                self.assertEqual(code, 0, rep)
                self.assertEqual((rep['patches']['composers']['state'], rep['patches']['albums']['state']), ('applied', 'original'))
                alb = os.path.join(d, f'{model}-a.bin')
                code, rep = run('--model', model, '-i', comp, '-o', alb, '--exact', '--albums', '--json')
                self.assertEqual(code, 0, rep)
                self.assertEqual((rep['result_states']['composers'], rep['result_states']['albums']), ('original', 'applied'))
                back = os.path.join(d, f'{model}-back.bin')
                code, rep = run('--model', model, '-i', alb, '-o', back, '--exact', '--composers', '--json')
                self.assertEqual(code, 0, rep)
                self.assertEqual(read(back), read(comp), 'albums, then composers again: the same firmware')
                code, rep = run('--model', model, '-i', comp, '--plan', '--exact', '--albums', '--composers', '--json')
                self.assertNotEqual(code, 0, 'both at once must be refused')

if __name__ == '__main__':
    unittest.main()
