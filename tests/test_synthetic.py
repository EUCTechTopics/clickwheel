"""patch.py on synthetic firmware (no Apple code): every model's byte patches, end to end."""
import hashlib, os, struct, tempfile, unittest

from helpers import byte_patches, fix_checksum, patch, read, run, synth, without_picture_patches, write

MODELS = sorted(patch.MODELS)


class Synthetic(unittest.TestCase):
    def setUp(self):
        self.ctx = without_picture_patches()
        self.ctx.__enter__()
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()
        self.ctx.__exit__(None, None, None)

    def path(self, name):
        return os.path.join(self.dir, name)

    def test_check_reports_original_then_applied(self):
        for model in MODELS:
            with self.subTest(model=model):
                src = write(self.path(f'{model}.bin'), synth(model))
                code, rep = run('--model', model, '-i', src, '--check', '--json')
                self.assertEqual(code, 0, rep)
                self.assertTrue(rep['patchable'])
                self.assertEqual({rep['patches'][n]['state'] for n in byte_patches(model)}, {'original'})
                src2 = write(self.path(f'{model}-on.bin'), synth(model, applied=byte_patches(model)))
                code, rep = run('--model', model, '-i', src2, '--check', '--json')
                self.assertEqual(code, 0, rep)
                self.assertEqual({rep['patches'][n]['state'] for n in byte_patches(model)}, {'applied'})

    def test_build_all_then_remove_all_gives_input_back(self):
        for model in MODELS:
            with self.subTest(model=model):
                names = byte_patches(model)
                orig = bytes(synth(model))
                src = write(self.path(f'{model}.bin'), orig)
                on = self.path(f'{model}-on.bin')
                code, rep = run('--model', model, '-i', src, '-o', on, '--json', *[f'--{n}' for n in names])
                self.assertEqual(code, 0, rep)
                self.assertEqual(sorted(rep['applied']), sorted(names))
                built = read(on)
                self.assertEqual(built, bytes(synth(model, applied=names)), 'build differs from the expected bytes')
                self.assertEqual(read(on + '.sha256').split()[0].decode(), hashlib.sha256(built).hexdigest())
                # only the edits and the osos checksum changed
                allowed = {patch.CHK_OFF + i for i in range(4)}
                for n in names:
                    for o, old, new in patch.MODELS[model]['patches'][n]['edits']:
                        allowed |= set(range(o, o + len(new)))
                self.assertLessEqual({c['offset'] for c in rep['changes']}, allowed)
                off = self.path(f'{model}-off.bin')
                code, rep = run('--model', model, '-i', on, '-o', off, '--exact', '--json')
                self.assertEqual(code, 0, rep)
                self.assertEqual(read(off), orig, 'removing every patch must give the input back')

    def test_exact_keeps_named_and_removes_the_rest(self):
        model = 'photo'
        src = write(self.path('in.bin'), synth(model, applied=['labels', 'producers']))
        out = self.path('out.bin')
        code, rep = run('--model', model, '-i', src, '-o', out, '--exact', '--labels', '--composers', '--json')
        self.assertEqual(code, 0, rep)
        self.assertEqual(rep['removed'], ['producers'])
        self.assertEqual(read(out), bytes(synth(model, applied=['labels', 'composers'])))

    def test_plan_writes_nothing(self):
        src = write(self.path('in.bin'), synth('4g'))
        out = self.path('out.bin')
        code, rep = run('-i', src, '-o', out, '--labels', '--plan', '--json')
        self.assertEqual(code, 0, rep)
        self.assertFalse(os.path.exists(out))
        self.assertEqual(len(rep['changes']) > 0, True)

    def test_unexpected_bytes_are_refused(self):
        for model in MODELS:
            with self.subTest(model=model):
                buf = synth(model)
                ps = patch.MODELS[model]['patches']
                n = 'composers' if 'composers' in ps else 'producers'
                if ps[n]['context']:
                    a, pre, b, post = ps[n]['context'][0]
                    buf[b] ^= 0xFF                   # one context byte differs: another firmware build
                else:
                    buf[ps[n]['edits'][0][0]] ^= 0xFF  # (no context: one of its original bytes differs)
                fix_checksum(buf, model)
                src = write(self.path(f'{model}.bin'), buf)
                code, rep = run('--model', model, '-i', src, '--check', '--json')
                self.assertEqual(rep['patches'][n]['state'], 'mismatch')
                self.assertFalse(rep['patchable'])
                out = self.path(f'{model}-out.bin')
                code, rep = run('--model', model, '-i', src, '-o', out, f'--{n}', '--json')
                self.assertFalse(rep['ok'])
                self.assertFalse(os.path.exists(out))

    def test_bad_checksum_is_refused(self):
        buf = synth('5g')
        struct.pack_into('<I', buf, patch.CHK_OFF, 12345)
        src = write(self.path('in.bin'), buf)
        code, rep = run('--model', '5g', '-i', src, '--check', '--json')
        self.assertFalse(rep['ok'])
        self.assertIn('checksum', rep['error'])

    def test_wrong_model_is_refused(self):
        src = write(self.path('in.bin'), synth('photo'))       # same 32 MiB size as the 4G
        code, rep = run('--model', '4g', '-i', src, '--check', '--json')
        self.assertFalse(rep['ok'])
        self.assertIn('osos length', rep['error'])
        src = write(self.path('nano.bin'), synth('nano'))      # same 64 MiB size as the 5G
        code, rep = run('--model', '5g', '-i', src, '--check', '--json')
        self.assertFalse(rep['ok'])

    def test_not_firmware_is_refused(self):
        src = write(self.path('zeros.bin'), bytes(patch.MODELS['4g']['part_size']))
        code, rep = run('-i', src, '--check', '--json')
        self.assertFalse(rep['ok'])
        src = write(self.path('small.bin'), bytes(1000))
        code, rep = run('-i', src, '--check', '--json')
        self.assertFalse(rep['ok'])

    def test_never_overwrites(self):
        src = write(self.path('in.bin'), synth('4g'))
        out = write(self.path('out.bin'), b'keep me')
        code, rep = run('-i', src, '-o', out, '--labels', '--json')
        self.assertFalse(rep['ok'])
        self.assertEqual(read(out), b'keep me')

    def test_sector_size(self):
        self.assertEqual(patch.sector(bytes(patch.MODELS['55g']['part_size'])), 0x800)
        self.assertEqual(patch.sector(bytes(patch.MODELS['5g']['part_size'])), 0x200)


if __name__ == '__main__':
    unittest.main()
