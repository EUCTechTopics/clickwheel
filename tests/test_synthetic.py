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
                changed = {c['offset'] + i for c in rep['changes'] for i in range(len(c['new']) // 2)}
                self.assertLessEqual(changed, allowed)
                self.assertEqual(len(changed), rep['changed_bytes'])
                for c in rep['changes']:            # each run: the input's bytes -> the build's
                    o, n = c['offset'], len(c['new']) // 2
                    self.assertEqual((orig[o:o + n].hex(), built[o:o + n].hex()), (c['old'], c['new']))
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

    def test_clicker_changes_exactly_nine_instructions(self):
        """The clicker patch (iPod Video) is the 9 instruction swaps it documents, nothing else."""
        want = {  # osos offset: (original, patched), little-endian ARM words
            0x192368: (0xe3510001, 0xe3510003), 0x192394: (0x03c00001, 0x03c00002),
            0x192398: (0x03800002, 0x03800001), 0x1923a4: (0x03c00002, 0x03c00001),
            0x1923a8: (0x03800001, 0x03800002), 0x193804: (0xe3a00003, 0xe3a00002),
            0x19381c: (0xe3a00002, 0xe3a00003), 0x193e3c: (0x03a00002, 0x03a00003),
            0x193e4c: (0x03a00003, 0x03a00002)}
        for model in ('5g', '55g'):
            with self.subTest(model=model):
                start = 0x5000 if model == '55g' else 0x4600
                got = {}
                for o, old, new in patch.MODELS[model]['patches']['clicker']['edits']:
                    for i in range(0, len(old), 4):
                        a, b = old[i:i + 4], new[i:i + 4]
                        if a != b:
                            got[o - start + i] = (struct.unpack('<I', a)[0], struct.unpack('<I', b)[0])
                self.assertEqual(got, want)
        self.assertNotIn('clicker', patch.MODELS['4g']['patches'])

    def test_build_reports_the_sectors_write_sectors_writes(self):
        """The build's 'sectors' are in the model's sector size (2048 bytes on the 5.5G), the same
        sectors write_sectors.apply writes for that change."""
        for model, sec in (('5g', 512), ('55g', 2048)):
            with self.subTest(model=model):
                src = write(self.path(f'{model}-s.bin'), synth(model))
                out = self.path(f'{model}-s-out.bin')
                flag = '--' + byte_patches(model)[0]
                code, rep = run('--model', model, '-i', src, '-o', out, flag, '--json')
                self.assertEqual(code, 0, rep)
                self.assertEqual(rep['sector_size'], sec)
                a, b = read(src), read(out)
                want = [o for o in range(0, len(a), sec) if a[o:o + sec] != b[o:o + sec]]
                self.assertEqual(rep['sectors'], want)
                self.assertTrue(want and all(o % sec == 0 for o in want))

    def test_music_order(self):
        """The iPod Video's Music menu: any order of Apple's rows, reported back; anything else refused."""
        for model in ('5g', '55g'):
            with self.subTest(model=model):
                src = write(self.path(f'{model}.bin'), synth(model))
                order = 'genres,composers,albums,playlists,songs,podcasts,radio,compilations,artists,audiobooks'
                out = self.path(f'{model}-order.bin')
                code, rep = run('--model', model, '-i', src, '-o', out, '--musicorder', order, '--json')
                self.assertEqual(code, 0, rep)
                code, rep = run('--model', model, '-i', out, '--check', '--json')
                self.assertEqual(rep['patches']['musicorder']['state'], 'applied')
                self.assertEqual(rep['patches']['musicorder']['order'], order.split(','))
                # the main menu's music rows follow, without Radio (it keeps Apple's place)
                also = patch.MODELS[model]['patches']['musicorder']['permute']['also'][0]
                o, apple = also['offset'], also['apple']
                main = read(out)[o:o + len(apple)]
                ids = [main[i + 24:i + 26] for i in range(0, len(main), 40)]
                want = [w for w in order.split(',') if w != 'radio']
                self.assertEqual(ids, [apple[patch.MAIN_ROWS.index(w) * 40 + 24:patch.MAIN_ROWS.index(w) * 40 + 26] for w in want])
                # Settings > Main Menu follows too: all ten, Radio included
                st = patch.MODELS[model]['patches']['musicorder']['permute']['also'][1]
                got = read(out)[st['offset']:st['offset'] + len(st['apple'])]
                self.assertEqual(got, patch.rows_in_order(st['apple'], patch.SETTINGS_ROWS, order.split(',')))
                self.assertEqual([got[i + 26 - 2:i + 26] for i in range(0, 400, 40)],
                                 [st['apple'][patch.SETTINGS_ROWS.index(w) * 40 + 24:patch.SETTINGS_ROWS.index(w) * 40 + 26]
                                  for w in order.split(',')])
                # built before the main menu followed (only the Music menu reordered): 'outdated', with
                # its order; Apply brings the main menu along
                old = bytearray(read(out))
                old[o:o + len(apple)] = apple
                old[st['offset']:st['offset'] + len(st['apple'])] = st['apple']
                fix_checksum(old, model)
                older = write(self.path(f'{model}-older.bin'), old)
                code, rep = run('--model', model, '-i', older, '--check', '--json')
                self.assertEqual(rep['patches']['musicorder']['state'], 'outdated')
                self.assertEqual(rep['patches']['musicorder']['order'], order.split(','))
                again = self.path(f'{model}-again.bin')
                code, rep = run('--model', model, '-i', older, '-o', again, '--musicorder', order, '--json')
                self.assertEqual(code, 0, rep)
                self.assertEqual(read(again), read(out))
                # a main menu row that isn't Apple's, or a main menu reordered on its own: refused
                for bad in (bytes([main[0] ^ 1]) + main[1:], apple[40:80] + apple[:40] + apple[80:]):
                    x = bytearray(read(src))
                    x[o:o + len(apple)] = bad
                    fix_checksum(x, model)
                    code, rep = run('--model', model, '-i', write(self.path('m.bin'), x), '--check', '--json')
                    self.assertEqual(rep['patches']['musicorder']['state'], 'mismatch')
                for bad in (order.replace('radio', 'genres'), ','.join(patch.MUSIC_ROWS), 'genres,videos', ','):
                    # twice, Apple's own, not a Music menu row, none
                    code, rep = run('--model', model, '-i', out, '-o', self.path('bad.bin'), '--musicorder', bad, '--json')
                    self.assertFalse(rep['ok'], bad)
                off = self.path(f'{model}-order-off.bin')
                code, rep = run('--model', model, '-i', out, '-o', off, '--exact', '--json')
                self.assertEqual(read(off), read(src))
                buf = bytearray(read(out))                               # a row that isn't Apple's: refused
                o = patch.MODELS[model]['patches']['musicorder']['edits'][0][0]
                buf[o + 5] ^= 1
                fix_checksum(buf, model)
                code, rep = run('--model', model, '-i', write(self.path('x.bin'), buf), '--check', '--json')
                self.assertEqual(rep['patches']['musicorder']['state'], 'mismatch')

    def test_music_menu_hidden_rows(self):
        """Rows left out of --musicorder are hidden: the shown ones first, the hidden ones after them (in
        Apple's order) and the menu's count says how many show. Off again: Apple's menu, all ten."""
        for model in ('5g', '55g'):
            with self.subTest(model=model):
                src = write(self.path(f'{model}.bin'), synth(model))
                o = patch.MODELS[model]['patches']['musicorder']['edits'][0][0]
                self.assertEqual(read(src)[o - 4:o], struct.pack('<I', 10), "Apple's count")
                out = self.path(f'{model}-hidden.bin')
                code, rep = run('--model', model, '-i', src, '-o', out, '--musicorder', 'albums,artists,genres', '--json')
                self.assertEqual(code, 0, rep)
                built = read(out)
                self.assertEqual(built[o - 4:o], struct.pack('<I', 3))
                code, rep = run('--model', model, '-i', out, '--check', '--json')
                p = rep['patches']['musicorder']
                self.assertEqual((p['state'], p['shown']), ('applied', 3))
                self.assertEqual(p['order'], ['albums', 'artists', 'genres'] +
                                 [x for x in patch.MUSIC_ROWS if x not in ('albums', 'artists', 'genres')])
                # Apple's order with the last rows hidden is a change too; all ten again in Apple's order is off
                code, rep = run('--model', model, '-i', out, '-o', self.path(f'{model}-h2.bin'), '--musicorder',
                                ','.join(patch.MUSIC_ROWS[:8]), '--json')
                self.assertEqual(code, 0, rep)
                code, rep = run('--model', model, '-i', self.path(f'{model}-h2.bin'), '--check', '--json')
                self.assertEqual((rep['patches']['musicorder']['state'], rep['patches']['musicorder']['shown']), ('applied', 8))
                off = self.path(f'{model}-hidden-off.bin')
                code, rep = run('--model', model, '-i', out, '-o', off, '--exact', '--json')
                self.assertEqual(code, 0, rep)
                self.assertEqual(read(off), read(src))
                for count in (0, 11):                              # a count Apple's menu can't have: refused
                    x = bytearray(built)
                    x[o - 4:o] = struct.pack('<I', count)
                    fix_checksum(x, model)
                    code, rep = run('--model', model, '-i', write(self.path('c.bin'), x), '--check', '--json')
                    self.assertEqual(rep['patches']['musicorder']['state'], 'mismatch', count)

    def test_music_order_4g(self):
        """The iPod 4G's Music menu (8 rows, no Compilations or Radio): any order, the main menu's and Settings >
        Main Menu's music rows in the same order, hidden rows after the shown ones; anything else refused."""
        model = '4g'
        p = patch.MODELS[model]['patches']['musicorder']
        src = write(self.path('4g.bin'), synth(model))
        o = p['edits'][0][0]
        self.assertEqual(read(src)[o - 4:o], struct.pack('<I', 8), "Apple's count")
        order = 'genres,composers,albums,playlists,songs,podcasts,artists,audiobooks'
        out = self.path('4g-order.bin')
        code, rep = run('--model', model, '-i', src, '-o', out, '--musicorder', order, '--json')
        self.assertEqual(code, 0, rep)
        code, rep = run('--model', model, '-i', out, '--check', '--json')
        self.assertEqual((rep['patches']['musicorder']['state'], rep['patches']['musicorder']['order'],
                          rep['patches']['musicorder']['shown']), ('applied', order.split(','), 8))
        built = read(out)
        for x in p['permute']['also']:                  # the main menu and Settings > Main Menu follow
            self.assertEqual(built[x['offset']:x['offset'] + len(x['apple'])],
                             patch.rows_in_order(x['apple'], patch.MUSIC_ROWS_4G, order.split(',')))
        # hidden rows: after the shown ones, the count says how many show
        hid = self.path('4g-hidden.bin')
        code, rep = run('--model', model, '-i', src, '-o', hid, '--musicorder', 'songs,albums', '--json')
        self.assertEqual(code, 0, rep)
        self.assertEqual(read(hid)[o - 4:o], struct.pack('<I', 2))
        code, rep = run('--model', model, '-i', hid, '--check', '--json')
        self.assertEqual(rep['patches']['musicorder']['order'][:2], ['songs', 'albums'])
        self.assertEqual(rep['patches']['musicorder']['shown'], 2)
        # the Video's rows, twice, Apple's own, none: refused
        for bad in ('albums,radio', 'albums,albums', ','.join(patch.MUSIC_ROWS_4G), ','):
            code, rep = run('--model', model, '-i', src, '-o', self.path('bad.bin'), '--musicorder', bad, '--json')
            self.assertFalse(rep['ok'], bad)
        # off again: the input back
        off = self.path('4g-off.bin')
        code, rep = run('--model', model, '-i', out, '-o', off, '--exact', '--json')
        self.assertEqual(read(off), read(src))
        # a Settings row that isn't Apple's: refused
        x = bytearray(built)
        st = p['permute']['also'][1]['offset']
        x[st + 5] ^= 1
        fix_checksum(x, model)
        code, rep = run('--model', model, '-i', write(self.path('x.bin'), x), '--check', '--json')
        self.assertEqual(rep['patches']['musicorder']['state'], 'mismatch')

    def test_sector_size(self):
        self.assertEqual(patch.sector(bytes(patch.MODELS['55g']['part_size'])), 0x800)
        self.assertEqual(patch.sector(bytes(patch.MODELS['5g']['part_size'])), 0x200)


if __name__ == '__main__':
    unittest.main()
