"""The Now Playing menu (hold Center) for the iPod Video 1.3 firmware: menus, views, strings, scripts.

Ported from iPod Enhanced (github.com/sd-zhang/ipod-enhanced, targets/ipod55g/actions.py and
scripts.py), Copyright (c) 2026 sd-zhang, MIT License (see THIRD_PARTY_NOTICES.txt). Clickwheel adds
Browse Composer (shown as Browse Producer when the Composers menu is renamed Producers), Browse Label
(Browse Genre without the Labels rename; it opens what picking the label opens) and checks every
Apple record it reuses. The native helpers are scripts/nowplaying/actions.c (actions.bin).

extension.py calls changes() with Apple's osos (with any byte patches) and puts the result in the
extension: resources are added or replaced (Apple's own payloads stay where they are), the script
table is rebuilt with the added functions, and three method pointers point at actions.bin.

Script bytecode (the firmware's script VM): 3b symbol, 35 member, 39 call frame, 3a argument count,
58 integer, 22 negate, 07/08 branch if false/true, 02 discard, 43 05 return true. Records: five
halfwords (id, parameters, locals, 6, code length), the code (even length), a halfword trailer.
"""
import json
import os
import struct

HERE = os.path.dirname(os.path.abspath(__file__))

# Added script functions (Apple's highest id is 5092)
OPEN, SCREEN, ALBUM, ARTIST, PARENTS, ADD, REMOVE, COMPOSER, LABEL = 5093, 5094, 5095, 5096, 5097, 5098, 5099, 5100, 5101
# Added views / lists / menus (one each for: Add to On-The-Go, Remove from On-The-Go, neither)
VIEW, LIST, MENU = 0x7100, 0x7101, 0x7102
REMOVE_VIEW, REMOVE_LIST, REMOVE_MENU = 0x7107, 0x7108, 0x7109
EMPTY_VIEW, EMPTY_LIST, EMPTY_MENU = 0x710A, 0x710B, 0x710C
# Added strings
S_ALBUM, S_ARTIST, S_ALBUM_TITLE, S_ARTIST_TITLE, S_ADD, S_REMOVE = 0x7103, 0x7104, 0x7105, 0x7106, 0x710D, 0x710E
S_COMPOSER, S_COMPOSER_TITLE = 0x710F, 0x7110
S_LABEL, S_LABEL_TITLE = 0x7111, 0x7112

# The menu's rows, in this order; patch.py --npmenu ROWS chooses which ones show (the others are left
# out; the header records them as np-hide-<row>).
ROWS = ('album', 'artist', 'composer', 'label', 'shuffle', 'repeat', 'sleep', 'otg')

# Script globals and selectors (iPod Enhanced's targets/ipod55g/README.md)
APP, RENDERER, MUSIC = 0x1392, 0x1393, 0x13A4
SEL_ARTIST, SEL_COMPOSER, SEL_ALBUM, SEL_GENRE = 0x10F, 0x110, 0x111, 0x112
# The music screen's member-pointer records of those selectors: Apple's targets, and the code's
METHODS = {0x4FCD68: (0x1E969C, 'actions_artist'), 0x4FCD70: (0x1EA5EC, 'actions_composer'),
           0x4FCD78: (0x1E8E04, 'actions_album'), 0x4FCD80: (0x1E8E80, 'actions_genre')}
# The English "Composers" string Clickwheel's Producers rename changes (osos offset; 5G partition 0x4B5A0C)
COMPOSERS_STRING = 0x4B140C
# The English "Genres" string the Labels rename changes (5G partition 0x4B5A04)
GENRES_STRING = 0x4B1404
# Picking a genre (label) in its list: script 4209 (stock, or as patch.py's 'composers' / 'albums'
# change it). Browse Label runs what follows the selection, so it opens the same screen. Each form:
# (the code before the selection, the selection and title, what follows).
PICKED = 4209
_PICK_HEAD = bytes.fromhex('3b13933500c7393a0000570000515600003c00011307002a')
_PICK_SELECT = bytes.fromhex('3b13a4350112395600003a000102')
_PICK_TITLE = bytes.fromhex('3b0fb4395863805863b03a000202')
PICKED_FORMS = {
    'artists': (_PICK_HEAD, _PICK_SELECT + _PICK_TITLE, bytes.fromhex('3b1069395400003a0001024305')),
    'composers': (_PICK_HEAD, _PICK_SELECT + _PICK_TITLE, bytes.fromhex('3b104c395400003a0001024305')),
    'albums': (_PICK_HEAD + bytes.fromhex('3b13a4350108393a000002'), _PICK_SELECT,
               bytes.fromhex('3b1054395863805863b03a0002024305')),
}


def code():
    """actions.bin and its metadata (address, symbols), checked against each other."""
    import hashlib
    with open(os.path.join(HERE, 'nowplaying', 'actions.bin'), 'rb') as f:
        blob = f.read()
    with open(os.path.join(HERE, 'nowplaying', 'actions.json')) as f:
        meta = json.load(f)
    if len(blob) != meta['size'] or hashlib.sha256(blob).hexdigest() != meta['sha256']:
        raise ValueError('scripts/nowplaying/actions.bin is damaged (does not match actions.json)')
    return blob, meta


def op(code_, n):
    return bytes([code_]) + struct.pack('>H', n)


def integer(n):
    return op(0x58, abs(n)) + (b'\x22' if n < 0 else b'')


def symbol(n):
    return op(0x3B, n)


def call(command, *args, owner=None, keep=False):
    target = symbol(command) if owner is None else symbol(owner) + op(0x35, command)
    return target + b'\x39' + b''.join(args) + op(0x3A, len(args)) + (b'' if keep else b'\x02')


def method(selector, *args, owner=APP, keep=False):
    return call(selector, *args, owner=owner, keep=keep)


def records(blob):
    """A resource holding a counted list of length-prefixed records -> the records (with length)."""
    count = struct.unpack_from('<I', blob, 0)[0]
    pos, rows = 4, []
    for _ in range(count):
        n = struct.unpack_from('<I', blob, pos)[0] + 4
        rows.append(blob[pos:pos + n])
        pos += n
    if pos != len(blob):
        raise ValueError('resource record bounds')
    return rows


def make_record(atom, code_, parameters=0, locals_=0):
    if not 0 <= atom < 0xFFFF or not 0 <= parameters <= 0xFFFF or not 0 <= locals_ <= 0xFFFF:
        raise ValueError('invalid script header')
    code_ = code_ + bytes(len(code_) % 2)      # the trailer is a halfword: keep the code length even
    if len(code_) > 0xFFFF:
        raise ValueError('script too large')
    return struct.pack('<5H', atom, parameters, locals_, 6, len(code_)) + code_ + b'\0\0'


