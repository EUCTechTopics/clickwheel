"""The extension: room for new code and data after Apple's osos on the iPod Video (5G and 5.5G).

Some features (the Now Playing menu) need more room than osos has spare (0x140 bytes). The
extension makes osos a fixed 256 KiB larger and moves everything after it (rsrc, aupd, the
hibernation image hibe, and on the 5G about 17 MB of unlisted older data) down by the same amount,
the layout iPod Enhanced (github.com/sd-zhang/ipod-enhanced, MIT) uses. Its size is fixed, so the
images move only when the extension is switched on or off; other changes keep writing a few sectors.

Partition layout (offsets in osos, which starts one sector after its directory offset):
    0 .. Apple's length           Apple's osos, with a few words changed in place (WORDS below)
    0x736000                      header ('CWEX', version, features, the words changed in place)
    0x736400 ..                   payload (resource copies, later code), then the 55AA55AA marker
    .. 0x776000                   zeros (loaded as free memory, like Apple's own padding)
Then the moved block: from rsrc's directory offset through hibe, plus any data directly after hibe
up to the first run of zeros as long as the shift (the 5G has ~17 MB of older data there; another
5.5G had old FAT leftovers further on). The block moves into that run of zeros; anything after it
is never touched. The header records the block's length.

Everything else in Clickwheel works on strip(partition): the partition exactly as it is without
the extension. strip() is exact: extend() moves the block only into bytes that are zero.
Nothing here touches a device; all functions take and return bytes.
"""
import hashlib
import importlib.util
import os
import struct
import sys
import zlib

ENTRY = 0x4200                 # image directory: 40-byte entries (as in patch.py)
EXT_START = 0x736000           # osos offset of the extension (past Apple's length on both models)
OSOS_LEN = 0x776000            # osos length with the extension (Apple's + 256 KiB, rounded)
HEADER_SIZE = 0x400
PAYLOAD = EXT_START + HEADER_SIZE
MAGIC = b'CWEX'
VERSION = 1
MARKER = bytes.fromhex('55aa55aa')

# The iPod Video 1.3 osos (5G 0x735A00 bytes, 5.5G padded to 0x736000; same contents).
APPLE_LEN = {0x200: 0x735A00, 0x800: 0x736000}       # by sector size
OLD_MARKER = 0x7358C0          # Apple's end marker (55AA55AA); its logical end is 4 bytes later
ROOT = 0x331DA0                # resource root: u32 3, u32 payload base (from ROOT), u32 8, 8 x 16-byte tags
NATIVE_DATA = 0x800000         # the firmware's own data starts at 0x10800000: never reach it

# Every word the extension changes in Apple's osos, with Apple's value (checked before any change).
#   0xE8           logical end of the image (the marker's end)
#   0x308, 0xDEC   0x04000000 + the marker's address (startup: start of the memory after the image)
#   OLD_MARKER     Apple's marker, cleared: the image ends at the new marker
#   resource root  count and directory offset of each resource type whose directory moves
RESOURCE_TAGS = {'Menu': 3, 'Str ': 4, 'TCmd': 5, 'View': 7}      # tag: index in the root
APPLE_WORDS = {
    0xE8: 0x007358C4, 0x308: 0x047358C0, 0xDEC: 0x047358C0, OLD_MARKER: 0xAA55AA55,
    # Menu: 40 rows at 0x1388; Str: 991 at 0x1568; TCmd: 1 at 0x43DC; View: 619 at 0x4B50
    ROOT + 12 + 16 * 3 + 4: 40, ROOT + 12 + 16 * 3 + 12: 0x1388,
    ROOT + 12 + 16 * 4 + 4: 991, ROOT + 12 + 16 * 4 + 12: 0x1568,
    ROOT + 12 + 16 * 5 + 4: 1, ROOT + 12 + 16 * 5 + 12: 0x43DC,
    ROOT + 12 + 16 * 7 + 4: 619, ROOT + 12 + 16 * 7 + 12: 0x4B50,
    # the music screen's select methods (artist, composer, album, genre): the Now Playing menu's code
    0x4FCD68: 0x1E969C, 0x4FCD70: 0x1EA5EC, 0x4FCD78: 0x1E8E04, 0x4FCD80: 0x1E8E80,
}
# The picture directory moves only with a feature that changes pictures (BMap: 403 rows at 0x8C)
BMAP_TAG, BMAP_INDEX = 'BMap', 0
BMAP_WORDS = {ROOT + 12 + 4: 403, ROOT + 12 + 12: 0x8C}

