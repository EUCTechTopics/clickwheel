"""Round trips on real firmware dumps on this Mac (skipped where there are none, e.g. on CI).

Looks in firmware/ and in the app's ~/Library/Application Support/Clickwheel/*/ipod.bin. Every dump
is only read; all builds go to a temporary folder. For each distinct dump:
- back to stock (--exact, nothing named) works;
- every tweak on, then everything off again, gives stock back byte for byte (apart from the aupd
  "flashed" flag, which a changed boot logo resets on purpose);
- the same for an own boot logo, the mirrored logo and an own "Do not disconnect" picture.
Run just these: python3 tests/test_real_backups.py (about 4 minutes). CLICKWHEEL_QUICK_TESTS=1 skips them.
"""
import contextlib, glob, hashlib, io, json, os, shutil, subprocess, sys, tempfile, unittest

from helpers import ROOT, SCRIPTS, bmp, patch, read, write_sectors
import extension
import write_fd
import clickwheelscreen as C
import nowplaying as N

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


@unittest.skipIf(os.environ.get('CLICKWHEEL_QUICK_TESTS'), 'CLICKWHEEL_QUICK_TESTS is set')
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

            if patch.MODELS[model].get('extension'):
                self.extension_round_trips(src, model, go, same, stock, every, on, tmp)

    def extension_round_trips(self, src, model, go, same, stock, every, on, tmp):
        """The iPod Video's extension with every other switch: on and off give stock back, other
        switches with it on write only osos/aupd, and the copies follow the byte patches."""
        X = extension
        # exp-layout: the extension with plain copies only (no longer offered in the app: made here with
        # extension.extend; patch.py takes it as it is on an iPod and can remove it)
        lay = 'exp-layout'
        ext = os.path.join(tmp, 'ext.bin')
        with open(ext, 'wb') as f:
            f.write(X.extend(read(stock), {lay}))
        rep = build('--model', model, '-i', ext, '--check')
        self.assertTrue(rep['patchable'], rep)
        self.assertEqual(rep['extension'], [lay])
        self.assertEqual(rep['patches'][lay]['state'], 'applied')
        self.assertEqual(build('--detect', '-i', ext)['models'], build('--detect', '-i', stock)['models'])
        self.assertEqual(X.strip(read(ext)), read(stock))
        same(go('ext-off.bin', ext, '--exact'), stock, 'extension on, then off')
        # the data after osos (rsrc, aupd, hibe, the 5G's unlisted data) moved, unchanged
        off, ln, shift = X.moved_block(read(ext))
        boff, bln, _ = X.moved_block(read(stock))
        self.assertEqual(ln, bln)
        self.assertTrue(read(ext)[off:off + ln] == read(stock)[boff:boff + bln], 'the moved data changed')

        # every tweak with the extension, then all off; and all on with it, then it alone off
        both = go('both.bin', ext, '--exact', '--experiment', lay, *on)
        rep = build('--model', model, '-i', both, '--check')
        self.assertTrue(all(rep['patches'][f[2:]]['state'] == 'applied' for f in on), rep['patches'])
        self.assertEqual(rep['patches'][lay]['state'], 'applied')
        same(go('both-off.bin', both, '--exact'), stock, 'every tweak and the extension, then off')
        same(go('both-ext-off.bin', both, '--exact', *on), every, 'the extension off, tweaks kept')
        every_ext = os.path.join(tmp, 'every-ext-on.bin')
        with open(every_ext, 'wb') as f:
            f.write(X.extend(read(every), {lay}))
        same(every_ext, both, 'the extension added to every tweak')

        # with the extension on, other switches change only osos/aupd (no layout change)
        r = build('--model', model, '-i', ext, '-o', os.path.join(tmp, 'ext-labels.bin'), '--labels')
        self.assertTrue(r['ok'], r)
        self.assertFalse(r['layout_change'])
        o = X.layout(read(ext))
        osos = (o['start'] - o['sector'], o['osos_end'])
        sec = r['sector_size']
        ok = lambda s: osos[0] <= s < osos[1] or s == X.ENTRY // sec * sec     # (+ the checksum's sector)
        self.assertTrue(all(s % sec == 0 for s in r['sectors']), r['sectors'])
        self.assertTrue(r['sectors'] and all(ok(s) for s in r['sectors']), r['sectors'])

        # the script table copy follows Label -> Albums / Label -> Composers
        def tcmd(b):                    # the script table the iPod reads (through the directory in use)
            L = X.layout(b)
            return X.resource(b[L['start']:L['start'] + L['length']], 'TCmd', 0x2380)
        for n in ('albums', 'composers'):
            if n in patch.MODELS[model]['patches']:
                p = read(go(f'ext-{n}.bin', ext, '--' + n))
                # (the copy also has Settings > Clickwheel's scripts: Apple's own are the patched table's)
                copy, table = (N.script_functions(tcmd(b)) for b in (p, X.strip(p)))
                self.assertEqual({k: v for k, v in copy.items() if k in table}, table,
                                 f'{n}: the copy differs from the patched table')
                screen = set(C.FIRMWARE['4g' if X.layout(p)['profile'].name == '4g' else 'video']['scripts'])
                self.assertEqual(set(copy) - set(table), screen)
                self.assertNotEqual(tcmd(p), tcmd(read(ext)), f'{n}: the copy did not change')

        # catalog: its code stays where it is, now inside the image (before the new logical end)
        if 'catalog' in patch.MODELS[model]['patches']:
            c = read(go('ext-catalog.bin', ext, '--catalog'))
            L = X.layout(c)
            osos_bytes = c[L['start']:L['start'] + L['length']]
            for e in patch.MODELS[model]['patches']['catalog']['edits']:
                o_, old, new = e
                self.assertEqual(c[o_:o_ + len(new)], new)
            self.assertGreater(X.read_header(osos_bytes)['end'], 0x73593C)

        # the boot logo in the moved aupd: same bytes (and security sector) one shift further
        if 'logo' in patch.MODELS[model]['patches']:
            lg = read(go('ext-logo.bin', ext, '--logo'))
            plain = read(go('plain-logo.bin', stock, '--logo'))
            a_new = {i['type']: i for i in patch.images(lg)}['aupd']
            a_old = {i['type']: i for i in patch.images(plain)}['aupd']
            sec = o['sector']
            self.assertEqual(a_new['offset'] - a_old['offset'], shift)
            self.assertEqual(lg[a_new['offset'] - sec:a_new['offset'] + a_new['length']],
                             plain[a_old['offset'] - sec:a_old['offset'] + a_old['length']])
            self.assertEqual(build('--model', model, '-i', go('ext-logo-chk.bin', go('ext-logo2.bin', ext, '--logo'), '--labels'),
                                   '--check')['patches']['logo']['state'], 'applied')

        # writing: stock -> extension -> stock on a file standing in for the iPod
        self.write_file(model, read(stock), read(ext), tmp)
        self.write_file(model, read(ext), read(stock), tmp)

        # the iPod Video's Now Playing menu (Browse, On-The-Go): on with every tweak, then off again; the label
        # follows Producers. (The 4G's, with Apple's own rows only: tests/test_nowplaying_4g.py.)
        if model not in ('5g', '55g'):
            return
        np = go('np.bin', stock, '--exact', '--npmenu', *on)
        rep = build('--model', model, '-i', np, '--check')
        self.assertTrue(rep['patchable'], rep)
        self.assertEqual(rep['patches']['npmenu']['state'], 'applied')
        self.assertEqual(rep['extension'], ['npmenu'])
        L = X.layout(read(np))
        osos_np = read(np)[L['start']:L['start'] + L['length']]
        person = 'Producer' if '--producers' in on else 'Composer'
        self.assertEqual(X.resource(osos_np, 'Str ', 0x710F), f'Browse {person}\0'.encode())
        same(go('np-off.bin', np, '--exact'), stock, 'Now Playing menu with every tweak, then off')
        same(go('np-only-off.bin', np, '--exact', *on), every, 'Now Playing menu off, tweaks kept')
        if '--producers' in on:         # Producers off with the menu on: the label changes, no layout change
            r = build('--model', model, '-i', np, '-o', os.path.join(tmp, 'np-comp.bin'), '--exact', '--npmenu',
                      *[f for f in on if f != '--producers'])
            self.assertTrue(r['ok'], r)
            self.assertFalse(r['layout_change'])
            c = read(os.path.join(tmp, 'np-comp.bin'))
            self.assertEqual(X.resource(c[L['start']:L['start'] + L['length']], 'Str ', 0x710F), b'Browse Composer\0')
        # the menu's rows: a choice is kept by other switches, changes only the extension, and comes off
        sub = 'album,composer,shuffle,repeat,sleep'
        r = build('--model', model, '-i', np, '-o', os.path.join(tmp, 'np-rows.bin'), '--npmenu', sub)
        self.assertTrue(r['ok'], r)
        self.assertFalse(r['layout_change'])
        rows = os.path.join(tmp, 'np-rows.bin')
        self.assertEqual(build('--model', model, '-i', rows, '--check')['npmenu_rows'], sub.split(','))
        kept = go('np-rows-kept.bin', rows, '--title', 'Rows')
        self.assertEqual(build('--model', model, '-i', kept, '--check')['npmenu_rows'], sub.split(','))
        Lr = X.layout(read(rows))
        menu = X.resource(read(rows)[Lr['start']:Lr['start'] + Lr['length']], 'Menu', 0x7102)
        self.assertEqual(int.from_bytes(menu[:4], 'little'), 5)
        same(go('np-rows-off.bin', kept, '--exact'), stock, 'Now Playing menu with chosen rows, then off')

        # an extension built by another Clickwheel version (here: other menu texts) reads as 'outdated',
        # every other patch as usual, and Apply brings it up to date
        import nowplaying
        changes = nowplaying.changes

        def older(*args, **kw):
            updates, scripts = changes(*args, **kw)
            updates['Str '][nowplaying.VIEW] = b'Now Playing (old)\0'
            return updates, scripts
        nowplaying.changes = older
        try:
            old = X.extend(read(every), {'npmenu'})
        finally:
            nowplaying.changes = changes
        self.assertEqual(X.verify(old), {'npmenu'})
        self.assertFalse(X.is_current(old))
        old_path = os.path.join(tmp, 'np-old.bin')
        with open(old_path, 'wb') as f:
            f.write(old)
        with open(old_path + '.sha256', 'w') as f:
            f.write(hashlib.sha256(old).hexdigest() + '  np-old.bin\n')
        rep = build('--model', model, '-i', old_path, '--check')
        self.assertTrue(rep['patchable'], rep)
        self.assertEqual(rep['patches']['npmenu']['state'], 'outdated')
        for f in on:
            self.assertEqual(rep['patches'][f[2:]]['state'], 'applied', f)
        up = go('np-up.bin', old_path, '--npmenu')
        self.assertTrue(X.is_current(read(up)))
        self.assertEqual(build('--model', model, '-i', up, '--check')['patches']['npmenu']['state'], 'applied')
        self.write_file(model, old, read(up), tmp, layout=False)

        # exp-layout to npmenu: same layout, only osos sectors
        r = build('--model', model, '-i', ext, '-o', os.path.join(tmp, 'ext-np.bin'), '--npmenu')
        self.assertTrue(r['ok'], r)
        self.assertFalse(r['layout_change'])

    def write_file(self, model, a, b, tmp, layout=True):
        sec = 0x800 if model == '55g' else 0x200
        write_fd.SEC = sec
        dev = os.path.join(tmp, 'device')
        with open(dev, 'wb') as f:
            f.write(a)
        fd = os.open(dev, os.O_RDWR)
        try:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                limit, cap, last = write_fd.plan(model, a, b, 'FROM', 'TO')
                write_sectors.apply(fd, a, b, limit, 'FROM', 'TO', sec, cap, last)
        finally:
            os.close(fd)
        self.assertEqual('layout change' in out.getvalue(), layout)
        self.assertEqual(read(dev), b, 'the device file does not hold the target after the write')


if __name__ == '__main__':
    unittest.main()