def script_table(tcmd):
    """(header end, count, explicit ids, offsets, body start) of the TCmd 0x2380 blob."""
    head = 8 + 4 * struct.unpack_from('<H', tcmd, 6)[0]
    count, explicit = struct.unpack_from('<HH', tcmd, head)
    directory = (head + 4 + 2 * explicit + 3) & ~3
    offsets = struct.unpack_from(f'<{count + 1}I', tcmd, directory)
    body = directory + 4 * (count + 1)
    if offsets[0] != 0 or body + offsets[-1] > len(tcmd):
        raise ValueError('invalid script table bounds')
    return head, count, explicit, offsets, body


def script_functions(tcmd):
    """{id: complete record} of the script table."""
    head, count, explicit, offsets, body = script_table(tcmd)
    out = {}
    for start, end in zip(offsets, offsets[1:]):
        r = tcmd[body + start:body + end]
        atom, _, _, _, length = struct.unpack_from('<5H', r)
        if atom in out or 10 + length > len(r):
            raise ValueError('invalid script record')
        out[atom] = r
    return out


def merge_scripts(tcmd, updates, floor=None):
    """The script table with records replaced or added; Apple's order and ids stay as they are."""
    head, count, explicit, offsets, body = script_table(tcmd)
    ids = tcmd[head + 4:head + 4 + 2 * explicit]
    rows, seen = [], set()
    for start, end in zip(offsets, offsets[1:]):
        r = tcmd[body + start:body + end]
        atom = struct.unpack_from('<H', r)[0]
        if atom in seen:
            raise ValueError('duplicate original function')
        rows.append((atom, updates.get(atom, r)))
        seen.add(atom)
    added = sorted(set(updates) - seen)
    # new ids from the table's top (its first halfword, the next free name): the names below it that aren't
    # functions are the firmware's global objects (the 1G's app is name 0x5F5, after its last function 1524)
    # (floor: Apple's top, when tcmd already has new scripts that raised it)
    floor = struct.unpack_from('<H', tcmd)[0] if floor is None else floor
    if added and added[0] < floor:
        raise ValueError(f'new script id {added[0]} is below the table\'s top {floor}')
    rows.extend((a, updates[a]) for a in added)       # new functions join the explicit-id table
    for atom, r in rows:
        if len(r) < 12 or len(r) % 2 or struct.unpack_from('<H', r)[0] != atom:
            raise ValueError('invalid function record')
        if struct.unpack_from('<H', r, 8)[0] % 2 or 12 + struct.unpack_from('<H', r, 8)[0] > len(r):
            raise ValueError('invalid function trailer')
    header = bytearray(tcmd[:head])
    top = max(struct.unpack_from('<H', tcmd)[0], max(updates) + 1)
    if top > 0xFFFF:
        raise ValueError('function id overflow')
    struct.pack_into('<H', header, 0, top)
    header.extend(struct.pack('<HH', len(rows), explicit + len(added)))
    header.extend(ids + b''.join(struct.pack('<H', a) for a in added))
    header.extend(bytes(-len(header) % 4))
    positions, payload = [0], bytearray()
    for _, r in rows:
        payload.extend(r)
        positions.append(len(payload))
    header.extend(struct.pack(f'<{len(positions)}I', *positions))
    return bytes(header + payload + tcmd[body + offsets[-1]:])


def u32(b, o):
    return struct.unpack_from('<I', b, o)[0]