# Features (bits in the header). exp-layout: no new behaviour, only the new layout and relocated
# copies of the script table and the Menu, Str and View directories (the iPod then reads them from
# the extension): the device test of the layout before real features use it.
# npmenu: the Now Playing menu (hold Center), scripts/nowplaying.py and nowplaying/actions.bin.
# exp-darkbg: picture 21997 becomes a full-screen dark background, and the title bar and progress bar
# pictures are recoloured (scripts/darkmode.py); the background shows with experiment exp-dark.
# catalog: the iPod 4G's catalog order (the Video's is a byte patch in Apple's padding, which the 4G
# hasn't got): its code in actions_4g.bin, two of Apple's instructions branch to it.
# releases: the English "Albums" (the Music menu, the main menu, Settings > Main Menu, Shuffle, "All Albums")
# reads "Releases": Apple's slots hold 6 letters, so those Str entries point at longer copies in the extension
# (_RELEASES); the Now Playing menu's "Browse Album" follows.
FEATURES = {'exp-layout': 1, 'npmenu': 2, 'exp-darkbg': 4, 'catalog': 1 << 16, 'releases': 1 << 17}
# The Now Playing menu's rows that don't show (none set, as in older headers: all show), in the
# menu's order; each row keeps its bit (label came later: bit 15).
NP_HIDE = 'np-hide-'
for _row, _bit in (('album', 8), ('artist', 9), ('composer', 10), ('label', 15), ('shuffle', 11),
                   ('repeat', 12), ('sleep', 13), ('otg', 14)):
    FEATURES[NP_HIDE + _row] = 1 << _bit


class ExtensionError(Exception):
    pass


