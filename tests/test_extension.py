"""The iPod Video's extension (scripts/extension.py) and writing a layout change (write_fd.plan +
write_sectors), on synthetic partitions: an image directory, an osos with only the words and the
resource structure the extension checks, random bytes for the other images. No Apple code."""
import io, os, random, struct, tempfile, unittest
from contextlib import redirect_stdout

from helpers import write_sectors  # noqa: F401  (puts scripts/ on sys.path)
import extension as X
import write_fd

LAYOUTS = {   # model: partition size, sector, osos devoffset, Apple's osos length, rsrc/aupd/hibe lengths
    '5g': (0x4000000, 0x200, 0x4400, 0x735A00, (0x500000, 0x106400, 0x2000800)),
    '55g': (0xA000000, 0x800, 0x4800, 0x736000, (0x500800, 0x106800, 0x2000800)),
}
STOCK_ROWS = {'Menu': 40, 'Str ': 991, 'TCmd': 1, 'View': 619}


def synthetic(model, unlisted=0, seed=1, hibe=True):
    """A partition the extension accepts. unlisted: bytes of data after hibe (the 5G has ~17 MB); hibe:
    False as on a freshly restored iPod (no hibernation image yet)."""
    size, sec, devoff, olen, lens = LAYOUTS[model]
    rnd = random.Random(seed)
    buf = bytearray(size)
    buf[0x100:0x104] = b']ih['
    struct.pack_into('<IHH', buf, 0x104, 0x4000, 0, 3)
    start = devoff + sec
    osos = bytearray(rnd.randbytes(olen))
    osos[X.OLD_MARKER:] = X.MARKER + bytes(olen - X.OLD_MARKER - 4)
    for o, v in X.APPLE_WORDS.items():
        if not X.ROOT <= o < X.ROOT + 12 + 16 * 8:     # (the resource root is written below)
            struct.pack_into('<I', osos, o, v)
    R = X.ROOT
    struct.pack_into('<III', osos, R, 3, 0x6854, 8)
    rels = {'BMap': 0x8C, 'Bits': 0x1370, 'LDTm': 0x137C, 'Menu': 0x1388, 'Str ': 0x1568, 'TCmd': 0x43DC,
            'Type': 0x43E8, 'View': 0x4B50}
    for i, tag in enumerate(rels):
        n = STOCK_ROWS.get(tag, 1)
        struct.pack_into('<4sIII', osos, R + 12 + 16 * i, tag[::-1].encode(), n, 0, rels[tag])
        at = R + rels[tag]
        for k in range(n):
            key, off, sz = (0x2380, 0x100, 64) if tag == 'TCmd' else (0x1000 + k, 0x200 + 8 * k, 8)
            struct.pack_into('<III', osos, at + 12 * k, key, off, sz)
    buf[start:start + olen] = osos
    pos = start + olen                      # rsrc's directory offset
    entries = [('osos', devoff, olen)]
    for typ, ln in zip(('rsrc', 'aupd', 'hibe') if hibe else ('rsrc', 'aupd'), lens):
        buf[pos + sec:pos + sec + ln] = rnd.randbytes(ln)
        entries.append((typ, pos, ln))
        pos = -(-(pos + sec + ln) // sec) * sec + sec
    if unlisted:
        buf[pos:pos + unlisted] = rnd.randbytes(unlisted)
    for i, (typ, d, ln) in enumerate(entries):
        e = X.ENTRY + 40 * i
        buf[e:e + 4] = b'!ATA'
        buf[e + 4:e + 8] = typ.encode()[::-1]
        struct.pack_into('<II', buf, e + 12, d, ln)
    struct.pack_into('<I', buf, X.ENTRY + 28, X.osos_sum(buf, start, olen))
    return bytes(buf)


def synthetic_4g(seed=2, unlisted=0x200000):
    """A partition the 4G profile accepts: its words and resource root (7 tags) in random bytes, the word
    Apple has between osos's end and aupd's sector, aupd, then older data (as on a real 4G) and zeros."""
    P = next(p for p in X.PROFILES if p.name == '4g')
    rnd = random.Random(seed)
    buf = bytearray(P.part_size)
    buf[0x100:0x104] = b']ih['
    struct.pack_into('<IHH', buf, 0x104, 0x4000, 0, 3)
    devoff, start = 0x4400, 0x4600
    osos = bytearray(rnd.randbytes(P.apple_len))
    R = P.root
    struct.pack_into('<III', osos, R, 3, 0x34E4, 7)
    rels = {'BMap': 0x7C, 'LDTm': 0x4E4, 'Menu': 0x4F0, 'Str ': 0x61C, 'TCmd': 0x1FE4, 'Type': 0x206C, 'View': 0x2590}
    counts = {'BMap': 94, 'Menu': 25, 'Str ': 550, 'TCmd': 1, 'View': 327}
    for i, tag in enumerate(rels):
        n = counts.get(tag, 1)
        struct.pack_into('<4sIII', osos, R + 12 + 16 * i, tag[::-1].encode(), n, 0, rels[tag])
        for k in range(n):
            key, off, sz = (0x2380, 0x100, 64) if tag == 'TCmd' else (0x1000 + k, 0x200 + 8 * k, 8)
            struct.pack_into('<III', osos, R + rels[tag] + 12 * k, key, off, sz)
    for o, v in P.words.items():
        struct.pack_into('<I', osos, o, v)
    buf[start:start + P.apple_len] = osos
    struct.pack_into('<I', buf, start + P.next_off - 4, 0x00357008)       # Apple's word after osos
    aupd = start + P.next_off
    ln = 0x109448
    buf[aupd + 0x200:aupd + 0x200 + ln] = rnd.randbytes(ln)
    end = -(-(aupd + 0x200 + ln) // 0x200) * 0x200
    buf[end + 0x200:end + 0x200 + unlisted] = rnd.randbytes(unlisted)    # older data after a gap
    for i, (typ, d, l) in enumerate((('osos', devoff, P.apple_len), ('aupd', aupd, ln))):
        e = X.ENTRY + 40 * i
        buf[e:e + 4] = b'!ATA'
        buf[e + 4:e + 8] = typ.encode()[::-1]
        struct.pack_into('<II', buf, e + 12, d, l)
    struct.pack_into('<I', buf, X.ENTRY + 28, X.osos_sum(buf, start, P.apple_len))
    return bytes(buf)


class Sums(unittest.TestCase):
    def test_byte_sum_equals_sum(self):
        """byte_sum (zlib.adler32 in 256-byte pieces) is exactly sum() mod 2**32: all 0xFF (the largest
        piece sums), random data, odd lengths and offsets, more than 2**32 in total, and empty."""
        rnd = random.Random(7)
        data = bytes(rnd.randrange(256) for _ in range(70000))
        for buf in (b'\xff' * 100003, data, bytearray(data), b'', b'\x01'):
            for start, length in ((0, None), (3, 1000), (255, 257), (1, len(buf) - 2)):
                want = sum(buf[start:] if length is None else buf[start:start + length]) & 0xFFFFFFFF
                self.assertEqual(X.byte_sum(buf, start, length), want, (len(buf), start, length))
        big = b'\xff' * (17 << 20)                   # 17 MiB of 0xFF: over 2**32, wraps
        self.assertEqual(X.byte_sum(big), (255 * len(big)) & 0xFFFFFFFF)

    def test_xor_bytes(self):
        rnd = random.Random(8)
        a = bytes(rnd.randrange(256) for _ in range(5000))
        b = bytes(rnd.randrange(256) for _ in range(4000)) + b'\0' * 3
        self.assertEqual(X.xor_bytes(a, b), bytes(x ^ y for x, y in zip(a, b)))
        self.assertEqual(X.xor_bytes(b'\x00\xff', b'\xff\xff'), b'\xff\x00')   # leading/trailing zeros kept
        self.assertEqual(X.xor_bytes(b'', b'ab'), b'')


class Extension(unittest.TestCase):
    def test_round_trip(self):
        for model, unlisted in (('5g', 0), ('5g', 0x10C0000), ('55g', 0)):
            with self.subTest(model=model, unlisted=unlisted):
                base = synthetic(model, unlisted)
                ext = X.extend(base, {'exp-layout'})
                self.assertTrue(X.is_extended(ext))
                self.assertFalse(X.is_extended(base))
                self.assertEqual(X.verify(ext), {'exp-layout'})
                self.assertEqual(X.strip(ext), base)
                self.assertEqual(X.strip(base), base)
                # the moved data is the same bytes, one shift further
                off, ln, shift = X.moved_block(ext)
                boff, bln, bshift = X.moved_block(base)
                self.assertEqual((ln, bshift, shift), (bln, shift, X.OSOS_LEN - LAYOUTS[model][3]))
                self.assertEqual(ext[off:off + ln], base[boff:boff + bln])
                # resources read through the new directories are the same
                lay = X.layout(ext)
                eo, bo = ext[lay['start']:lay['start'] + X.OSOS_LEN], base[lay['start']:lay['start'] + LAYOUTS[model][3]]
                self.assertEqual(X.resource(eo, 'TCmd', 0x2380), X.resource(bo, 'TCmd', 0x2380))
                for tag in X.RESOURCE_TAGS:
                    a = [(k, bytes(bo[o:o + s])) for k, o, s in X.resource_dirs(bo)[tag][2]]
                    b = [(k, bytes(eo[o:o + s])) for k, o, s in X.resource_dirs(eo)[tag][2]]
                    self.assertEqual(a, b, tag)
                self.assertGreaterEqual(X.resource_dirs(eo)['TCmd'][1], X.EXT_START)

    def test_data_after_a_gap_stays_put(self):
        """Like a 5.5G with old FAT leftovers far after hibe: only the images move (into the zeros
        right after them), the leftovers are never touched."""
        base = bytearray(synthetic('55g'))
        off, ln, shift = X.moved_block(bytes(base))
        far = off + ln + 0x100000
        base[far:] = random.Random(7).randbytes(len(base) - far)       # data up to the very end
        base = bytes(base)
        off2, ln2, _ = X.moved_block(base)
        self.assertEqual(ln2, ln)
        ext = X.extend(base, {'exp-layout'})
        self.assertEqual(ext[far:], base[far:])
        self.assertEqual(X.strip(ext), base)

    def test_without_hibernation_image(self):
        for model in ('5g', '55g'):
            with self.subTest(model=model):
                base = synthetic(model, hibe=False)
                ext = X.extend(base, {'exp-layout'})
                self.assertEqual(X.strip(ext), base)
                self.assertTrue(X.is_current(ext))
                self.assertEqual([t for t, *_ in X.directory(ext)], ['osos', 'rsrc', 'aupd'])

    def test_hibernation_image_made_after_the_extension(self):
        """A fresh iPod with the extension makes its hibernation image later, after the (moved) aupd:
        taking the extension off moves it back with everything else, contents unchanged."""
        size, sec, devoff, olen, lens = LAYOUTS['55g']
        base = synthetic('55g', hibe=False)
        ext = bytearray(X.extend(base, {'exp-layout'}))
        d = X.directory(ext)
        _, _, a_dev, a_len = d[2]
        h_dev = -(-(a_dev + sec + a_len) // sec) * sec + sec            # right after aupd, as the iPod does
        hibe = random.Random(9).randbytes(lens[2])
        ext[h_dev + sec:h_dev + sec + len(hibe)] = hibe
        e = X.ENTRY + 40 * 3
        ext[e:e + 4] = b'!ATA'
        ext[e + 4:e + 8] = b'ebih'
        struct.pack_into('<II', ext, e + 12, h_dev, len(hibe))
        ext = bytes(ext)
        self.assertEqual(X.verify(ext), {'exp-layout'})                 # intact
        self.assertFalse(X.is_current(ext))                             # header older than the image
        plain = X.strip(ext)
        dd = X.directory(plain)
        self.assertEqual([t for t, *_ in dd], ['osos', 'rsrc', 'aupd', 'hibe'])
        shift = X.OSOS_LEN - olen
        self.assertEqual(dd[3][2], h_dev - shift)
        self.assertEqual(plain[dd[3][2] + sec:dd[3][2] + sec + len(hibe)], hibe)
        e3 = X.ENTRY + 40 * 3                                           # (except hibe's new directory entry)
        self.assertEqual(plain[:e3] + plain[e3 + 40:dd[3][2]], base[:e3] + base[e3 + 40:dd[3][2]])
        again = X.extend(plain, {'exp-layout'})                         # Apply: a current header again
        self.assertTrue(X.is_current(again))
        self.assertEqual(X.strip(again), plain)

    def test_build_is_deterministic(self):
        base = synthetic('5g')
        self.assertEqual(X.extend(base, {'exp-layout'}), X.extend(base, {'exp-layout'}))

    def test_refusals(self):
        base = synthetic('5g', 0x10C0000)
        ext = X.extend(base, {'exp-layout'})
        lay = X.layout(ext)
        h = lay['start'] + X.EXT_START

        def damaged(at, xor=1):
            b = bytearray(ext)
            b[at] ^= xor
            struct.pack_into('<I', b, X.ENTRY + 28, X.osos_sum(b, lay['start'], X.OSOS_LEN))
            return bytes(b)

        with self.assertRaises(X.ExtensionError):
            X.extend(ext, {'exp-layout'})                               # already has one
        with self.assertRaises(X.ExtensionError):
            X.extend(base, {'no-such-feature'})
        full = bytearray(base)                                          # no free space to move into
        off, ln, _ = X.moved_block(base)
        full[off + ln:] = random.Random(5).randbytes(len(full) - off - ln)
        with self.assertRaises(X.ExtensionError):
            X.extend(bytes(full), {'exp-layout'})
        for at, what in ((h, 'magic'), (h + 4, 'version'), (h + 28 + 4, 'Apple value in the header'),
                         (h + 28 + 8, 'new value in the header'), (h + 24 + 1, 'moved length in the header'), (lay['start'] + X.PAYLOAD + 5, 'payload'),
                         (lay['start'] + 0xE8, 'an in-place word')):
            with self.subTest(what):
                with self.assertRaises(X.ExtensionError):
                    X.strip(damaged(at))
        bad = bytearray(ext)
        bad[lay['start'] + 0x1000] ^= 1                                  # checksum no longer valid
        with self.assertRaises(X.ExtensionError):
            X.strip(bytes(bad))
        wrong = bytearray(base)
        struct.pack_into('<I', wrong, X.ENTRY + 16, 0x735000)           # wrong osos length
        with self.assertRaises(X.ExtensionError):
            X.extend(bytes(wrong), {'exp-layout'})
        other = bytearray(base)                                         # another firmware build
        st = X.layout(base)['start']
        struct.pack_into('<I', other, st + 0xE8, 0x7358C8)
        struct.pack_into('<I', other, X.ENTRY + 28, X.osos_sum(other, st, LAYOUTS['5g'][3]))
        with self.assertRaises(X.ExtensionError):
            X.extend(bytes(other), {'exp-layout'})
        # a byte changed after the used part (not loaded as code or data; not in the payload checksum):
        # intact, but not what this Clickwheel builds, so 'outdated' and rebuilt by the next Apply
        b = bytearray(ext)
        lo = lay['start'] + X.resource_dirs(ext[lay['start']:lay['start'] + X.OSOS_LEN])['TCmd'][1]
        self.assertTrue(lo < lay['start'] + X.read_header(ext[lay['start']:lay['start'] + X.OSOS_LEN])['end'])
        b[lay['start'] + X.read_header(ext[lay['start']:])['end'] + 8] ^= 1     # in the zeros after the end
        struct.pack_into('<I', b, X.ENTRY + 28, X.osos_sum(b, lay['start'], X.OSOS_LEN))
        self.assertEqual(X.verify(bytes(b)), {'exp-layout'})
        self.assertFalse(X.is_current(bytes(b)))
        self.assertTrue(X.is_current(ext))


class LayoutWrites(unittest.TestCase):
    """write_fd.plan() + write_sectors.apply() against a file standing in for the partition."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dev = os.path.join(self.tmp.name, 'device')

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, model, device, a, b, interrupt=None):
        write_fd.SEC = LAYOUTS[model][1]
        with open(self.dev, 'wb') as f:
            f.write(device)
        fd = os.open(self.dev, os.O_RDWR)
        out = io.StringIO()
        order = []
        real = os.pwrite

        def pwrite(f, data, off):
            order.append(off)
            if interrupt is not None and len(order) > interrupt:
                raise SystemExit('WRITE FAILED (simulated)')
            return real(f, data, off)
        try:
            with redirect_stdout(out):
                limit, cap, last = write_fd.plan(model, a, b, 'FROM', 'TO')
                os.pwrite = pwrite
                try:
                    write_sectors.apply(fd, a, b, limit, 'FROM', 'TO', LAYOUTS[model][1], cap, last)
                finally:
                    os.pwrite = real
            code = 0
        except SystemExit as e:
            code = e.code
        finally:
            os.close(fd)
        with open(self.dev, 'rb') as f:
            return code, out.getvalue(), f.read(), order

    def test_on_and_off(self):
        for model, unlisted in (('5g', 0x10C0000), ('55g', 0)):
            with self.subTest(model=model):
                base = synthetic(model, unlisted)
                ext = X.extend(base, {'exp-layout'})
                code, out, dev, order = self.write(model, base, base, ext)
                self.assertEqual(code, 0, code)
                self.assertEqual(dev, ext)
                self.assertIn('layout change', out)
                self.assertEqual(order[-1], X.ENTRY // LAYOUTS[model][1] * LAYOUTS[model][1],
                                 'the image directory is written last')
                code, out, dev, order = self.write(model, ext, ext, base)
                self.assertEqual(code, 0, code)
                self.assertEqual(dev, base)

    def test_interrupted_layout_change_is_finished_by_the_next_run(self):
        base = synthetic('5g', 0x10C0000)
        ext = X.extend(base, {'exp-layout'})
        code, out, half, _ = self.write('5g', base, base, ext, interrupt=10)
        self.assertIn('WRITE FAILED', str(code))
        self.assertNotEqual(half, base)
        self.assertNotEqual(half, ext)
        code, out, dev, _ = self.write('5g', half, base, ext)      # Apply again (pending.bin)
        self.assertEqual(code, 0, code)
        self.assertEqual(dev, ext)

    def test_other_changes_ride_along_only_in_osos(self):
        base = synthetic('5g', 0x10C0000)
        ext = X.extend(base, {'exp-layout'})
        sneaky = bytearray(ext)                     # one byte of hibe changed besides the move
        off, ln, _ = X.moved_block(ext)
        sneaky[off + ln - 100] ^= 1
        code, out, dev, _ = self.write('5g', base, base, bytes(sneaky))
        self.assertIn('ABORT', f'{code} {out}')
        self.assertEqual(dev, base, 'nothing may be written')

    def test_same_layout_writes_are_small_and_never_touch_hibe(self):
        base = synthetic('5g', 0x10C0000)
        ext = X.extend(base, {'exp-layout'})
        st = X.layout(base)['start']
        changed = bytearray(base)
        changed[st + 0x1000] ^= 1                    # an osos byte (a patch)
        struct.pack_into('<I', changed, X.ENTRY + 28, X.osos_sum(changed, st, LAYOUTS['5g'][3]))
        ext2 = X.extend(bytes(changed), {'exp-layout'})
        code, out, dev, order = self.write('5g', ext, ext, ext2)
        self.assertEqual(code, 0, code)
        self.assertEqual(dev, ext2)
        self.assertNotIn('layout change', out)
        self.assertLess(len(order), 10)
        hibe = bytearray(ext)                       # a change in hibe alone is refused
        off, ln, _ = X.moved_block(ext)
        hibe[off + ln - 100] ^= 1
        code, out, dev, _ = self.write('5g', ext, ext, bytes(hibe))
        self.assertIn('ABORT', f'{code} {out}')
        self.assertEqual(dev, ext)


class Extension4G(unittest.TestCase):
    """The iPod 4G 3.1.1's profile: osos not sector-aligned (a word of Apple's after it stays put), aupd
    the only image after it, its own words and resource root."""

    def test_round_trip_keeps_apples_word_after_osos(self):
        base = synthetic_4g()
        lay = X.layout(base)
        self.assertEqual(lay['profile'].name, '4g')
        ext = X.extend(base, {'exp-layout'})
        L = X.layout(ext)
        self.assertTrue(L['extended'])
        self.assertEqual([(t, d, l) for t, _, d, l in L['dir']][0], ('osos', 0x4400, 0x380000))
        self.assertEqual(X.strip(ext), base)
        self.assertTrue(X.is_current(ext))
        self.assertEqual(X.verify(ext), {'exp-layout'})
        p = L['profile']
        self.assertEqual(struct.unpack_from('<I', ext, L['start'] + p.next_off - 4)[0], 0x00357008)
        # the startup words point at the new marker, the end after it, Apple's marker is cleared
        osos = ext[L['start']:L['start'] + p.osos_len]
        h = X.read_header(osos)
        marker = h['end'] - 4
        self.assertEqual(osos[marker:marker + 4], X.MARKER)
        for o in (0x2E8, 0x4A8):
            self.assertEqual(struct.unpack_from('<I', osos, o)[0], 0x04000000 + marker)
        self.assertEqual(struct.unpack_from('<I', osos, 0xE8)[0], h['end'])
        self.assertEqual(osos[0x356F10:0x356F14], bytes(4))
        self.assertLess(h['end'], p.data_limit - 0x10000)
        # aupd moved, its bytes the same
        off, ln, shift = X.moved_block(ext)
        boff, bln, _ = X.moved_block(base)
        self.assertEqual((ln, shift), (bln, 0x380000 - p.next_off))
        self.assertEqual(ext[off:off + ln], base[boff:boff + bln])

    def test_only_its_features_and_apples_words(self):
        base = synthetic_4g()
        with self.assertRaises(X.ExtensionError):             # (the dark mode's pictures: the iPod Video's)
            X.extend(base, {'exp-darkbg'})
        wrong = bytearray(base)
        struct.pack_into('<I', wrong, 0x4600 + 0x2E8, 0x04356F14)                # not Apple's word
        struct.pack_into('<I', wrong, X.ENTRY + 28, X.osos_sum(wrong, 0x4600, 0x356F14))
        with self.assertRaises(X.ExtensionError):
            X.extend(bytes(wrong), {'exp-layout'})

    def test_layout_change_written_and_back(self):
        base = synthetic_4g()
        ext = X.extend(base, {'exp-layout'})
        with tempfile.TemporaryDirectory() as tmp:
            dev = os.path.join(tmp, 'device')
            for a, b in ((base, ext), (ext, base)):
                write_fd.SEC = 0x200
                with open(dev, 'wb') as f:
                    f.write(a)
                fd = os.open(dev, os.O_RDWR)
                try:
                    with redirect_stdout(io.StringIO()) as out:
                        limit, cap, last = write_fd.plan('4g', a, b, 'FROM', 'TO')
                        write_sectors.apply(fd, a, b, limit, 'FROM', 'TO', 0x200, cap, last)
                finally:
                    os.close(fd)
                self.assertIn('layout change', out.getvalue())
                with open(dev, 'rb') as f:
                    self.assertTrue(f.read() == b, 'the device file does not hold the target')


if __name__ == '__main__':
    unittest.main()