def changes(osos, resource, keys, hidden=frozenset()):
    """(resource updates {tag: {key: payload}}, script updates {id: record}) for Apple's osos.
    resource(tag, key) -> payload; keys(tag) -> the set of keys in Apple's directory; hidden: rows
    (ROWS) left out of the menu."""
    if set(hidden) - set(ROWS) or set(ROWS) <= set(hidden):
        raise ValueError(f'rows to hide: {sorted(hidden)} (at least one row must show)')
    finish = b'\x43\x05'
    name = bytes(osos[COMPOSERS_STRING:COMPOSERS_STRING + 9])
    if name not in (b'Composers', b'Producers'):
        raise ValueError(f'unexpected English Composers string {name!r}')
    person = 'Producer' if name == b'Producers' else 'Composer'
    genres = bytes(osos[GENRES_STRING:GENRES_STRING + 6])
    if genres not in (b'Genres', b'Labels'):
        raise ValueError(f'unexpected English Genres string {genres!r}')
    label = 'Label' if genres == b'Labels' else 'Genre'

    def title(key):
        return call(4020, integer(0x80), integer(key))

    # Hold Center: normalise the transient Now Playing controls (4252 false), title, push the actions
    # screen, and let the pending Center release go to 4008 (so it doesn't pick a row).
    opening = (call(4252, b'\x42') + title(VIEW) + method(0x88, symbol(SCREEN))
               + method(0x7C, integer(3), integer(0x6F), symbol(4008)) + finish)
    # The actions screen: Apple's menu and playback keys, background, and the view for the current
    # On-The-Go context (album selector, operation -5).
    screen = (call(4012) + call(4073) + method(0x9D, integer(0x5FBA), owner=RENDERER)
              + call(3981, method(SEL_ALBUM, integer(-5), owner=MUSIC, keep=True)) + finish)
    # Rebuild plain parents (Home 3969, Now Playing 4246, actions) without drawing them.
    parents = call(3969) + call(4246) + title(VIEW) + method(0x88, symbol(SCREEN)) + finish

    def browse(selector, heading, prop, destination):
        # The title: the name itself when the browse found its row in Apple's list (operation -8): Apple's
        # own title property of the music screen (group 0x6380), as when the name is picked from that
        # list; else the fixed heading. 07 = branch if false, 06 = jump (offsets count from the op).
        # (heading None: the destination sets the title itself.)
        heading_code = b''
        if heading is not None:
            named = call(4020, integer(0x6380), integer(prop))
            fixed = title(heading)
            heading_code = (method(selector, integer(-8), owner=MUSIC, keep=True) + op(0x07, 3 + len(named) + 3)
                            + named + op(0x06, 3 + len(fixed)) + fixed)
        show = heading_code + destination
        # 3986(PARENTS, true): rebuild the history with drawing suppressed (global 0x1394 true).
        normalize = call(3986, symbol(PARENTS), b'\x43')
        # Plain parents already (operation -4)? Then skip the rebuild (branch if true, 0x08).
        prepare = (method(SEL_ALBUM, integer(-4), owner=MUSIC, keep=True)
                   + op(0x08, 3 + len(normalize)) + normalize)
        body = (prepare + method(selector, integer(-3), owner=MUSIC, keep=True)
                + op(0x07, 3 + len(show)) + show)
        # Only with a name to browse to (operation -2); otherwise nothing happens.
        return method(selector, integer(-2), owner=MUSIC, keep=True) + op(0x07, 3 + len(body)) + body + finish

    # Albums of the artist / composer: Apple's album count (0x127) and Albums screen (4184), always
    # (Apple's 4180 skips to the songs when there is one album).
    albums = (method(0x127, owner=MUSIC) + method(0x7E, integer(3), integer(0x10))
              + method(0x88, symbol(4184)) + method(0x8C, symbol(4073)))
    scripts = {
        OPEN: make_record(OPEN, opening, parameters=1),
        SCREEN: make_record(SCREEN, screen, parameters=1),
        ALBUM: make_record(ALBUM, browse(SEL_ALBUM, S_ALBUM_TITLE, 0x63AF, call(4162, b'\x42')), parameters=1),
        ARTIST: make_record(ARTIST, browse(SEL_ARTIST, S_ARTIST_TITLE, 0x63AD, albums), parameters=1),
        COMPOSER: make_record(COMPOSER, browse(SEL_COMPOSER, S_COMPOSER_TITLE, 0x63AE, albums), parameters=1),
        PARENTS: make_record(PARENTS, parents),
    }
    for atom, operation in ((ADD, -6), (REMOVE, -7)):     # flash the row on success
        body = method(SEL_ALBUM, integer(operation), owner=MUSIC, keep=True)
        # the selected row (RENDERER.0xC7), as Apple's own add to On-The-Go flashes it (scripts 4168 ff.);
        # iPod Enhanced's 5 flashed the sixth row, whichever row Add is
        flash = method(0xCC, method(0xC7, owner=RENDERER, keep=True), owner=RENDERER)
        scripts[atom] = make_record(atom, body + op(0x07, 3 + len(flash)) + flash + finish, parameters=1)
    original = script_functions(resource('TCmd', 0x2380))
    if max(original) >= OPEN:
        raise ValueError('script ids already in use')
    # Browse Label: the genre browse, then what picking the label does after its selection (Artists,
    # Composers or the label's albums). The title: its name when found (as picking it shows), else
    # the fixed heading; in the albums form 4180 takes the title as arguments.
    picked = original[PICKED]
    size = struct.unpack_from('<H', picked, 8)[0]
    code_ = picked[10:10 + size].rstrip(b'\0')
    form = [f for f, (head, mid, tail) in PICKED_FORMS.items() if code_ == head + mid + tail]
    if len(form) != 1 or struct.unpack_from('<2H', picked, 2) != (1, 1):
        raise ValueError('unexpected label "item picked" script (4209)')
    tail = PICKED_FORMS[form[0]][2]
    if form[0] == 'albums':
        # (Apple's 0x108 before the selection resets the selections: the browse has done that.)
        named = tail[:-2]                                   # 4180(0x6380, 0x63B0): the label's name
        fixed = call(4180, integer(0x80), integer(S_LABEL_TITLE))
        if named != call(4180, integer(0x6380), integer(0x63B0)):
            raise ValueError('unexpected label albums call')
        destination = (method(SEL_GENRE, integer(-8), owner=MUSIC, keep=True) + op(0x07, 3 + len(named) + 3)
                       + named + op(0x06, 3 + len(fixed)) + fixed)
        label_script = browse(SEL_GENRE, None, None, destination)
    else:
        label_script = browse(SEL_GENRE, S_LABEL_TITLE, 0x63B0, tail[:-2])
    scripts[LABEL] = make_record(LABEL, label_script, parameters=1)
    # Now Playing's activation (4244) registers hold Center; the shared cleanup (4239) removes it.
    for atom, prefix in ((4244, method(0x7C, integer(2), integer(0x6F), symbol(OPEN))),
                         (4239, method(0x7D, integer(2), integer(0x6F)))):
        r = original[atom]
        argc, locals_ = struct.unpack_from('<2H', r, 2)
        size = struct.unpack_from('<H', r, 8)[0]
        scripts[atom] = make_record(atom, prefix + r[10:10 + size], parameters=argc, locals_=locals_)

    updates = {'View': {}, 'Menu': {}, 'Str ': {}}

    def clone(view, list_id, menu, rows):
        # A copy of Apple's Settings screen (View 0x6017: scroll container + list 0xFFFFFE85, row
        # view 0x6016) pointing at the new list and menu.
        parts = [bytearray(r) for r in records(resource('View', 0x6017))]
        for part, at, apple in ((0, 0x64, 0xFFFFFE85), (1, 0x0C, 0xFE85), (1, 0x14, 0xFFFFFE85)):
            if u32(parts[part], at) != apple:           # (+0x0C holds the id's low halfword)
                raise ValueError('unexpected Settings view layout')
            struct.pack_into('<I', parts[part], at, list_id)
        child = bytearray(resource('View', 0xFFFFFE85))
        if u32(child, 16) != 0x6016:
            raise ValueError('unexpected Settings list view')
        struct.pack_into('<I', child, 16, menu)
        updates['View'][view] = struct.pack('<I', len(parts)) + b''.join(parts)
        updates['View'][list_id] = bytes(child)
        updates['View'][menu] = resource('View', 0x6016)       # the row widget (View with the menu's id)
        updates['Menu'][menu] = struct.pack('<I', len(rows)) + b''.join(rows)

    # a plain command row: the Music menu's first (only its length and the fields set below differ
    # between its rows); only the first is read, since its rows may be reordered and some hidden after
    # its count (patch.py musicorder)
    music = resource('Menu', 0x5F78)
    action = music[4:4 + struct.unpack_from('<I', music, 4)[0] + 4]

    def row(command, label):
        r = bytearray(action)
        for at, value in ((4, 0x20), (12, command * 4 + 2), (20, label), (24, label), (32, label)):
            struct.pack_into('<I', r, at, value)
        return bytes(r)

    settings = records(resource('Menu', 0x6016))
    built = {'album': row(ALBUM, S_ALBUM), 'artist': row(ARTIST, S_ARTIST), 'composer': row(COMPOSER, S_COMPOSER),
             'label': row(LABEL, S_LABEL)}
    # Shuffle and Repeat: Apple's own Settings rows (property 0x6057 / 0x605B, group 0x6000), toggled
    # in place by command 4320.
    for name, index, prop in (('shuffle', 2, 0x6057), ('repeat', 3, 0x605B)):
        r = bytearray(settings[index])
        if prop.to_bytes(2, 'little') not in bytes(r) or 0x6000.to_bytes(2, 'little') not in bytes(r):
            raise ValueError(f'unexpected Settings row {index}')
        struct.pack_into('<I', r, 4, 0x22)
        struct.pack_into('<H', r, 22, 0)
        built[name] = bytes(r)
    # Sleep Timer: Apple's Clock row (command 4326, setting 0x6081/0x6000 and its duration choices),
    # without its Clock visibility condition.
    sleep = [r for r in records(resource('Menu', 0x6181)) if u32(r, 12) == 4326 * 4 + 2]
    if len(sleep) != 1 or 0x6081.to_bytes(2, 'little') not in sleep[0]:
        raise ValueError('unexpected Sleep Timer row')
    sleep = bytearray(sleep[0])
    struct.pack_into('<I', sleep, 4, 0x22)
    struct.pack_into('<H', sleep, 26, 0)
    built['sleep'] = bytes(sleep)
    rows = [built[n] for n in ROWS if n in built and n not in hidden]
    otg = [] if 'otg' in hidden else None           # (the On-The-Go row depends on what's playing)
    clone(VIEW, LIST, MENU, rows + (otg if otg is not None else [row(ADD, S_ADD)]))
    clone(REMOVE_VIEW, REMOVE_LIST, REMOVE_MENU, rows + (otg if otg is not None else [row(REMOVE, S_REMOVE)]))
    clone(EMPTY_VIEW, EMPTY_LIST, EMPTY_MENU, rows)
    # Register the three screens with the root view (0x5E15), like Apple's Settings screen.
    root = records(resource('View', 0x5E15))
    template = [r for r in root if u32(r, 12) == 0x6017]
    if len(template) != 1:
        raise ValueError('unexpected root view')
    for view in (VIEW, REMOVE_VIEW, EMPTY_VIEW):
        r = bytearray(template[0])
        struct.pack_into('<I', r, 12, view)
        root.append(bytes(r))
    updates['View'][0x5E15] = struct.pack('<I', len(root)) + b''.join(root)
    for key, text in ((VIEW, 'Now Playing'), (S_ALBUM, 'Browse Album'), (S_ARTIST, 'Browse Artist'),
                      (S_COMPOSER, f'Browse {person}'), (S_LABEL, f'Browse {label}'),
                      (S_LABEL_TITLE, f'{label}s'), (S_ALBUM_TITLE, 'Album Songs'),
                      (S_ARTIST_TITLE, 'Artist Albums'), (S_COMPOSER_TITLE, f'{person} Albums'),
                      (S_ADD, 'Add to On-The-Go'), (S_REMOVE, 'Remove from On-The-Go')):
        updates['Str '][key] = text.encode() + b'\0'
    for tag, new in updates.items():
        if any(k in keys(tag) for k in new if k != 0x5E15):
            raise ValueError('resource id already in use')
    return updates, scripts