class Profile:
    """One firmware layout the extension knows: where Apple's osos ends, where the extension goes, the
    words it changes (each with Apple's value) and what may follow osos. The constants above are the
    iPod Video's; the iPod 4G 3.1.1 has the same scheme with its own numbers (docs/REVERSE_ENGINEERING.md,
    "iPod 4G 3.1.1"). Chosen by Apple's osos length."""
    def __init__(self, name, part_size, sector, apple_len, ext_start, osos_len, images, old_marker, root,
                 tags, words, bmap_words, data_limit, features, gap=None):
        self.name, self.part_size, self.sector = name, part_size, sector
        # from an image's directory offset to its data: one sector, but nothing on the iPod 1G (image
        # directory version 2, as patch.image_gap)
        self.gap = sector if gap is None else gap
        self.apple_len, self.ext_start, self.osos_len = apple_len, ext_start, osos_len
        # osos takes whole sectors: the next image's directory sector starts here (osos-relative). The
        # bytes from Apple's end to here (the 4G has a word there) stay as they are.
        self.next_off = -(-apple_len // sector) * sector
        self.images, self.old_marker, self.root, self.tags = images, old_marker, root, tags
        self.words, self.bmap_words, self.data_limit, self.features = words, bmap_words, data_limit, features
        self.payload = ext_start + HEADER_SIZE
        if not self.next_off <= ext_start < self.payload < osos_len <= data_limit or osos_len % sector:
            raise ValueError(f'profile {name}: inconsistent layout')

    def __repr__(self):
        return f'<extension profile {self.name}>'


_VIDEO_IMAGES = (['osos', 'rsrc', 'aupd', 'hibe'], ['osos', 'rsrc', 'aupd'])
_VIDEO_FEATURES = frozenset(FEATURES) - {'catalog'}
# The iPod 4G 3.1.1 (osos 0x356F14 bytes, ending with its 55AA55AA marker; one word of Apple's after it,
# before aupd's sector). Resource root at 0x1A507C with 7 tags: BMap 0, LDTm 1, Menu 2, Str 3, TCmd 4,
# Type 5, View 6. The firmware's data starts at 0x10390004 (the startup code compares the image end with
# it): the extended osos stays 64 KiB below. The layout's own test and the Now Playing menu with Apple's
# own rows (Shuffle, Repeat, Sleep Timer).
_G4_ROOT = 0x1A507C
_G4_WORDS = {
    0xE8: 0x00356F14, 0x2E8: 0x04356F10, 0x4A8: 0x04356F10, 0x356F10: 0xAA55AA55,
    # Menu: 25 rows at 0x4F0; Str: 550 at 0x61C; TCmd: 1 at 0x1FE4; View: 327 at 0x2590
    _G4_ROOT + 12 + 16 * 2 + 4: 25, _G4_ROOT + 12 + 16 * 2 + 12: 0x4F0,
    _G4_ROOT + 12 + 16 * 3 + 4: 550, _G4_ROOT + 12 + 16 * 3 + 12: 0x61C,
    _G4_ROOT + 12 + 16 * 4 + 4: 1, _G4_ROOT + 12 + 16 * 4 + 12: 0x1FE4,
    _G4_ROOT + 12 + 16 * 6 + 4: 327, _G4_ROOT + 12 + 16 * 6 + 12: 0x2590,
    # the native table's select functions (artist, composer, album, genre): the Browse code (actions_4g.c)
    0x1E0060: 0xC560C, 0x1E0064: 0xC593C, 0x1E0068: 0xC5430, 0x1E006C: 0xC5FFC,
    # the catalog order: the browse-list builder's mov r11, #6 (album list) and the category switch's first
    # instruction (ldr r0, [r0, #0xA74])
    0x4A224: 0xE3A0B006, 0x79418: 0xE5900A74,
}
# The English Str entries that say "Albums" (each checked against Apple's text before it is replaced): the
# 4G's Music menu, main menu, Settings > Main Menu (with a no-break space before it), Shuffle's choice, "All
# Albums" and one more list; the Video's the same and a column title (" Albums ").
_RELEASES = {
    '4g': {0x25F5: b'Albums\0', 0x27B8: b'Albums\0', 0x3315: b'All Albums\0', 0xFFFFFF7A: b'\xc2\xa0Albums\0',
           0xFFFFFFA4: b'Albums\0', 0xFFFFFFE9: b'Albums\0'},
    '1g': {0x25AB: b'Albums\0', 0x27A8: b'Albums\0', 0x3309: b'All Albums\0', 0xFFFFFFA8: b'\xc2\xa0Albums\0',
           0xFFFFFFD2: b'Albums\0', 0xFFFFFFEE: b'Albums\0'},
    'video': {0x5F80: b'Albums\0', 0x605A: b'Albums\0', 0x639D: b'All Albums\0', 0x760F: b' Albums \0',
              0xFFFFFF5D: b'\xe2\x80\x83\xe2\x81\xa0Albums\0', 0xFFFFFF81: b'Albums\0', 0xFFFFFFE5: b'Albums\0'},
}
# The iPod 1G (firmware 1.5; osos 0x315AA8 bytes ending with its 55AA55AA marker, loaded at 0x28000000;
# images start right at their directory offsets): the same resource system and script engine as the 4G
# (docs/REVERSE_ENGINEERING.md, "iPod 1G"). Resource root at 0x2B814C with the 4G's 7 tags. No image-end
# word at +0xE8; the startup words at +0x450 and +0x1014 hold 0x04000000 + the marker's address. The
# firmware's data starts at 0x347380 (its memory setup, 0x122C, reads it from 0x1388): the extended osos
# stays about 60 KiB below.
_G1_ROOT = 0x2B814C
_G1_WORDS = {
    0x450: 0x04315AA4, 0x1014: 0x04315AA4, 0x315AA4: 0xAA55AA55,
    # Menu: 14 at 0x304; Str: 386 at 0x3AC; TCmd: 1 at 0x15C4; View: 186 at 0x196C
    _G1_ROOT + 12 + 16 * 2 + 4: 14, _G1_ROOT + 12 + 16 * 2 + 12: 0x304,
    _G1_ROOT + 12 + 16 * 3 + 4: 386, _G1_ROOT + 12 + 16 * 3 + 12: 0x3AC,
    _G1_ROOT + 12 + 16 * 4 + 4: 1, _G1_ROOT + 12 + 16 * 4 + 12: 0x15C4,
    _G1_ROOT + 12 + 16 * 6 + 4: 186, _G1_ROOT + 12 + 16 * 6 + 12: 0x196C,
    # the music screen's select methods (artist, composer, album, genre: the method table's words): Browse
    0x2164D4: 0x5BD10, 0x2164D8: 0x5BD84, 0x2164DC: 0x5BDF8, 0x2164E0: 0x5BE74,
}
PROFILES = [
    Profile('5g', 0x4000000, 0x200, 0x735A00, EXT_START, OSOS_LEN, _VIDEO_IMAGES, OLD_MARKER, ROOT,
            RESOURCE_TAGS, APPLE_WORDS, BMAP_WORDS, NATIVE_DATA, _VIDEO_FEATURES),
    Profile('55g', 0xA000000, 0x800, 0x736000, EXT_START, OSOS_LEN, _VIDEO_IMAGES, OLD_MARKER, ROOT,
            RESOURCE_TAGS, APPLE_WORDS, BMAP_WORDS, NATIVE_DATA, _VIDEO_FEATURES),
    Profile('4g', 0x2000000, 0x200, 0x356F14, 0x357000, 0x380000, (['osos', 'aupd'],), 0x356F10, _G4_ROOT,
            {'Menu': 2, 'Str ': 3, 'TCmd': 4, 'View': 6}, _G4_WORDS,
            {_G4_ROOT + 12 + 4: 94, _G4_ROOT + 12 + 12: 0x7C}, 0x390000,
            frozenset({'exp-layout', 'npmenu', 'catalog', 'releases'} | {NP_HIDE + r for r in ('album', 'artist', 'composer',
                                                                                  'label', 'shuffle', 'repeat',
                                                                                  'sleep', 'otg')})),
    Profile('1g', 0x2000000, 0x200, 0x315AA8, 0x316000, 0x338000, (['osos', 'aupd'],), 0x315AA4, _G1_ROOT,
            {'Menu': 2, 'Str ': 3, 'TCmd': 4, 'View': 6}, _G1_WORDS,
            {_G1_ROOT + 12 + 4: 53, _G1_ROOT + 12 + 12: 0x7C}, 0x347380,
            frozenset({'exp-layout', 'npmenu', 'releases'} | {NP_HIDE + r for r in ('album', 'artist', 'composer',
                                                                                     'label', 'shuffle', 'repeat',
                                                                                     'sleep')}),
            gap=0),
]


def profile_of_osos(osos):
    """The profile of an osos image, with or without the extension (by its length; an extended one
    names Apple's length in its header)."""
    n = len(osos)
    for p in PROFILES:
        if n == p.apple_len:
            return p
    ext = [p for p in PROFILES if n == p.osos_len]
    if len({p.ext_start for p in ext}) == 1 and n >= ext[0].ext_start + 28:
        apple_len = u32(osos, ext[0].ext_start + 12)       # (the header: magic, version, size, features, Apple's length)
        for p in ext:
            if p.apple_len == apple_len:
                return p
        return ext[0]                 # (an unknown header: read_header() says what's wrong)
    raise ExtensionError(f'osos of 0x{n:x} bytes: not a firmware the extension knows')


def _darkmode():
    """scripts/darkmode.py, loaded by its path (as _nowplaying)."""
    name = 'clickwheel_darkmode'
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                                         'darkmode.py'))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        sys.modules[name] = mod
    return sys.modules[name]


