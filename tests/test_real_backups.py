"""Round trips on real firmware dumps on this Mac (skipped where there are none, e.g. on CI).

Looks in firmware/ and in the app's ~/Library/Application Support/Clickwheel/*/ipod.bin. Every dump
is only read; all builds go to a temporary folder. For each distinct dump:
- back to stock (--exact, nothing named) works;
- every tweak on, then everything off again, gives stock back byte for byte (apart from the aupd
  "flashed" flag, which a changed boot logo resets on purpose);
- the same for an own boot logo, the mirrored logo and an own "Do not disconnect" picture.
Run just these: python3 -m unittest discover -s tests -p 'test_real*'
"""
import glob, hashlib, json, os, shutil, subprocess, sys, tempfile, unittest

from helpers import ROOT, SCRIPTS, bmp, patch, read

PATCH = os.path.join(SCRIPTS, 'patch.py')
APP = os.path.expanduser('~/Library/Application Support/Clickwheel')


def dumps():
    found, seen = [], set()
    paths = sorted(glob.glob(os.path.join(ROOT, 'firmware', '*.bin'))) + sorted(glob.glob(os.path.join(APP, '*', 'ipod.bin')))
    for p in paths:
        if not os.path.exists(p + '.sha256') or '_patched' in p:
            continue
        with open(p + '.sha256') as f:
            h = f.read().split()[0]
        if h not in seen:
            seen.add(h)
            found.append(p)
    return found


def build(*args):
    r = subprocess.run([sys.executable, '-I', '-B', PATCH, '--json'] + [str(a) for a in args],
                       capture_output=True, text=True)
    lines = r.stdout.strip().splitlines()
    return json.loads(lines[-1]) if lines else {'ok': False, 'error': r.stderr}


def model_of(path):
    size = os.path.getsize(path)
    for m in sorted(patch.MODELS):
        if patch.MODELS[m]['part_size'] == size:
            rep = build('--model', m, '-i', path, '--check')
            if rep.get('ok'):
                return m, rep
    return None, None


DUMPS = dumps()


@unittest.skipUnless(DUMPS, 'no firmware dumps on this Mac')
class RealBackups(unittest.TestCase):
    def test_round_trips(self):
        for src in DUMPS:
            with self.subTest(dump=src.replace(os.path.expanduser('~'), '~')):
                model, rep = model_of(src)
                self.assertIsNotNone(model, 'not a firmware dump of a known model')
                self.assertTrue(rep['patchable'], rep['patches'])
                self.round_trips(src, model)

    def round_trips(self, src, model):
        patches = patch.MODELS[model]['patches']
        flag = patch.MODELS[model].get('aupd_flashed')
        with tempfile.TemporaryDirectory() as tmp:
            # Apple's saved pictures for this dump (the app's or the CLI's originals folder), copied
            orig_dir = os.path.join(tmp, 'originals')
            if os.path.isdir(os.path.join(os.path.dirname(src), 'originals')):
                shutil.copytree(os.path.join(os.path.dirname(src), 'originals'), orig_dir)

            def go(name, inp, *flags):
                out = os.path.join(tmp, name)
                rep = build('--model', model, '-i', inp, '-o', out, '--originals', orig_dir, *flags)
                self.assertTrue(rep.get('ok'), f'{name}: {rep.get("error")}')
                return out

            def same(a, b, what):
                x, y = bytearray(read(a)), bytearray(read(b))
                if flag:                     # the aupd flag may be reset by a logo change: ignore it
                    x[flag:flag + 4] = y[flag:flag + 4] = bytes(4)
                self.assertTrue(x == y, f'{what}: not byte-identical to stock')

            stock = go('stock.bin', src, '--exact')
            states = build('--model', model, '-i', stock, '--check')['patches']
            for n in patches:
                self.assertEqual(states[n]['state'], 'original', f'stock still has {n}')

            on = [f'--{n}' for n in patches if n != 'dnd' and not patches[n].get('replaces')]
            every = go('all.bin', stock, '--exact', *on)
            states = build('--model', model, '-i', every, '--check')['patches']
            for n in patches:
                if n != 'dnd' and not patches[n].get('replaces'):
                    self.assertEqual(states[n]['state'], 'applied', n)
            same(go('all-off.bin', every, '--exact'), stock, 'all tweaks on, then off')
            for n in [n for n in patches if patches[n].get('replaces')]:     # e.g. albums instead of composers
                instead = [f for f in on if f[2:] not in patches[n]['replaces']] + [f'--{n}']
                swapped = go(f'{n}.bin', every, '--exact', *instead)
                states = build('--model', model, '-i', swapped, '--check')
                self.assertTrue(states['patchable'], n)
                self.assertEqual(states['patches'][n]['state'], 'applied', n)
                for r in patches[n]['replaces']:
                    self.assertEqual(states['patches'][r]['state'], 'original', f'{r} with {n} on')
                same(go(f'{n}-off.bin', swapped, '--exact'), stock, f'{n} on, then off')

            if 'logo' in patches:
                x = patches['logo']['cipher']
                pic = bmp(os.path.join(tmp, 'logo.bmp'), x['width'], x['height'])
                own = go('own-logo.bin', stock, '--exact', '--logo-image', pic)
                self.assertEqual(build('--model', model, '-i', own, '--check')['patches']['logo']['state'], 'custom')
                same(go('own-logo-off.bin', own, '--exact'), stock, 'own boot logo on, then off')
                mirror = go('mirror.bin', stock, '--exact', '--logo-image', 'mirror')
                same(go('mirror-off.bin', mirror, '--exact'), stock, 'mirrored logo on, then off')

            if 'dnd' in patches:
                pic = bmp(os.path.join(tmp, 'dnd.bmp'), 100, 100)
                dnd = go('dnd.bin', stock, '--exact', '--dnd', pic)
                self.assertEqual(build('--model', model, '-i', dnd, '--check')['patches']['dnd']['state'], 'applied')
                same(go('dnd-off.bin', dnd, '--exact'), stock, 'own Do not disconnect picture on, then off')


if __name__ == '__main__':
    unittest.main()