# ---------------------------------------------------------------------------------------------
# The iPod 4G 3.1.1: the same menu: Browse Album / Artist / Composer / Genre (native code actions_4g.c) and
# Apple's own rows Shuffle, Repeat, Sleep Timer; On-The-Go is still to come (docs/REVERSE_ENGINEERING.md,
# "iPod 4G 3.1.1": every Video script here has its 4G counterpart listed there).

ROWS_4G = ('album', 'artist', 'composer', 'label', 'shuffle', 'repeat', 'sleep', 'otg')
OPEN_4G, SCREEN_4G = 2539, 2540         # (the 4G's table ends at 2535; clickwheelscreen.py uses 2536-2538)
ALBUM_4G, ARTIST_4G, COMPOSER_4G, LABEL_4G = 2541, 2542, 2543, 2544
# Per Browse row: the history rebuilt before it (Home, Now Playing, the menu) and the menu's screen there,
# which shows the menu on that row (operation -16 - row: actions_4g.c), so Menu goes back to it
PARENTS_4G = {'album': 2545, 'artist': 2546, 'composer': 2547, 'label': 2548}
BACK_4G = {'album': 2549, 'artist': 2550, 'composer': 2551, 'label': 2552}
ADD_4G, REMOVE_4G = 2553, 2554          # Add to / Remove from On-The-Go (operations -6 / -7)
# The music screen's select methods (scripts) and the native table's words that hold Apple's functions for
# them: the Browse code (actions_4g.c) takes their place. (the Video's METHODS)
MUSIC_4G = 0x09AD
SELECT_4G = {'artist': 0xE8, 'composer': 0xE9, 'album': 0xEA, 'genre': 0xEB}
METHODS_4G = {0x1E0060: (0xC560C, 'actions4g_artist'), 0x1E0064: (0xC593C, 'actions4g_composer'),
              0x1E0068: (0xC5430, 'actions4g_album'), 0x1E006C: (0xC5FFC, 'actions4g_genre')}
# What Apple's "picked" script for each does after its select: the title (the selected row's name,
# property group 0x3300) and the list that opens next (2109 artist, 2086 composer, 2093 album, 2115 genre).
PICKED_4G = {'artist': (2109, 0x331B, (0x82A,)), 'composer': (2086, 0x331C, (0x82A,)),
             'album': (2093, 0x331D, (0x81A,)),
             # genre: Artists (Apple's), Composers (patch.py composers) or the label's albums (albums)
             'genre': (2115, 0x331E, (0x83B, 0x823, 0x82A))}
# The English strings the rows' names follow (patch.py's renames change them in place)
GENRES_4G, COMPOSERS_4G = 0x25F6, 0x25F7


def code_4g():
    """actions_4g.bin and its metadata, checked against each other (as code())."""
    import hashlib
    with open(os.path.join(HERE, 'nowplaying', 'actions_4g.bin'), 'rb') as f:
        blob = f.read()
    with open(os.path.join(HERE, 'nowplaying', 'actions_4g.json')) as f:
        meta = json.load(f)
    if len(blob) != meta['size'] or hashlib.sha256(blob).hexdigest() != meta['sha256']:
        raise ValueError('scripts/nowplaying/actions_4g.bin is damaged (does not match actions_4g.json)')
    return blob, meta
G4 = dict(app=0x099D, renderer=0x099E, register=0x6A, remove=0x6B, push=0x76, set_background=0x8A,
          title=0x76B, show_view=0x74A, after_push=0x79E, background=0x261D,
          reset_controls=2030,           # the Video's 4252
          swallow_release=1888,          # 4008: the pending Center release goes here
          menu_keys=1892,                # 4012
          activate=2015, cleanup=2019,   # 4244, 4239
          settings_menu=0x278D, settings_view=0x278E, list_view=0xFFFFFF09, list_at=0x5C, root_view=0x250D,
          clock_menu=0x4581, sleep_command=2160, setting_group=0x2780, label_at=20,
          home=1855,                     # the Video's 3969
          now_playing=2012,              # 4246 (the main menu's Now Playing row)
          without_drawing=1869,          # 3986: run a script with drawing suppressed
          title_group=0x3300)


