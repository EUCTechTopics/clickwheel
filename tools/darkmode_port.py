#!/usr/bin/env python3
"""Rebuild the tables in scripts/darkmode.py: port an iPodWizard theme's layout and font changes to 1.3.

    python3 -I tools/darkmode_port.py STOCK_121 THEME STOCK_13 > scripts/darkmode_tables.txt

STOCK_121 and STOCK_13 are Apple's iPod Video firmware files (Firmware-25.6.2.1 from iPod_25.1.2.1.ipsw,
Firmware-25.6.3 from iPod_25.1.3.ipsw); THEME is a theme's firmware image made from 1.2.1 (2048-byte
layout, osos at 0x5000). Reads files only. Prints the GRADIENT, TEXT_FLAGS(_APPLE) and WORDS tables.

How: the main resource block of osos (u32 3, length, section count; 16-byte sections type/count/flag/
start; 12-byte rows id/unk/offset/size) is read from all three. Resources of 1.2.1 and 1.3 are paired
by their order and content (Views by their elements' tags and sizes, since IDs inside them differ).
Every 32-bit word the theme changes in a Type or View is carried over when the 1.3 word equals the
1.2.1 word; when they differ only by a resource ID, the theme's ID is translated to 1.3's. Views that
have no 1.3 partner get the two rules that cover nearly all of the theme's changes: Apple's gradient
becomes the accent, and text elements' flags become 0x0C.
"""
import difflib
import struct
import sys

GRADIENT = bytes.fromhex('2864d0ff5898e8ff')
TAGS = {b' rtS', b'paMB', b'uneM', b'epyT', b'weiV', b'dmCT', b'enoN', b'mTDL', b'stiB'}


def osos(path):
    d = open(path, 'rb').read()
    return d[0x5000:0x5000 + struct.unpack_from('<I', d, 0x4210)[0]]


def main_block(o):
    """The last (main) resource block: ({(tag, id): (offset, size)}, {tag: [ids in order]})."""
    found = None
    i = 0
    while i < len(o) - 16:
        z, ln, ns = struct.unpack_from('<III', o, i)
        if z == 3 and 0 < ln < 0xFFFF and 0 < ns < 50 and o[i + 12:i + 16] in TAGS:
            secs = [struct.unpack_from('<4sIII', o, i + 12 + 16 * k) for k in range(ns)]
            data = i + 12 + 16 * ns + 12 * sum(s[1] for s in secs)
            res, order = {}, {}
            for t, n, _, st in secs:
                tag = t[::-1].decode()
                order[tag] = []
                for x in range(n):
                    rid, _, off, size = struct.unpack_from('<hHII', o, i + st + 12 * x)
                    res[(tag, rid)] = (data + off, size)
                    order[tag].append(rid)
            found = (res, order)
            i = data
            continue
        i += 4
    return found


def elems(v):
    n = struct.unpack_from('<I', v, 0)[0]
    p, out = 4, []
    for _ in range(n):
        size = struct.unpack_from('<I', v, p)[0]
        out.append((p, v[p:p + size + 4]))
        p += size + 4
    return out


def tag(e):
    return e[8:12][::-1].decode('latin1')


def pair(a, ra, oa, b, rb, ob, kind, key):
    get = lambda o, r, k: key(o[r[(kind, k)][0]:][:r[(kind, k)][1]])
    la = [get(a, ra, k) for k in oa[kind]]
    lb = [get(b, rb, k) for k in ob[kind]]
    m = {}
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, la, lb, autojunk=False).get_opcodes():
        if op == 'equal' or (op == 'replace' and i2 - i1 == j2 - j1):
            m.update(zip(oa[kind][i1:i2], ob[kind][j1:j2]))
    return m