def _clickwheelscreen():
    """scripts/clickwheelscreen.py, loaded by its path (as _nowplaying)."""
    mod = sys.modules.get('clickwheelscreen')
    if mod is None:
        spec = importlib.util.spec_from_file_location(
            'clickwheelscreen', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'clickwheelscreen.py'))
        mod = importlib.util.module_from_spec(spec)
        sys.modules['clickwheelscreen'] = mod
        spec.loader.exec_module(mod)
    return mod


def _nowplaying():
    """scripts/nowplaying.py, loaded by its path: the app runs Python isolated (-I), which leaves the
    scripts' folder off sys.path."""
    mod = sys.modules.get('nowplaying')
    if mod is None:
        spec = importlib.util.spec_from_file_location(
            'nowplaying', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'nowplaying.py'))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        sys.modules['nowplaying'] = mod
    return mod


def u32(b, o):
    return struct.unpack_from('<I', b, o)[0]


def sector_of(buf):
    """2048-byte sectors on the 5.5G's 160 MiB partition, else 512 (as patch.sector)."""
    return 0x800 if len(buf) == 0xA000000 else 0x200


def directory(buf):
    """[(type, entry offset, devoffset, length)] of the image directory."""
    out = []
    for i in range(16):
        e = ENTRY + 40 * i
        typ = bytes(buf[e + 4:e + 8][::-1])
        if not typ.strip(b'\0') or not all(32 < c < 127 for c in typ):
            break
        out.append((typ.decode(), e, u32(buf, e + 12), u32(buf, e + 16)))
    return out


def layout(buf):
    """Where things are: osos start and length, the images after osos, and the profile of this
    partition (an iPod Video's or a 4G's this module can handle; else ExtensionError). osos_end is where
    the next image's directory sector starts (osos rounded up to a sector)."""
    sec = sector_of(buf)
    d = directory(buf)
    names = [t for t, *_ in d]
    _, _, devoff, length = d[0] if d else (None, None, 0, 0)
    # (a freshly restored iPod Video has no hibernation image yet: it makes one when it first sleeps
    # deeply, after the last image)
    found = [p for p in PROFILES if p.part_size == len(buf) and p.sector == sec and names in p.images
             and length in (p.apple_len, p.osos_len)]
    if not found:
        if not any(names in p.images for p in PROFILES):
            raise ExtensionError(f'unexpected image directory {names}')
        raise ExtensionError(f'unexpected osos length 0x{length:x}')
    p = found[0]
    start = devoff + p.gap
    osos_end = start + (p.next_off if length == p.apple_len else p.osos_len)
    if d[1][2] != osos_end:
        raise ExtensionError(f'{d[1][0]} does not follow osos directly')
    for (_, _, a, la), (_, _, b, _) in zip(d[1:], d[2:]):
        if a + p.gap + la > b:
            raise ExtensionError('images overlap')
    return {'sector': sec, 'dir': d, 'start': start, 'length': length, 'apple_len': p.apple_len,
            'osos_end': osos_end, 'extended': length == p.osos_len, 'profile': p}


def byte_sum(buf, start=0, length=None):
    """The sum of the bytes buf[start:start + length] modulo 2**32: the iPod's image checksums.
    zlib.adler32 adds the bytes in C; over at most 256 bytes the low half of its result is exactly
    1 + their sum (at most 256 * 255 = 65280, below its modulus 65521). Ten times faster than sum()."""
    mv = memoryview(buf).cast('B')
    mv = mv[start:] if length is None else mv[start:start + length]
    total = 0
    for i in range(0, len(mv), 256):
        total += (zlib.adler32(mv[i:i + 256]) & 0xFFFF) - 1
    return total & 0xFFFFFFFF


def xor_bytes(a, b):
    """a XOR b, byte by byte (as long as the shorter one, like zip), done as one big-integer XOR."""
    n = min(len(a), len(b))
    return (int.from_bytes(a[:n], 'little') ^ int.from_bytes(b[:n], 'little')).to_bytes(n, 'little')


def osos_sum(buf, start, length):
    return byte_sum(buf, start, length)


def is_extended(buf):
    try:
        return layout(buf)['extended']
    except ExtensionError:
        return False


# ---------------------------------------------------------------------------------------------
# resources (read-only parsing; the format as in iPod Enhanced's targets/ipod55g/image.py)