def changes_4g(osos, resource, keys, hidden=frozenset()):
    """(resource updates, script updates) of the Now Playing menu on the 4G, as changes() for the Video."""
    F = G4
    if set(hidden) - set(ROWS_4G) or set(ROWS_4G) - {'otg'} <= set(hidden):
        raise ValueError(f'rows to hide: {sorted(hidden)} (at least one of {", ".join(ROWS_4G[:-1])} must show)')
    finish = b'\x43\x05'
    title = call(F['title'], integer(0x80), integer(VIEW))
    # Hold Center: Now Playing's own controls back to normal, the title, push the screen, its top row (the
    # screen is kept between opens, so its list would keep the row last used: operation -16 - 0, which
    # changes nothing unless the menu has the focus), and let the pending Center release go to Apple's
    # swallow script (so it doesn't pick a row): the Video's OPEN.
    opening = (call(F['reset_controls'], b'\x42') + title + method(F['push'], symbol(SCREEN_4G), owner=F['app'])
               + method(SELECT_4G['album'], integer(-16), owner=MUSIC_4G)
               + method(F['register'], integer(3), integer(0x6F), symbol(F['swallow_release']), owner=F['app']) + finish)
    shown = (call(F['menu_keys']) + call(F['after_push'])
             + method(F['set_background'], integer(F['background']), owner=F['renderer'])
             # the menu's copy for what plays: with Add to / Remove from On-The-Go, or neither (operation -5)
             + call(F['show_view'], method(SELECT_4G['album'], integer(-5), owner=MUSIC_4G, keep=True)))
    screen = shown + finish
    original = script_functions(resource('TCmd', 0x2380))
    ours = ({OPEN_4G, SCREEN_4G, ALBUM_4G, ARTIST_4G, COMPOSER_4G, LABEL_4G, ADD_4G, REMOVE_4G}
            | set(PARENTS_4G.values()) | set(BACK_4G.values()))
    if ours & set(original):
        raise ValueError('script ids already in use')
    scripts = {OPEN_4G: make_record(OPEN_4G, opening, parameters=1),
               SCREEN_4G: make_record(SCREEN_4G, screen, parameters=1)}
    # On-The-Go: the native code adds or removes the playing song (-6 / -7); on success the selected row
    # flashes, as Apple's own add does (RENDERER.0xAF of the selected row, RENDERER.0xAA: scripts 2078 ff.)
    flash = method(0xAF, method(0xAA, owner=F['renderer'], keep=True), owner=F['renderer'])
    for atom, operation in ((ADD_4G, -6), (REMOVE_4G, -7)):
        body = method(SELECT_4G['album'], integer(operation), owner=MUSIC_4G, keep=True)
        scripts[atom] = make_record(atom, body + op(0x07, 3 + len(flash)) + flash + finish, parameters=1)
    # Browse: the native code finds the playing song's name in Apple's list and selects its row with Apple's
    # own select function (actions_4g.c); then what Apple's picked script does next: the title (the selected
    # row's name) and the next list. Before it, the history is rebuilt as Home, Now Playing, this menu
    # without drawing (as on the Video), since the browse resets the music screen's selections. The menu
    # there is the Browse row's own screen: the menu shown on that row (hold Center opens it on the top row).
    showing = [n for n in ROWS_4G if n not in hidden]
    for name in PARENTS_4G:
        row = showing.index(name) if name in showing else 0
        scripts[BACK_4G[name]] = make_record(BACK_4G[name], shown + method(SELECT_4G['album'], integer(-16 - row),
                                                                          owner=MUSIC_4G) + finish, parameters=1)
        scripts[PARENTS_4G[name]] = make_record(PARENTS_4G[name], call(F['home']) + call(F['now_playing']) + title
                                                + method(F['push'], symbol(BACK_4G[name]), owner=F['app']) + finish)
    for atom, kind in ((ALBUM_4G, 'album'), (ARTIST_4G, 'artist'), (COMPOSER_4G, 'composer'), (LABEL_4G, 'genre')):
        picked_atom, prop, targets = PICKED_4G[kind]
        sel = SELECT_4G[kind]
        picked = original[picked_atom]
        size = struct.unpack_from('<H', picked, 8)[0]
        c = picked[10:10 + size].rstrip(b'\0')
        head = (symbol(F['renderer']) + op(0x35, 0xAA) + bytes.fromhex('393a0000570000515600003c00011307002a')
                + method(sel, op(0x56, 0), owner=MUSIC_4G))
        title_call = call(F['title'], integer(F['title_group']), integer(prop))
        form = [t for t in targets if c == head + title_call + call(t, op(0x54, 0)) + finish]
        if len(form) != 1 or struct.unpack_from('<2H', picked, 2) != (1, 1):
            raise ValueError(f'unexpected "item picked" script {picked_atom} ({kind})')
        tail = title_call + call(form[0], integer(0))
        normalize = call(F['without_drawing'], symbol(PARENTS_4G['label' if kind == 'genre' else kind]), b'\x43')
        body = normalize + method(sel, integer(-3), owner=MUSIC_4G, keep=True) + op(0x07, 3 + len(tail)) + tail
        code_ = method(sel, integer(-2), owner=MUSIC_4G, keep=True) + op(0x07, 3 + len(body)) + body + finish
        scripts[atom] = make_record(atom, code_, parameters=1)
    # Now Playing's activation registers hold Center; its cleanup removes it (the Video's 4244 / 4239).
    for atom, prefix in ((F['activate'], method(F['register'], integer(2), integer(0x6F), symbol(OPEN_4G), owner=F['app'])),
                         (F['cleanup'], method(F['remove'], integer(2), integer(0x6F), owner=F['app']))):
        r = original[atom]
        argc, locals_ = struct.unpack_from('<2H', r, 2)
        size = struct.unpack_from('<H', r, 8)[0]
        scripts[atom] = make_record(atom, prefix + r[10:10 + size], parameters=argc, locals_=locals_)

    label_at = F['label_at']

    def unconditional(r):           # shown always: no visibility condition (the halfword after the label)
        r = bytearray(r)
        struct.pack_into('<I', r, 4, 0x22)
        struct.pack_into('<H', r, label_at + 2, 0)
        return bytes(r)

    settings = records(resource('Menu', F['settings_menu']))
    built = {}
    # Shuffle and Repeat: Apple's own Settings rows (setting 0x27B5 / 0x27B9 in group 0x2780), toggled in
    # place by their command (2155)
    for name, index, prop in (('shuffle', 2, 0x27B5), ('repeat', 3, 0x27B9)):
        r = settings[index]
        if (u32(r, 24), u32(r, 28)) != (prop, F['setting_group']) or u32(r, 12) != 2155 * 4 + 2:
            raise ValueError(f'unexpected Settings row {index}')
        built[name] = unconditional(r)
    # Sleep Timer: Apple's row in the Clock menu (command 2160, setting 0x27D9 and its choices)
    sleep = [r for r in records(resource('Menu', F['clock_menu'])) if u32(r, 12) == F['sleep_command'] * 4 + 2]
    if len(sleep) != 1 or (u32(sleep[0], 24), u32(sleep[0], 28)) != (0x27D9, F['setting_group']):
        raise ValueError('unexpected Sleep Timer row')
    built['sleep'] = unconditional(sleep[0])
    # the Browse rows: Apple's About row (Settings row 0, with its arrow) with the command and label changed
    about = settings[0]
    if u32(about, 12) != 1902 * 4 + 2:
        raise ValueError('unexpected About row')

    def browse_row(command, label):
        r = bytearray(unconditional(about))
        struct.pack_into('<I', r, 12, command * 4 + 2)
        struct.pack_into('<HH', r, label_at, label, 0)
        struct.pack_into('<I', r, 32, label)
        return bytes(r)
    genres = resource('Str ', GENRES_4G).rstrip(b'\0')
    composers = resource('Str ', COMPOSERS_4G).rstrip(b'\0')
    if genres not in (b'Genres', b'Labels') or composers not in (b'Composers', b'Producers'):
        raise ValueError(f'unexpected Genres / Composers strings {genres!r} {composers!r}')
    person = 'Producer' if composers == b'Producers' else 'Composer'
    label = 'Label' if genres == b'Labels' else 'Genre'
    built.update(album=browse_row(ALBUM_4G, S_ALBUM), artist=browse_row(ARTIST_4G, S_ARTIST),
                 composer=browse_row(COMPOSER_4G, S_COMPOSER), label=browse_row(LABEL_4G, S_LABEL))
    rows = [built[n] for n in ROWS_4G if n not in hidden and n != 'otg']

    def action_row(command, label):         # a plain row (no arrow: as the main menu's Shuffle Songs)
        r = bytearray(browse_row(command, label))
        struct.pack_into('<II', r, 24, 0, 0x5001)
        return bytes(r)
    otg = [] if 'otg' in hidden else None

    updates = {'View': {}, 'Menu': {}, 'Str ': {}}

    def clone(view, list_id, menu, menu_rows):
        # A copy of Apple's Settings screen (View 0x278E: container + list 0xFFFFFF09, row view 0x278D)
        # pointing at the new list and menu
        parts = [bytearray(r) for r in records(resource('View', F['settings_view']))]
        lv = F['list_view']
        for part, at, apple in ((0, F['list_at'], lv), (1, 0x0C, lv & 0xFFFF), (1, 0x14, lv)):
            if u32(parts[part], at) != apple:
                raise ValueError('unexpected Settings view layout')
            struct.pack_into('<I', parts[part], at, list_id)
        child = bytearray(resource('View', lv))
        if u32(child, 16) != F['settings_menu'] or (u32(child, 20), u32(child, 24)) != (0x2B00, 0):
            raise ValueError('unexpected Settings list view')
        struct.pack_into('<I', child, 16, menu)
        # +20/+24: the setting (group, property) that keeps the list's selected row: (0x2B00, language) for
        # the Language list, (0x2B00, 0) for Settings. Our menu opened on a fixed row with it (device: "Browse
        # Label" every time), so the list keeps none, as Apple's sub-lists (Clock, …: 0xFFFFFFFF): the top row.
        struct.pack_into('<I', child, 20, 0xFFFFFFFF)
        updates['View'][view] = struct.pack('<I', len(parts)) + b''.join(parts)
        updates['View'][list_id] = bytes(child)
        updates['View'][menu] = resource('View', F['settings_menu'])     # the row widget
        updates['Menu'][menu] = struct.pack('<I', len(menu_rows)) + b''.join(menu_rows)

    # three copies, as on the Video: with Add to On-The-Go, with Remove from On-The-Go, with neither
    clone(VIEW, LIST, MENU, rows + (otg if otg is not None else [action_row(ADD_4G, S_ADD)]))
    clone(REMOVE_VIEW, REMOVE_LIST, REMOVE_MENU, rows + (otg if otg is not None else [action_row(REMOVE_4G, S_REMOVE)]))
    clone(EMPTY_VIEW, EMPTY_LIST, EMPTY_MENU, rows)
    root = records(resource('View', F['root_view']))
    template = [r for r in root if u32(r, 12) == F['settings_view']]
    if len(template) != 1:
        raise ValueError('unexpected root view')
    for view in (VIEW, REMOVE_VIEW, EMPTY_VIEW):
        r = bytearray(template[0])
        struct.pack_into('<I', r, 12, view)
        root.append(bytes(r))
    updates['View'][F['root_view']] = struct.pack('<I', len(root)) + b''.join(root)
    updates['Str '][VIEW] = b'Now Playing\0'
    for key, text in ((S_ALBUM, 'Browse Album'), (S_ARTIST, 'Browse Artist'), (S_COMPOSER, f'Browse {person}'),
                      (S_LABEL, f'Browse {label}'), (S_ADD, 'Add to On-The-Go'), (S_REMOVE, 'Remove from On-The-Go')):
        updates['Str '][key] = text.encode() + b'\0'
    for tag, new in updates.items():
        if any(k in keys(tag) for k in new if k != F['root_view']):
            raise ValueError('resource id already in use')
    return updates, scripts


