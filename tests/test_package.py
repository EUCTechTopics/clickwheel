"""scripts/package.py: the folder to change an iPod on another Mac, on synthetic firmware (no Apple code)."""
import os, re, subprocess, sys, tempfile, unittest

from helpers import ROOT, patch, read, run, synth, without_picture_patches, write

PACKAGE = os.path.join(ROOT, 'scripts', 'package.py')


class Package(unittest.TestCase):
    def test_folder_and_scripts(self):
        with without_picture_patches(), tempfile.TemporaryDirectory() as d:
            for model, flag in (('1g', '--labels'), ('55g', '--labels'), ('4g', '--producers')):
                with self.subTest(model=model):
                    src = write(os.path.join(d, f'{model}.bin'), bytes(synth(model)))
                    self.assertEqual(patch.detect(read(src)), [model])
                    new = os.path.join(d, f'{model}-new.bin')
                    code, rep = run('--model', model, '-i', src, '-o', new, '--exact', flag, '--json')
                    self.assertEqual(code, 0, rep)
                    out = os.path.join(d, f'{model}-pkg')
                    r = subprocess.run([sys.executable, '-I', PACKAGE, '--model', model, '--backup', src, '--new', new,
                                        '-o', out], capture_output=True, text=True)
                    self.assertEqual(r.returncode, 0, r.stderr)
                    self.assertEqual(sorted(os.listdir(out)), ['README.txt', 'firmware-backup.bin', 'firmware-new.bin',
                                                               'restore.sh', 'write.sh'])
                    self.assertEqual(read(os.path.join(out, 'firmware-backup.bin')), read(src))
                    self.assertEqual(read(os.path.join(out, 'firmware-new.bin')), read(new))
                    sec = patch.MODELS[model].get('sector', 0x200)
                    for name, frm, to in (('write.sh', src, new), ('restore.sh', new, src)):
                        text = open(os.path.join(out, name)).read()
                        self.assertEqual(subprocess.run(['bash', '-n', os.path.join(out, name)]).returncode, 0, name)
                        self.assertIn(f'BS={sec}\n', text)
                        self.assertIn(f'SIZE_WANTED={patch.MODELS[model]["part_size"]}\n', text)
                        sectors = [int(x) for x in re.search(r'^SECTORS="([^"]*)"', text, re.M).group(1).split()]
                        x, target = bytearray(read(frm)), read(to)
                        for s in sectors:
                            x[s * sec:(s + 1) * sec] = target[s * sec:(s + 1) * sec]
                        self.assertEqual(bytes(x), target, f'{name}: its sectors must give the target')

    @unittest.skipUnless(os.path.exists(os.path.join(ROOT, 'firmware', 'ipod1g.bin')), 'needs firmware/ipod1g.bin')
    def test_extension_on_another_mac(self):
        # the 1G connects only to another Mac: its folder may switch the extension on (the images move); the
        # image directory's sector is written last, as write_fd.py does
        src = os.path.join(ROOT, 'firmware', 'ipod1g.bin')
        with tempfile.TemporaryDirectory() as d:
            new = os.path.join(d, 'new.bin')
            code, rep = run('--model', '1g', '-i', src, '-o', new, '--npmenu', '--built-by', 'test', '--json')
            self.assertEqual(code, 0, rep)
            out = os.path.join(d, 'pkg')
            r = subprocess.run([sys.executable, '-I', PACKAGE, '--model', '1g', '--backup', src, '--new', new, '-o', out],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            for name, frm, to in (('write.sh', src, new), ('restore.sh', new, src)):
                text = open(os.path.join(out, name)).read()
                self.assertEqual(subprocess.run(['bash', '-n', os.path.join(out, name)]).returncode, 0, name)
                sectors = [int(x) for x in re.search(r'^SECTORS="([^"]*)"', text, re.M).group(1).split()]
                self.assertEqual(sectors[-1], 0x4200 // 0x200)
                self.assertGreater(len(sectors), 1000)
                x, target = bytearray(read(frm)), read(to)
                for s in sectors:
                    x[s * 0x200:(s + 1) * 0x200] = target[s * 0x200:(s + 1) * 0x200]
                self.assertEqual(bytes(x), target)
                self.assertIn('An earlier run stopped part way', text)        # it can finish an interrupted run
                self.assertIn('if [ "$OVERWRITE" = "--overwrite" ]', text)    # and write without a backup, if asked

    def test_refuses(self):
        with without_picture_patches(), tempfile.TemporaryDirectory() as d:
            src = write(os.path.join(d, 'in.bin'), bytes(synth('1g')))
            for args in ((src, src), (src, write(os.path.join(d, 'junk.bin'), bytes(len(read(src)))))):
                r = subprocess.run([sys.executable, '-I', PACKAGE, '--model', '1g', '--backup', args[0], '--new', args[1],
                                    '-o', os.path.join(d, 'out')], capture_output=True, text=True)
                self.assertNotEqual(r.returncode, 0)
                self.assertFalse(os.path.exists(os.path.join(d, 'out')))


if __name__ == '__main__':
    unittest.main()