def resource_dirs(osos):
    """{tag: (count, directory offset in osos, [(key, payload offset in osos, size)])}."""
    root = profile_of_osos(osos).root
    ntags = u32(osos, root + 8)
    if u32(osos, root) != 3 or ntags not in (7, 8):
        raise ExtensionError('unexpected resource root')
    base = root + u32(osos, root + 4)
    out = {}
    for i in range(ntags):
        tag, count, _, rel = struct.unpack_from('<4sIII', osos, root + 12 + 16 * i)
        tag = tag[::-1].decode('latin-1')
        at = root + rel
        rows = [(k, base + o, s) for k, o, s in struct.iter_unpack('<III', bytes(osos[at:at + 12 * count]))]
        if len(rows) != count or any(o + s > len(osos) for _, o, s in rows):
            raise ExtensionError(f'resource directory {tag!r} out of bounds')
        out[tag] = (count, at, rows)
    return out


def picture_rows(osos, keys):
    """{key: (osos offset, size)} of these pictures in the picture list in use, each listed once."""
    rows = {}
    for k, o, s in resource_dirs(osos)[BMAP_TAG][2]:
        if k in keys:
            if k in rows:
                raise ExtensionError(f'picture {k} is listed twice')
            rows[k] = (o, s)
    if set(rows) != set(keys):
        raise ExtensionError(f'pictures not listed: {sorted(set(keys) - set(rows))}')
    return rows


def resource(osos, tag, key):
    rows = [(o, s) for k, o, s in resource_dirs(osos)[tag][2] if k == key]
    if len(rows) != 1:
        raise ExtensionError(f'resource {tag!r} 0x{key:x}: {len(rows)} entries')
    o, s = rows[0]
    return bytes(osos[o:o + s])


# ---------------------------------------------------------------------------------------------
# building the extension inside osos