# ---------------------------------------------------------------------------------------------
# The iPod 1G 1.5: the same menu with Apple's own rows only (Shuffle, Repeat, Sleep Timer: no native code on
# the 1G yet). Its counterparts (docs/REVERSE_ENGINEERING.md, "iPod 1G"): app methods the 4G's - 0xC, the
# Center key 0x6F as on the 4G (0x6E is Menu: Apple's hold-Menu backlight script 1375 is registered for it, so a
# first build that took 0x6E for Center took over the backlight hold; device 2026-12-17), Now Playing's screen
# 1313 and cleanup 1316 (the 4G's 2015 / 2019); Apple's three rows from Settings (Menu 0x278E rows 2, 3, 9).
# The pending Center release goes to an empty script of our own (the 1G's 1215 swallows Menu's).

ROWS_1G = ('album', 'artist', 'composer', 'label', 'shuffle', 'repeat', 'sleep')
OPEN_1G, SCREEN_1G, NOTHING_1G = 1578, 1579, 1580   # (from the table's top, 1575: the names 1525-1574 are the
                                         # firmware's globals, e.g. the app 0x5F5; clickwheelscreen.py uses 1575-1577)
# Center on the 1G's Now Playing scrubs on the press (Apple's 1308 sets the press handler to 1324), so a hold
# showed the scrubbing bar first: the press now only arms the release (ARM), whose handler (ENTER) drops itself
# and starts Apple's scrubbing; a hold opens the menu, whose release handler is the empty script instead.
ARM_1G, ENTER_1G = 1581, 1582
# Browse (native code actions_1g.c, the 4G's with the 1G's addresses: docs/REVERSE_ENGINEERING.md, "iPod 1G"):
# the music screen's select methods MUSIC.0xD0-0xD3 (the method table's words 0x2164D4..E0) and Apple's picked
# scripts (artist 1365, composer 1353, album 1359, genre 1370): the title (group 0x3300) and the next list
ALBUM_1G, ARTIST_1G, COMPOSER_1G, LABEL_1G, PARENTS_1G = 1583, 1584, 1585, 1586, 1587
MUSIC_1G = 0x05FD
SELECT_1G = {'artist': 0xD0, 'composer': 0xD1, 'album': 0xD2, 'genre': 0xD3}
METHODS_1G = {0x2164D4: (0x5BD10, 'actions1g_artist'), 0x2164D8: (0x5BD84, 'actions1g_composer'),
              0x2164DC: (0x5BDF8, 'actions1g_album'), 0x2164E0: (0x5BE74, 'actions1g_genre')}
