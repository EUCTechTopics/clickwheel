"""Apple's original pictures on the iPod and the Mac (scripts/originals.py, patch.py --originals-also).

Temporary folders stand in for the iPod's music volume; nothing here touches a device. Synthetic
firmware gets a made-up "Apple" picture whose sha256 is registered as Apple's for the test; the round
trips through the real pictures (including the encrypted boot logo) run on a 5.5G dump when there is
one on this Mac.
"""
import copy, hashlib, io, json, os, random, stat, struct, sys, tempfile, unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # (also when run on its own)
from helpers import ROOT, bmp, patch, run, synth, write  # noqa: E402
import originals  # noqa: E402

MODEL = 'photo'
BACKUP_55G = os.path.join(ROOT, 'firmware', 'ipod55g_fw_backup.bin')


class Originals(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.saved = copy.deepcopy(patch.MODELS)
        p = patch.MODELS[MODEL]['patches']['dnd']
        f = p['picture']
        n = f['height'] * f['row_bytes']
        self.apple = bytes(random.Random(1).randrange(256) for _ in range(n))
        self.custom = bytes(random.Random(2).randrange(256) for _ in range(n))
        f['original_sha256'] = hashlib.sha256(self.apple).hexdigest()
        self.p = p
        self.mac = self.path('mac')
        self.ipod = self.path('ipod')            # (stands in for <volume>/.clickwheel/originals)

    def tearDown(self):
        patch.MODELS.clear()
        patch.MODELS.update(self.saved)
        for root, dirs, files in os.walk(self.tmp.name):
            for d in dirs:
                os.chmod(os.path.join(root, d), 0o755)
        self.tmp.cleanup()

    def path(self, name):
        return os.path.join(self.tmp.name, name)

    def firmware(self, pixels):
        """Synthetic photo firmware with the DnD picture (its header and these pixels)."""
        buf = synth(MODEL)
        f = self.p['picture']
        hdr = struct.pack('<IIHHII', f['height'], f['width'], f['row_bytes'], f['bpp'], 0, len(pixels))
        buf[f['header']:f['header'] + len(hdr)] = hdr
        o = f['header'] + len(hdr)
        buf[o:o + len(pixels)] = pixels
        self.assertEqual(patch.picture_region(buf, self.p), (o, len(pixels)))
        return write(self.path('ipod.bin'), buf)

    def put(self, folder, data):
        os.makedirs(folder, exist_ok=True)
        write(patch.original_file(folder, MODEL, 'dnd'), data)

    def got(self, folder):
        return patch.saved_original([folder], MODEL, 'dnd', self.p)

    def sync(self, fw, ipod=True, write=True):
        return originals.run(MODEL, fw, self.mac, self.ipod if ipod else None, write=write)

    def test_from_the_firmware_to_both(self):
        fw = self.firmware(self.apple)
        rep = self.sync(fw, write=False)                       # status: nothing written
        self.assertEqual(rep['patches']['dnd'], {'ipod': False, 'mac': False, 'firmware': True})
        self.assertFalse(os.path.exists(self.ipod))
        rep = self.sync(fw)
        self.assertTrue(rep['ok'], rep)
        self.assertEqual(rep['patches']['dnd'], {'ipod': True, 'mac': True, 'firmware': True})
        self.assertEqual((self.got(self.ipod), self.got(self.mac)), (self.apple, self.apple))
        self.assertTrue(os.path.exists(os.path.join(self.ipod, 'README.txt')))
        self.assertEqual(self.sync(fw)['copied'], [], 'a second sync copies nothing')

    def test_copies_between_the_ipod_and_the_mac(self):
        fw = self.firmware(self.custom)                        # (the iPod shows its own picture)
        self.put(self.mac, self.apple)                         # an older Clickwheel: only on the Mac
        rep = self.sync(fw)
        self.assertEqual(rep['copied'], ['dnd -> ipod'])
        self.assertEqual(self.got(self.ipod), self.apple)
        os.remove(patch.original_file(self.mac, MODEL, 'dnd'))  # another Mac: only on the iPod
        rep = self.sync(fw)
        self.assertEqual(rep['copied'], ['dnd -> mac'])
        self.assertEqual(rep['patches']['dnd'], {'ipod': True, 'mac': True, 'firmware': False})

    def test_a_damaged_file_is_never_used(self):
        fw = self.firmware(self.custom)
        self.put(self.ipod, self.apple[:-1] + b'\0')
        rep = self.sync(fw)
        self.assertEqual(rep['patches']['dnd'], {'ipod': False, 'mac': False, 'firmware': False})
        self.assertEqual(rep['copied'], [])
        self.put(self.mac, self.apple)                         # a good copy replaces the damaged one
        self.sync(fw)
        self.assertEqual(self.got(self.ipod), self.apple)

    def test_missing_everywhere(self):
        fw = self.firmware(self.custom)
        rep = self.sync(fw)
        self.assertTrue(rep['ok'])
        self.assertEqual(rep['patches']['dnd'], {'ipod': False, 'mac': False, 'firmware': False})
        self.assertFalse(os.path.exists(self.ipod), 'nothing to save: no folder made')

    def test_read_only_ipod(self):
        fw = self.firmware(self.apple)
        os.makedirs(self.ipod)
        os.chmod(self.ipod, stat.S_IRUSR | stat.S_IXUSR)
        rep = self.sync(fw)
        self.assertFalse(rep['ok'])
        self.assertIn('cannot save on the iPod', rep['errors'][0])
        self.assertEqual(rep['patches']['dnd'], {'ipod': False, 'mac': True, 'firmware': True})
        self.assertEqual(os.listdir(self.ipod), [], 'no partial file')

    def test_only_a_mounted_volume(self):
        with self.assertRaises(ValueError):
            originals.ipod_folder(self.tmp.name)
        out = io.StringIO()
        with redirect_stdout(out):
            code = originals.main(['sync', '--model', MODEL, '-i', self.firmware(self.apple),
                                   '--mac', self.mac, '--ipod', self.path('not-mounted')])
        self.assertEqual(code, 1)
        self.assertIn('not a mounted volume', json.loads(out.getvalue())['errors'][0])
        self.assertFalse(os.path.exists(self.path('not-mounted')))
        self.assertEqual(originals.ipod_folder('/'), '/.clickwheel/originals')

    def test_save_original_refuses_other_pictures(self):
        with self.assertRaises(ValueError):
            patch.save_original(self.mac, MODEL, 'dnd', self.p, self.custom)
        self.assertTrue(patch.save_original(self.mac, MODEL, 'dnd', self.p, self.apple))
        self.assertFalse(patch.save_original(self.mac, MODEL, 'dnd', self.p, self.apple), 'already there')
        self.assertEqual(sorted(os.listdir(self.mac)), [f'{MODEL}-dnd.bin'])


@unittest.skipUnless(os.path.exists(BACKUP_55G), 'no 5.5G dump on this Mac')
class OnAnotherMac(unittest.TestCase):
    """Own pictures put on with one Mac's folder, switched off with only the iPod's copy (an empty
    folder on the new Mac): Apple's pictures come back byte for byte."""

    def test_switch_off_with_only_the_ipods_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            first_mac, new_mac, ipod = (os.path.join(tmp, d) for d in ('mac1', 'mac2', 'ipod'))
            logo, dnd = os.path.join(tmp, 'logo.bmp'), os.path.join(tmp, 'dnd.bmp')
            bmp(logo, 62, 78)
            bmp(dnd, 100, 100)
            on = os.path.join(tmp, 'on.bin')
            code, rep = run('--model', '55g', '-i', BACKUP_55G, '-o', on, '--originals', first_mac,
                            '--logo-image', logo, '--dnd', dnd, '--json')
            self.assertEqual(code, 0, rep)
            # Apply on the first Mac: the iPod gets Apple's pictures (here from the first Mac's folder)
            rep = originals.run('55g', on, first_mac, ipod)
            self.assertEqual({n: rep['patches'][n] for n in ('logo', 'dnd')},
                             {n: {'ipod': True, 'mac': True, 'firmware': False} for n in ('logo', 'dnd')})
            self.assertEqual(rep['patches']['exp-darkbg'], {'ipod': True, 'mac': True, 'firmware': True})
            # the new Mac: nothing in its own folder; the check finds the iPod's copies
            code, rep = run('--model', '55g', '-i', on, '--originals', new_mac, '--check', '--json')
            self.assertEqual([rep['patches'][n]['original_available'] for n in ('logo', 'dnd')], [False, False])
            code, rep = run('--model', '55g', '-i', on, '--originals', new_mac, '--originals-also', ipod, '--check', '--json')
            self.assertEqual([rep['patches'][n]['original_available'] for n in ('logo', 'dnd')], [True, True])
            off = os.path.join(tmp, 'off.bin')
            code, rep = run('--model', '55g', '-i', on, '-o', off, '--originals', new_mac, '--exact', '--json')
            self.assertNotEqual(code, 0, 'without the iPod\'s copies it cannot put Apple\'s back')
            self.assertIn('not saved', rep['error'])
            originals.run('55g', on, new_mac, ipod)            # Apply on the new Mac: iPod -> Mac first
            code, rep = run('--model', '55g', '-i', on, '-o', off, '--originals', new_mac, '--exact', '--json')
            self.assertEqual(code, 0, rep)
            with open(off, 'rb') as a, open(BACKUP_55G, 'rb') as b:
                x, y = bytearray(a.read()), bytearray(b.read())
            flag = patch.MODELS['55g']['aupd_flashed']      # (a logo change resets it on purpose)
            x[flag:flag + 4] = y[flag:flag + 4] = bytes(4)
            self.assertTrue(x == y, 'Apple\'s pictures back byte for byte')


if __name__ == '__main__':
    unittest.main()