def build_osos(base_osos, features, block_len=0, screen=None, tail=b''):
    """Apple's osos (Apple's length, with any in-place patches) -> the extended osos (the profile's length)
    for these feature names, and the list of (offset, Apple's word, new word) changed in place.
    screen: the rows of Settings > Clickwheel (clickwheelscreen.py; extend() always gives them), or
    None for none. tail: the bytes after Apple's osos up to the next sector (the 4G has a word there),
    kept where they are."""
    apple_len = len(base_osos)
    p = profile_of_osos(base_osos)
    if apple_len != p.apple_len:
        raise ExtensionError(f'osos is 0x{apple_len:x} bytes')
    if len(tail) > p.next_off - apple_len:
        raise ExtensionError('tail after osos too long')
    for o, v in p.words.items():
        if u32(base_osos, o) != v:
            raise ExtensionError(f'osos word at 0x{o:x} is 0x{u32(base_osos, o):08x}, expected 0x{v:08x}')
    # (Apple's padding after OLD_MARKER may hold the catalog order's code: it stays where it is,
    # now inside the image instead of after its end.)
    unknown = set(features) - set(FEATURES)
    if unknown or not features:
        raise ExtensionError(f'unknown or no features: {sorted(unknown)}')
    if set(features) - p.features:
        raise ExtensionError(f'not on this firmware: {sorted(set(features) - p.features)}')
    hidden = {f[len(NP_HIDE):] for f in features if f.startswith(NP_HIDE)}
    if hidden and 'npmenu' not in features:
        raise ExtensionError('rows to hide without the Now Playing menu')
    osos = bytearray(base_osos) + bytes(p.osos_len - apple_len)
    osos[apple_len:apple_len + len(tail)] = tail
    payload = bytearray()

    def put(data):                      # -> its osos offset; 4-byte aligned
        payload.extend(bytes(-len(payload) % 4))
        at = p.payload + len(payload)
        payload.extend(data)
        return at

    words = {}                          # osos offset -> new word
    dirs = resource_dirs(base_osos)
    base = p.root + u32(base_osos, p.root + 4)
    tags = dict(p.tags)
    if 'exp-darkbg' in features:
        for o, v in p.bmap_words.items():
            if u32(base_osos, o) != v:
                raise ExtensionError(f'osos word at 0x{o:x} is 0x{u32(base_osos, o):08x}, expected 0x{v:08x}')
        tags[BMAP_TAG] = BMAP_INDEX
    updates = {tag: {} for tag in tags}                # {tag: {key: new payload}}
    tcmd = resource(base_osos, 'TCmd', 0x2380)
    top = struct.unpack_from('<H', tcmd)[0]          # Apple's next free name: new scripts start there
    if p.name == '4g' and {'npmenu', 'catalog'} & set(features):
        # the 4G's native code (actions_4g.bin: Browse and the catalog order), first in the payload
        nowplaying = _nowplaying()
        blob, meta = nowplaying.code_4g()
        if meta['address'] != p.payload or put(blob) != p.payload:
            raise ExtensionError('actions_4g.bin was not linked for this address')
        if 'catalog' in features:
            # bl at the builder's mov r11, #6; b at the switch's first instruction
            for o, name, link in ((0x4A224, 'catalog4g_albums', True), (0x79418, 'catalog4g_songs', False)):
                words[o] = (0xEB000000 if link else 0xEA000000) | (((meta['symbols'][name] - o - 8) >> 2) & 0xFFFFFF)
    if 'npmenu' in features and p.name == '4g':
        # the 4G's menu (nowplaying.changes_4g): the select methods point at the Browse code
        for o, (apple, name) in nowplaying.METHODS_4G.items():
            words[o] = meta['symbols'][name]
        try:
            res, scripts = nowplaying.changes_4g(base_osos, lambda t, k: resource(base_osos, t, k),
                                                 lambda t: {k for k, _, _ in dirs[t][2]}, frozenset(hidden))
            tcmd = nowplaying.merge_scripts(tcmd, scripts, top)
        except ValueError as e:
            raise ExtensionError(f'Now Playing menu: {e}')
        for tag, new in res.items():
            updates[tag].update(new)
    elif 'npmenu' in features and p.name == '1g':
        # the 1G's menu (nowplaying.changes_1g): its Browse code first in the payload, the select methods
        # pointed at it
        nowplaying = _nowplaying()
        blob, meta = nowplaying.code_1g()
        if meta['address'] != p.payload or put(blob) != p.payload:
            raise ExtensionError('actions_1g.bin was not linked for this address')
        for o, (apple, name) in nowplaying.METHODS_1G.items():
            words[o] = meta['symbols'][name]
        try:
            res, scripts = nowplaying.changes_1g(base_osos, lambda t, k: resource(base_osos, t, k),
                                                 lambda t: {k for k, _, _ in dirs[t][2]}, frozenset(hidden))
            tcmd = nowplaying.merge_scripts(tcmd, scripts, top)
        except ValueError as e:
            raise ExtensionError(f'Now Playing menu: {e}')
        for tag, new in res.items():
            updates[tag].update(new)
    elif 'npmenu' in features:
        nowplaying = _nowplaying()
        blob, meta = nowplaying.code()
        if meta['address'] != p.payload or put(blob) != p.payload:
            raise ExtensionError('actions.bin was not linked for this address')
        try:
            res, scripts = nowplaying.changes(base_osos, lambda t, k: resource(base_osos, t, k),
                                              lambda t: {k for k, _, _ in dirs[t][2]}, frozenset(hidden))
            tcmd = nowplaying.merge_scripts(tcmd, scripts, top)
        except ValueError as e:
            raise ExtensionError(f'Now Playing menu: {e}')
        for tag, new in res.items():
            updates[tag].update(new)
        for o, (apple, name) in nowplaying.METHODS.items():
            words[o] = meta['symbols'][name]
    if screen is not None:
        # Settings > Clickwheel (on top of the Now Playing menu's changes: both add to the root view)
        def in_use(t, k):
            return updates[t][k] if k in updates.get(t, {}) else resource(base_osos, t, k)
        np_ = _nowplaying()
        try:
            res, scripts = _clickwheelscreen().changes(in_use, lambda t: {k for k, _, _ in dirs[t][2]},
                                                       set(np_.script_functions(tcmd)), list(screen),
                                                       p.name if p.name in ('4g', '1g') else 'video')
            tcmd = np_.merge_scripts(tcmd, scripts, top)
        except ValueError as e:
            raise ExtensionError(f'Clickwheel screen: {e}')
        for tag, new in res.items():
            updates[tag].update(new)
    if 'releases' in features:
        for k, apple in _RELEASES[p.name if p.name in ('4g', '1g') else 'video'].items():
            if resource(base_osos, 'Str ', k) != apple:
                raise ExtensionError(f'Albums > Releases: string 0x{k:x} is not Apple\'s')
            updates['Str '][k] = apple.replace(b'Albums', b'Releases')
        np_ = _nowplaying()
        for k in (np_.S_ALBUM, np_.S_ALBUM_TITLE):          # the Now Playing menu's own (if it is there)
            if k in updates['Str ']:
                updates['Str '][k] = updates['Str '][k].replace(b'Album', b'Release')
    # Every feature: the script table (rebuilt or a copy) and the Menu, Str and View directories are
    # read from the extension. Apple's rows keep their payloads; changed and new rows point into the
    # extension; rows stay sorted by key (as Apple's are).
    updates['TCmd'][0x2380] = tcmd
    if 'exp-darkbg' in features:
        dm = _darkmode()           # the accent of the dark layouts in base_osos (exp-dark), else blue
        # (the other recoloured pictures are in Apple's place: patch.py writes them, dm.INPLACE)
        updates[BMAP_TAG].update(dm.pictures(lambda k: resource(base_osos, BMAP_TAG, k),
                                             dm.accent_on(base_osos) or 'blue', only=dm.EXTENSION_PICTURES))
    for tag in tags:
        count, _, rows = dirs[tag]
        if tag == BMAP_TAG:
            # Apple's picture directory lists one picture twice (24360): its rows stay as they are, a
            # replaced picture (listed once) only gets its row pointed into the extension, and a new
            # picture (a number Apple's doesn't list) gets a row in its sorted place
            keys = [k for k, _, _ in rows]
            if keys != sorted(keys) or any(keys.count(k) > 1 for k in updates[tag]):
                raise ExtensionError('picture directory: unexpected rows')
            rows = [(k, put(updates[tag][k]) if k in updates[tag] else o,
                     len(updates[tag][k]) if k in updates[tag] else sz) for k, o, sz in rows]
            rows += [(k, put(updates[tag][k]), len(updates[tag][k])) for k in sorted(updates[tag]) if k not in keys]
            rows.sort(key=lambda r: r[0])           # (stable: the duplicate rows keep their order)
            rows = [(k, o - base, sz) for k, o, sz in rows]
            at = put(b''.join(struct.pack('<III', *r) for r in rows))
            h = p.root + 12 + 16 * tags[tag]
            words[h + 4] = len(rows)
            words[h + 12] = at - p.root
            continue
        table = {k: (o, sz) for k, o, sz in rows}
        if len(table) != len(rows) or [k for k, _, _ in rows] != sorted(table):
            raise ExtensionError(f'resource directory {tag!r} is not sorted or has duplicates')
        for k in sorted(updates[tag]):
            data = updates[tag][k]
            table[k] = (put(data), len(data))
        rows = [(k, table[k][0] - base, table[k][1]) for k in sorted(table)]
        at = put(b''.join(struct.pack('<III', *r) for r in rows))
        h = p.root + 12 + 16 * tags[tag]
        words[h + 4] = len(rows)
        words[h + 12] = at - p.root
    marker = put(MARKER)
    end = marker + 4
    if not p.payload < end <= p.osos_len or end >= p.data_limit:
        raise ExtensionError('extension too large')
    osos[p.payload:p.payload + len(payload)] = payload
    # the logical end (+0xE8), the startup words (0x04000000 + the marker's address: where the memory
    # after the image starts) and Apple's marker, cleared
    if 0xE8 in p.words:             # (the 1G has no such word)
        words[0xE8] = end
    for o, v in p.words.items():
        if v == 0x04000000 + p.old_marker:
            words[o] = 0x04000000 + marker
    words[p.old_marker] = 0
    changed = []
    for o in sorted(words):
        changed.append((o, u32(base_osos, o), words[o]))
        struct.pack_into('<I', osos, o, words[o])
    bits = 0
    for f in features:
        bits |= FEATURES[f]
    head = struct.pack('<4sHHIIIII', MAGIC, VERSION, HEADER_SIZE, bits, apple_len, end, block_len, len(changed))
    head += b''.join(struct.pack('<III', *c) for c in changed)
    if len(head) + 32 > HEADER_SIZE:
        raise ExtensionError('header too large')
    head += hashlib.sha256(bytes(osos[p.payload:end])).digest()   # the payload, for read()
    osos[p.ext_start:p.ext_start + len(head)] = head
    return bytes(osos), changed