# genre: Artists (Apple's), Composers (patch.py composers) or the label's albums (albums)
PICKED_1G = {'artist': (1365, 0x330F, (0x54C,)), 'composer': (1353, 0x3310, (0x54C,)),
             'album': (1359, 0x3311, (0x541,)), 'genre': (1370, 0x3312, (0x553, 0x546, 0x54C))}
GENRES_1G, COMPOSERS_1G = 0x25AC, 0x25AD          # the main menu's Genres / Composers (the renames follow)
HOME_1G, NOW_PLAYING_1G = 1195, 1310              # the 4G's 1855 / 2012 (the main menu's Now Playing row)


def code_1g():
    """actions_1g.bin and its metadata, checked against each other (as code())."""
    import hashlib
    with open(os.path.join(HERE, 'nowplaying', 'actions_1g.bin'), 'rb') as f:
        blob = f.read()
    with open(os.path.join(HERE, 'nowplaying', 'actions_1g.json')) as f:
        meta = json.load(f)
    if len(blob) != meta['size'] or hashlib.sha256(blob).hexdigest() != meta['sha256']:
        raise ValueError('scripts/nowplaying/actions_1g.bin is damaged (does not match actions_1g.json)')
    return blob, meta
SCRUB_SET_1G, SCRUB_1G, SET_PRESS_1G = 1308, 1324, 0x4C0
G1 = dict(app=0x05F5, renderer=0x05F6, register=0x5E, remove=0x5F, push=0x6A, set_background=0x7D,
          title=0x4CC, show_view=0x4B2, after_push=0x4EE, animate=0x5F7, background=0x25C7, center=0x6F,
          menu_keys=1221, activate=1313, cleanup=1316,
          settings_menu=0x278E, settings_view=0x259F, list_view=0xFFFFFF33, list_at=0x5C, root_view=0x250D,
          setting_group=0x2780, toggle=1404, sleep_command=1406, label_at=20)


