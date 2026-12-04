"""Shared helpers for the tests: import the scripts, run patch.py in-process, make synthetic firmware.

Synthetic firmware contains no Apple code: a zero-filled partition with the image directory, an osos
image of the right length, and at each patch location only the few bytes patch.py itself checks for
(the original bytes and their context, as listed in MODELS). That is enough to exercise the checks,
builds, removals and checksums of the byte patches on every model.
"""
import contextlib, copy, io, json, os, struct, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, 'scripts')
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import patch            # noqa: E402  (scripts/patch.py)
import write_sectors    # noqa: E402

# Patches that need Apple's pictures (checked by sha256) can't be synthesised: tested on real dumps.
PICTURE_PATCHES = ('logo', 'dnd')
OSOS_START = {'55g': 0x5000, '1g': 0x4400}   # the others: 0x4600 (the 1G: right at its directory offset)


def byte_patches(model):
    """The byte patches that can all be on together (a patch that 'replaces' another, e.g. albums for
    composers, is tested on its own)."""
    ps = patch.MODELS[model]['patches']
    return [n for n in ps if n not in PICTURE_PATCHES and not ps[n].get('replaces')]


@contextlib.contextmanager
def without_picture_patches():
    """MODELS with only the byte patches, for synthetic firmware (restored afterwards)."""
    saved = copy.deepcopy(patch.MODELS)
    for m in patch.MODELS.values():
        for n in PICTURE_PATCHES:
            m['patches'].pop(n, None)
    try:
        yield
    finally:
        patch.MODELS.clear()
        patch.MODELS.update(saved)


def synth(model, applied=()):
    """A synthetic firmware partition for `model` with the byte patches in `applied` already on."""
    m = patch.MODELS[model]
    sec = m.get('sector', 0x200)
    start = OSOS_START.get(model, 0x4600)
    buf = bytearray(m['part_size'])
    buf[0x100:0x104] = b']ih['
    ver = m.get('dir_version', 3)
    struct.pack_into('<IHH', buf, 0x104, 0x4000, 0, ver)
    buf[patch.ENTRY + 4:patch.ENTRY + 8] = b'soso'
    struct.pack_into('<II', buf, patch.ENTRY + 12, start - (0 if ver == 2 else sec), m['osos_len'])
    # patches that replace another first (their bytes overlap it), then the rest, then replacers that are on
    ps = m['patches']
    replacers = [n for n in ps if n not in PICTURE_PATCHES and ps[n].get('replaces')]
    for n in replacers + byte_patches(model):
        p = ps[n]
        for a, pre, b, post in p['context']:
            buf[a:a + len(pre)] = pre
            buf[b:b + len(post)] = post
        for o, old, new in p['edits']:
            buf[o:o + len(old)] = new if n in applied and n not in replacers else old
    for n in replacers:
        if n in applied:
            for o, old, new in ps[n]['edits']:
                buf[o:o + len(new)] = new
    fix_checksum(buf, model)
    return buf


def fix_checksum(buf, model):
    start = OSOS_START.get(model, 0x4600)
    n = patch.MODELS[model]['osos_len']
    struct.pack_into('<I', buf, patch.CHK_OFF, sum(buf[start:start + n]) & 0xFFFFFFFF)


def run(*args):
    """Run patch.py's main() in-process. Returns (exit code or message, parsed JSON or stdout text)."""
    out = io.StringIO()
    code = 0
    argv = sys.argv
    sys.argv = ['patch.py'] + [str(a) for a in args]
    try:
        with contextlib.redirect_stdout(out):
            patch.main()
    except SystemExit as e:
        code = e.code if e.code is not None else 0
    finally:
        sys.argv = argv
        patch.JSON = False
    text = out.getvalue()
    if '--json' in args and text.strip():
        return code, json.loads(text.strip().splitlines()[-1])
    return code, text


def read(path):
    with open(path, 'rb') as f:
        return f.read()


def write(path, data):
    with open(path, 'wb') as f:
        f.write(data)
    return path


def bmp(path, width, height, bpp=24, top_down=False, pixel=lambda x, y: (x * 4 % 256, y * 3 % 256, (x + y) % 256)):
    """Write a BMP whose pixel (x, y), top row first, is pixel(x, y) = (r, g, b). 16 bpp = RGB555."""
    rb = (width * bpp + 31) // 32 * 4
    rows = []
    for y in range(height):
        row = bytearray()
        for x in range(width):
            r, g, b = pixel(x, y)
            if bpp == 16:
                row += struct.pack('<H', (r >> 3) << 10 | (g >> 3) << 5 | b >> 3)
            else:
                row += bytes((b, g, r)) + (b'\0' if bpp == 32 else b'')
        rows.append(bytes(row) + bytes(rb - len(row)))
    data = b''.join(rows if top_down else reversed(rows))
    hdr = b'BM' + struct.pack('<IHHI', 54 + len(data), 0, 0, 54) + \
        struct.pack('<IiiHHIIiiII', 40, width, -height if top_down else height, 1, bpp, 0, len(data), 2835, 2835, 0, 0)
    return write(path, hdr + data)