def read_header(osos):
    """The header of an extended osos: {'features': set, 'end', 'words': [(off, apple, new)]}."""
    # (osos may be given with what follows it: the header is where a profile puts it, naming its length)
    found = [p for p in PROFILES if len(osos) >= p.osos_len and bytes(osos[p.ext_start:p.ext_start + 4]) == MAGIC
             and u32(osos, p.ext_start + 12) == p.apple_len]
    if not found:
        raise ExtensionError('no Clickwheel extension header')
    prof = found[0]
    magic, ver, hsize, bits, apple_len, end, block_len, n = struct.unpack_from('<4sHHIIIII', osos, prof.ext_start)
    if magic != MAGIC or hsize != HEADER_SIZE:
        raise ExtensionError('no Clickwheel extension header')
    if ver != VERSION:
        raise ExtensionError(f'extension format {ver} (this Clickwheel knows {VERSION})')
    if apple_len != prof.apple_len or not prof.payload < end <= prof.osos_len or n > 64:
        raise ExtensionError('damaged extension header')
    p = prof.ext_start + 28
    words = [struct.unpack_from('<III', osos, p + 12 * i) for i in range(n)]
    digest = bytes(osos[p + 12 * n:p + 12 * n + 32])
    if hashlib.sha256(bytes(osos[prof.payload:end])).digest() != digest:
        raise ExtensionError('extension payload damaged (checksum)')
    for o, apple, new in words:
        if {**prof.words, **prof.bmap_words}.get(o) != apple:
            raise ExtensionError(f'extension header: word 0x{o:x} is not one it may change')
        if u32(osos, o) != new:
            raise ExtensionError(f'osos word at 0x{o:x} was changed after the extension was built')
    feats = {f for f, b in FEATURES.items() if bits & b}
    if bits & ~sum(FEATURES.values()):
        raise ExtensionError('extension has features this Clickwheel does not know')
    return {'features': feats, 'apple_len': apple_len, 'end': end, 'block_len': block_len, 'words': words}


# ---------------------------------------------------------------------------------------------
# the partition