def changes_1g(osos, resource, keys, hidden=frozenset()):
    """(resource updates, script updates) of the Now Playing menu on the 1G, as changes_4g() for the 4G."""
    F = G1
    if set(hidden) - set(ROWS_1G) or set(ROWS_1G) <= set(hidden):
        raise ValueError(f'rows to hide: {sorted(hidden)} (at least one of {", ".join(ROWS_1G)} must show)')
    finish = b'\x43\x05'
    title = call(F['title'], integer(0x80), integer(VIEW))
    # Hold Center: the title, push the screen, and let the pending Center release go to an empty script (so it
    # doesn't pick a row); the screen is kept between opens, so its list gets the top row again (operation -16 of
    # the album select method, native: actions_1g.c)
    opening = (title + method(F['push'], symbol(SCREEN_1G), owner=F['app'])
               + method(SELECT_1G['album'], integer(-16), owner=MUSIC_1G)
               + method(F['register'], integer(3), integer(F['center']), symbol(NOTHING_1G), owner=F['app'])
               + finish)
    screen = (call(F['menu_keys']) + call(F['after_push'])
              + method(F['set_background'], integer(F['background']), owner=F['renderer'])
              + call(F['show_view'], integer(VIEW)) + finish)
    original = script_functions(resource('TCmd', 0x2380))
    if {OPEN_1G, SCREEN_1G, NOTHING_1G} & set(original):
        raise ValueError('script ids already in use')
    scripts = {OPEN_1G: make_record(OPEN_1G, opening, parameters=1),
               SCREEN_1G: make_record(SCREEN_1G, screen, parameters=1),
               NOTHING_1G: make_record(NOTHING_1G, finish, parameters=1)}
    if {ARM_1G, ENTER_1G, ALBUM_1G, ARTIST_1G, COMPOSER_1G, LABEL_1G, PARENTS_1G} & set(original):
        raise ValueError('script ids already in use')
    # Browse: the native code finds the playing song's name in Apple's list and selects its row with Apple's
    # own select function; then what Apple's picked script does next: the title (the selected row's name) and
    # the next list. Before it, the history is rebuilt as Home, Now Playing, this menu, without the slide
    # animation: the global 0x5F7 (show_view 1202 animates only when it is true) saved in a local, false, and
    # restored, as Apple's 1471 does (the 4G also skips the drawing; the 1G's show_view has no such flag).
    animate = F['animate']
    quiet = symbol(animate) + op(0x57, 0) + b'\x51' + op(0x6C, animate) + b'\x42' + op(0x6D, animate) + b'\x02'
    loud = op(0x6C, animate) + op(0x56, 0) + op(0x6D, animate) + b'\x02'
    r = original[F['show_view']]
    if not r[10:].startswith(symbol(animate) + op(0x07, 0x88)):
        raise ValueError('unexpected show_view script (1202)')
    scripts[PARENTS_1G] = make_record(PARENTS_1G, quiet + call(HOME_1G) + call(NOW_PLAYING_1G) + title
                                      + method(F['push'], symbol(SCREEN_1G), owner=F['app']) + loud + finish,
                                      locals_=1)
    for atom, kind in ((ALBUM_1G, 'album'), (ARTIST_1G, 'artist'), (COMPOSER_1G, 'composer'), (LABEL_1G, 'genre')):
        picked_atom, prop, targets = PICKED_1G[kind]
        sel = SELECT_1G[kind]
        picked = original[picked_atom]
        size = struct.unpack_from('<H', picked, 8)[0]
        c = picked[10:10 + size].rstrip(b'\0')
        head = (symbol(F['renderer']) + op(0x35, 0x9C) + bytes.fromhex('393a0000570000515600003c00011307002a')
                + method(sel, op(0x56, 0), owner=MUSIC_1G))
        title_call = call(F['title'], integer(0x3300), integer(prop))
        form = [t for t in targets if c == head + title_call + call(t, op(0x54, 0)) + finish]
        if len(form) != 1 or struct.unpack_from('<2H', picked, 2) != (1, 1):
            raise ValueError(f'unexpected "item picked" script {picked_atom} ({kind})')
        tail = title_call + call(form[0], integer(0))
        body = (call(PARENTS_1G) + method(sel, integer(-3), owner=MUSIC_1G, keep=True)
                + op(0x07, 3 + len(tail)) + tail)
        code_ = method(sel, integer(-2), owner=MUSIC_1G, keep=True) + op(0x07, 3 + len(body)) + body + finish
        scripts[atom] = make_record(atom, code_, parameters=1)
    # scrubbing on the release of a short press (see ARM_1G): Apple's 1308 is 0x4C0(1324) (set the Center
    # press handler); it becomes 0x4C0(ARM)
    r = original[SCRUB_SET_1G]
    size = struct.unpack_from('<H', r, 8)[0]
    apple = r[10:10 + size]
    if apple.rstrip(b'\0') != call(SET_PRESS_1G, symbol(SCRUB_1G)) or struct.unpack_from('<2H', r, 2) != (0, 0):
        raise ValueError('unexpected Now Playing Center script (1308)')
    scripts[SCRUB_SET_1G] = make_record(SCRUB_SET_1G, call(SET_PRESS_1G, symbol(ARM_1G)))
    scripts[ARM_1G] = make_record(ARM_1G, method(F['register'], integer(3), integer(F['center']), symbol(ENTER_1G),
                                                 owner=F['app']) + finish, parameters=1)
    scripts[ENTER_1G] = make_record(ENTER_1G, method(F['remove'], integer(3), integer(F['center']), owner=F['app'])
                                    + call(SCRUB_1G) + finish, parameters=1)
    # Now Playing's screen registers hold Center (and drops the menu's release handler); its cleanup removes it
    for atom, prefix in ((F['activate'], method(F['remove'], integer(3), integer(F['center']), owner=F['app'])
                          + method(F['register'], integer(2), integer(F['center']), symbol(OPEN_1G), owner=F['app'])),
                         (F['cleanup'], method(F['remove'], integer(2), integer(F['center']), owner=F['app']))):
        r = original[atom]
        argc, locals_ = struct.unpack_from('<2H', r, 2)
        size = struct.unpack_from('<H', r, 8)[0]
        scripts[atom] = make_record(atom, prefix + r[10:10 + size], parameters=argc, locals_=locals_)

    label_at = F['label_at']

    def unconditional(r):
        r = bytearray(r)
        struct.pack_into('<I', r, 4, 0x22)
        struct.pack_into('<H', r, label_at + 2, 0)
        return bytes(r)

    settings = records(resource('Menu', F['settings_menu']))
    built = {}
    for name, index, prop in (('shuffle', 2, 0x27A5), ('repeat', 3, 0x27A9)):
        r = settings[index]
        if (u32(r, 24), u32(r, 28)) != (prop, F['setting_group']) or u32(r, 12) != F['toggle'] * 4 + 2:
            raise ValueError(f'unexpected Settings row {index}')
        built[name] = unconditional(r)
    sleep = [r for r in settings if u32(r, 12) == F['sleep_command'] * 4 + 2]
    if len(sleep) != 1 or (u32(sleep[0], 24), u32(sleep[0], 28)) != (0x27C9, F['setting_group']):
        raise ValueError('unexpected Sleep Timer row')
    built['sleep'] = unconditional(sleep[0])
    # the Browse rows: Apple's About row (Settings row 0, with its arrow) with the command and label changed
    about = settings[0]
    if u32(about, 12) != 1231 * 4 + 2:
        raise ValueError('unexpected About row')

    def browse_row(command, label):
        r = bytearray(unconditional(about))
        struct.pack_into('<I', r, 12, command * 4 + 2)
        struct.pack_into('<HH', r, label_at, label, 0)
        struct.pack_into('<I', r, 32, label)
        return bytes(r)
    genres = resource('Str ', GENRES_1G).rstrip(b'\0')
    composers = resource('Str ', COMPOSERS_1G).rstrip(b'\0')
    if genres not in (b'Genres', b'Labels') or composers not in (b'Composers', b'Producers'):
        raise ValueError(f'unexpected Genres / Composers strings {genres!r} {composers!r}')
    person = 'Producer' if composers == b'Producers' else 'Composer'
    label = 'Label' if genres == b'Labels' else 'Genre'
    built.update(album=browse_row(ALBUM_1G, S_ALBUM), artist=browse_row(ARTIST_1G, S_ARTIST),
                 composer=browse_row(COMPOSER_1G, S_COMPOSER), label=browse_row(LABEL_1G, S_LABEL))
    rows = [built[n] for n in ROWS_1G if n not in hidden]

    updates = {'View': {}, 'Menu': {}, 'Str ': {}}
    parts = [bytearray(r) for r in records(resource('View', F['settings_view']))]
    lv = F['list_view']
    for part, at, apple in ((0, F['list_at'], lv), (1, 0x0C, lv & 0xFFFF), (1, 0x14, lv)):
        if u32(parts[part], at) != apple:
            raise ValueError('unexpected Settings view layout')
        struct.pack_into('<I', parts[part], at, LIST)
    child = bytearray(resource('View', lv))
    if u32(child, 16) != F['settings_menu'] or (u32(child, 20), u32(child, 24)) != (0x2B00, 0):
        raise ValueError('unexpected Settings list view')
    struct.pack_into('<I', child, 16, MENU)
    struct.pack_into('<I', child, 20, 0xFFFFFFFF)       # no setting keeps its selected row (as the 4G's)
    updates['View'][VIEW] = struct.pack('<I', len(parts)) + b''.join(parts)
    updates['View'][LIST] = bytes(child)
    updates['View'][MENU] = resource('View', F['settings_menu'])     # the row widget
    updates['Menu'][MENU] = struct.pack('<I', len(rows)) + b''.join(rows)
    root = records(resource('View', F['root_view']))
    template = [r for r in root if u32(r, 12) == F['settings_view']]
    if len(template) != 1:
        raise ValueError('unexpected root view')
    r = bytearray(template[0])
    struct.pack_into('<I', r, 12, VIEW)
    root.append(bytes(r))
    updates['View'][F['root_view']] = struct.pack('<I', len(root)) + b''.join(root)
    updates['Str '][VIEW] = b'Now Playing\0'
    for key, text in ((S_ALBUM, 'Browse Album'), (S_ARTIST, 'Browse Artist'), (S_COMPOSER, f'Browse {person}'),
                      (S_LABEL, f'Browse {label}')):
        updates['Str '][key] = text.encode() + b'\0'
    for tag, new in updates.items():
        if any(k in keys(tag) for k in new if k != F['root_view']):
            raise ValueError('resource id already in use')
    return updates, scripts