def port(stock, theme, new):
    (rs, os_), (rt, _), (rn, on) = main_block(stock), main_block(theme), main_block(new)
    get = lambda o, r, k: o[r[k][0]:r[k][0] + r[k][1]]
    shape = lambda d: tuple((tag(e), len(e)) for _, e in elems(d))
    ids = {'View': pair(stock, rs, os_, new, rn, on, 'View', shape),
           'Type': pair(stock, rs, os_, new, rn, on, 'Type', lambda d: d),
           'BMap': pair(stock, rs, os_, new, rn, on, 'BMap', lambda d: d)}
    edits, skipped = {}, []

    def put(off, old, nw):
        assert new[off:off + 4] == old
        if old != nw:
            edits[off] = (old, nw)

    def word(x, y, z):
        """1.2.1 word x, theme word y, 1.3 word z -> the new 1.3 word, or None."""
        if z == x:
            return y
        out = bytearray(z)
        for h in (0, 2):
            xh, yh, zh = (struct.unpack_from('<h', w, h)[0] for w in (x, y, z))
            if xh == yh:
                continue
            if xh == zh:
                struct.pack_into('<h', out, h, yh)
                continue
            for kind in ('Type', 'BMap', 'View'):
                if ids[kind].get(xh) == zh and (yh in ids[kind] or yh == 0):
                    struct.pack_into('<h', out, h, ids[kind].get(yh, 0))
                    break
            else:
                return None
        return bytes(out)

    for (kind, rid), (o, size) in rs.items():
        if kind not in ('Type', 'View'):
            continue
        a, b = stock[o:o + size], get(theme, rt, (kind, rid))
        if a == b:
            continue
        if rid not in ids[kind]:
            skipped.append((kind, rid))
            continue
        no, _ = rn[(kind, ids[kind][rid])]
        c = get(new, rn, (kind, ids[kind][rid]))
        parts = [(0, a, b, c)] if kind == 'Type' else [
            (pc, x, y, z) for (_, x), (_, y), (pc, z) in zip(elems(a), elems(b), elems(c))]
        for pc, x, y, z in parts:
            for i in range(0, len(x), 4):
                if x[i:i + 4] != y[i:i + 4]:
                    w = word(x[i:i + 4], y[i:i + 4], z[i:i + 4])
                    if w is None:
                        raise SystemExit(f'{kind} {rid}: cannot port the word at +{pc + i}')
                    put(no + pc + i, z[i:i + 4], w)
    # Views without a 1.3 partner: the two general rules (on their 1.3 counterparts, found by position)
    unmapped = set(on['View']) - set(ids['View'].values())
    accent = None
    for k, (o, size) in rt.items():
        if k[0] == 'View':
            for _, e in elems(theme[o:o + size]):
                if len(e) >= 84 and e[76:84] != GRADIENT and e[79] == 0xFF and e[83] == 0xFF:
                    accent = e[76:84]
                    break
        if accent:
            break
    for rid in sorted(unmapped):
        no, size = rn[('View', rid)]
        for pc, z in elems(new[no:no + size]):
            if len(z) >= 84 and z[76:84] == GRADIENT:
                put(no + pc + 76, z[76:80], accent[:4])
                put(no + pc + 80, z[80:84], accent[4:])
                if tag(z) == 'Str ' and len(z) >= 96 and z[92] != 0x0C:
                    put(no + pc + 92, z[92:96], bytes([0x0C]) + z[93:96])
    return edits, skipped


def tables(edits):
    g1 = GRADIENT[:4]
    grad = sorted(o for o, (a, b) in edits.items() if a == g1)
    gs = set(grad) | {o + 4 for o in grad}
    assert all(edits.get(o + 4, (None,))[0] == GRADIENT[4:] for o in grad)
    flags = sorted(o for o, (a, b) in edits.items()
                   if o not in gs and a[1:] == b[1:] and b[0] == 0x0C and a[0] != 0x0C)
    words = sorted((o, a, b) for o, (a, b) in edits.items() if o not in gs and o not in flags)

    def hexlist(xs):
        xs = [f'0x{x:06X}' for x in xs]
        return '\n'.join('    ' + ', '.join(xs[i:i + 10]) + ',' for i in range(0, len(xs), 10))
    old = bytes(edits[o][0][0] for o in flags)
    print(f'GRADIENT = [   # {len(grad)} elements\n{hexlist(grad)}\n]\n')
    print(f'TEXT_FLAGS = [   # {len(flags)} (offset of the flags word)\n{hexlist(flags)}\n]\n')
    print('TEXT_FLAGS_APPLE = bytes.fromhex(\n' +
          '\n'.join(f"    '{old[i:i + 40].hex()}'" for i in range(0, len(old), 40)) + ')\n')
    print(f'WORDS = [   # {len(words)}\n' +
          '\n'.join(f"    (0x{o:06X}, '{a.hex()}', '{b.hex()}')," for o, a, b in words) + '\n]')


if __name__ == '__main__':
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    e, skipped = port(osos(sys.argv[1]), osos(sys.argv[2]), osos(sys.argv[3]))
    print(f'# {len(e)} words; theme resources without a 1.3 partner: {skipped}', file=sys.stderr)
    tables(e)