def block_end(buf, lay, shift):
    """End of the data that moves (partition without the extension): the end of hibe, or further
    if data follows it directly: the first sector boundary after hibe followed by `shift` zero bytes.
    None if there is no such place."""
    sec = lay['sector']
    t, e, devoff, length = lay['dir'][-1]
    p = -(-(devoff + lay['profile'].gap + length) // sec) * sec
    while p + shift <= len(buf):
        window = bytes(buf[p:p + shift])
        last = len(window.rstrip(b'\0'))
        if not last:
            return p
        p = -(-(p + last) // sec) * sec
    return None


def extend(base, features, built_by=None):
    """Partition without the extension -> partition with it (a new bytes object). built_by: the
    Clickwheel version Settings > Clickwheel names (clickwheelscreen.py), or None."""
    lay = layout(base)
    if lay['extended']:
        raise ExtensionError('this partition already has an extension')
    start, apple_len, sec = lay['start'], lay['length'], lay['sector']
    if apple_len != lay['apple_len']:
        raise ExtensionError('unexpected osos length')
    if osos_sum(base, start, apple_len) != u32(base, ENTRY + 28):
        raise ExtensionError('osos checksum invalid')
    p = lay['profile']
    shift = p.osos_len - p.next_off
    old_end = lay['osos_end']
    bend = block_end(base, lay, shift)
    if bend is None:
        raise ExtensionError('no free space after the images to move them into')
    try:
        screen = _clickwheelscreen().lines(base, features, built_by)   # (None: firmware patch.py doesn't know)
    except ValueError as e:
        raise ExtensionError(f'Clickwheel screen: {e}')
    tail = bytes(base[start + apple_len:start + p.next_off])
    osos, _ = build_osos(bytes(base[start:start + apple_len]), features, bend - old_end, screen, tail)
    out = bytearray(base)
    out[old_end + shift:bend + shift] = base[old_end:bend]
    out[start:start + p.osos_len] = osos
    for t, e, devoff, length in lay['dir']:
        if t == 'osos':
            struct.pack_into('<I', out, e + 16, p.osos_len)
            struct.pack_into('<I', out, e + 28, osos_sum(out, start, p.osos_len))
        else:
            struct.pack_into('<I', out, e + 12, devoff + shift)
    return bytes(out)


def extended_block_end(buf, lay, h):
    """End of the moved block in an extended partition: the length the header recorded, or further if
    the iPod made its hibernation image after the extension went on (it puts it after the last image,
    so after the moved aupd): then that image moves back too."""
    sec = lay['sector']
    blen = h['block_len']
    if blen % sec or not blen or lay['osos_end'] + blen > len(buf):
        raise ExtensionError('damaged extension header (moved block)')
    t, e, devoff, length = lay['dir'][-1]
    last = -(-(devoff + lay['profile'].gap + length) // sec) * sec
    if last > len(buf):
        raise ExtensionError('images beyond the partition')
    return max(lay['osos_end'] + blen, last)


def strip(buf):
    """Partition with the extension -> the same partition without it (exact; a new bytes object).
    A partition without an extension is returned unchanged."""
    lay = layout(buf)
    if not lay['extended']:
        return bytes(buf)
    start, sec, p = lay['start'], lay['sector'], lay['profile']
    if osos_sum(buf, start, p.osos_len) != u32(buf, ENTRY + 28):
        raise ExtensionError('osos checksum invalid')
    osos = bytes(buf[start:start + p.osos_len])
    h = read_header(osos)
    apple_len = h['apple_len']
    if apple_len != lay['apple_len']:
        raise ExtensionError('extension header does not match this model')
    shift = p.osos_len - p.next_off
    new_end = lay['osos_end']
    old_end = new_end - shift
    bend = extended_block_end(buf, lay, h)     # in the extended layout
    out = bytearray(buf)
    base_osos = bytearray(osos[:apple_len])
    for o, apple, new in h['words']:
        struct.pack_into('<I', base_osos, o, apple)
    out[start:start + apple_len] = base_osos
    out[old_end:bend - shift] = buf[new_end:bend]
    out[bend - shift:bend] = bytes(shift)
    for t, e, devoff, length in lay['dir']:
        if t == 'osos':
            struct.pack_into('<I', out, e + 16, apple_len)
            struct.pack_into('<I', out, e + 28, osos_sum(out, start, apple_len))
        else:
            struct.pack_into('<I', out, e + 12, devoff - shift)
    return bytes(out)


def features(buf):
    """The feature names of an extended partition (empty set: no extension)."""
    lay = layout(buf)
    if not lay['extended']:
        return set()
    return read_header(bytes(buf[lay['start']:lay['start'] + lay['profile'].osos_len]))['features']


def verify(buf):
    """An extended partition must be intact: its header and payload checksum (read_header), the words it
    changed in Apple's osos (each Apple's value in APPLE_WORDS, its own value still in place) and a
    strip() that works. Returns the features, or raises ExtensionError. An extension built by another
    version of Clickwheel (other code or menus) is intact too: is_current() tells them apart."""
    f = features(buf)
    if f:
        strip(buf)
    return f


def is_current(buf):
    """True when the extension is exactly what this Clickwheel builds for this firmware (else Apply
    brings it up to date: patch.py reports its features as 'outdated')."""
    f = features(buf)       # (the version that built it is kept: a newer Clickwheel alone changes nothing)
    return not f or extend(strip(buf), f, _clickwheelscreen().version_on(buf)) == bytes(buf)


def moved_block(buf):
    """(partition offset, length, shift) of the block that moves with the extension, in this layout
    (length None when an extension could not be added here)."""
    lay = layout(buf)
    p = lay['profile']
    shift = p.osos_len - p.next_off
    if lay['extended']:
        h = read_header(bytes(buf[lay['start']:lay['start'] + p.osos_len]))
        return lay['osos_end'], extended_block_end(buf, lay, h) - lay['osos_end'], shift
    bend = block_end(buf, lay, shift)
    return lay['osos_end'], None if bend is None else bend - lay['osos_end'], shift
