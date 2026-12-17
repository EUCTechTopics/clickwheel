"""The Clickwheel screen (iPod Video 1.3): Settings ▸ Clickwheel, right after About, lists what Clickwheel
changed on this iPod, one row each (a debug view on the iPod itself).

It lives in the extension (scripts/extension.py) and comes with every extension: extend() works out the
rows from the partition it extends (lines()), so the same firmware always gets the same screen and
is_current() stays exact. Nothing is read on the iPod at run time: the rows are fixed text. The first
row is the version of Clickwheel that built it (patch.py --built-by, from the app): is_current() reads
it back from the iPod (version_on()), so a newer Clickwheel alone doesn't make the extension outdated.

The screen is a copy of Apple's Settings screen (View 0x6017, as nowplaying.py's), opened the way Apple
opens Settings (script 4305: title, push the screen script, 4073; the screen script 4306: background,
then 3981 with the view). Its rows are Apple's About row (Menu 0x6016, row 0) without its arrow (the
word Apple's leaf rows have) and visibility condition, with a command that does nothing; the Settings
row is About's own copy, without the visibility condition.
"""
import importlib.util
import os
import re
import struct
import sys

# Added script functions (nowplaying.py uses 5093-5101)
OPEN, SCREEN, NOTHING = 5110, 5111, 5112
# Added view, list and menu (nowplaying.py uses 0x7100-0x7112), the title / Settings row string, and
# the rows' strings from S_ROWS on
VIEW, LIST, MENU, S_TITLE = 0x7120, 0x7121, 0x7122, 0x7123
S_ROWS = 0x7124
MAX_ROWS = 40
VERSION_ROW = 'Version '
BUILT_BY = re.compile(r'[0-9A-Za-z][0-9A-Za-z .()+-]{0,29}')    # e.g. "0.14.0 (412)"

SETTINGS_MENU, SETTINGS_VIEW, ROOT_VIEW = 0x6016, 0x6017, 0x5E15
ABOUT_COMMAND, ABOUT_LABEL = 4023, 0xFF7B
PLAIN = 0x7A010000          # what Apple's leaf rows (Cancel, Reset, Shuffle Songs) have where About has its arrow
BACKGROUND = 0x5FBA

# Apple's numbers per firmware (the 4G's from docs/REVERSE_ENGINEERING.md, "iPod 4G 3.1.1"): the Settings
# menu, screen, list and root view, where the screen names its list, the About row (command, label), the
# objects and methods the scripts use (app, renderer, push a screen, set the background), Apple's title,
# after-push and show-view scripts, the background, the new scripts' ids (above the table's highest), and
# the row's fields: the label halfword (its visibility condition after it), and the words that hold
# the arrow (what a leaf row has there instead).
FIRMWARE = {
    'video': dict(settings_menu=SETTINGS_MENU, settings_view=SETTINGS_VIEW, list_view=0xFFFFFE85, list_at=0x64,
                  root_view=ROOT_VIEW, about=(ABOUT_COMMAND, ABOUT_LABEL), app=0x1392, renderer=0x1393,
                  push=0x88, set_background=0x9D, title=4020, after_push=4073, show_view=3981,
                  background=BACKGROUND, scripts=(OPEN, SCREEN, NOTHING), label_at=24, plain={28: PLAIN}),
    '4g': dict(settings_menu=0x278D, settings_view=0x278E, list_view=0xFFFFFF09, list_at=0x5C,
               root_view=0x250D, about=(1902, 0xFF97), app=0x099D, renderer=0x099E,
               push=0x76, set_background=0x8A, title=0x76B, after_push=0x79E, show_view=0x74A,
               background=0x261D, scripts=(2536, 2537, 2538), label_at=20, plain={24: 0, 28: 0x5001}),
    # the iPod 1G 1.5 (docs/REVERSE_ENGINEERING.md, "iPod 1G"): Settings 0x278E shown by view 0x259F (opener
    # 1389, screen 1390), app methods the 4G's - 0xC; new scripts from the table's top, 1575 (its scripts end at
    # 1524, the names 1525-1574 are globals: the app is 0x5F5 = 1525)
    '1g': dict(settings_menu=0x278E, settings_view=0x259F, list_view=0xFFFFFF33, list_at=0x5C,
               root_view=0x250D, about=(1231, 0xFFCA), app=0x05F5, renderer=0x05F6,
               push=0x6A, set_background=0x7D, title=0x4CC, after_push=0x4EE, show_view=0x4B2,
               background=0x25C7, scripts=(1575, 1576, 1577), label_at=20, plain={24: 0, 28: 0x3B81},
               row_at=None),
}


def _load(name, file):
    """A module of scripts/ by its path (the app runs Python isolated, -I: the folder isn't on sys.path)."""
    mod = sys.modules.get(name)
    if mod is None:
        spec = importlib.util.spec_from_file_location(name, os.path.join(os.path.dirname(os.path.abspath(__file__)), file))
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
    return mod


# What each change is called on the iPod (its font has no arrow: ">"), in the order of the app's switches
# (PatchID.displayOrder in app/Sources/Clickwheel/Models.swift; the dark mode second, as in Pages.swift)
NAMES = {
    'npmenu': 'Now Playing menu',
    'dark': None,                       # (with its accent)
    'clicker': 'Clicker: Speaker',
    'volume': 'No volume limit',
    'logo': None,                       # (upside down, or your own)
    'dnd': 'Own disconnect picture',
    'musicorder': 'Music menu order',
    'labels': 'Genres > Labels',
    'producers': 'Composers > Producers',
    'releases': 'Albums > Releases',
    'tracks': 'Songs > Tracks',
    'mixes': None,                      # (with its name)
    'albums': 'Label > Albums',
    'composers': 'Label > Composers',
    'catalog': 'Catalog number order',
    'title': None,
    'audiobooks': None,
}


def version_on(partition):
    """The Clickwheel version an extended partition's screen names ("0.14.0 (412)"), or None."""
    X = _load('extension', 'extension.py')
    try:
        lay = X.layout(partition)
        if not lay['extended']:
            return None
        osos = bytes(partition[lay['start']:lay['start'] + lay['profile'].osos_len])
        text = X.resource(osos, 'Str ', S_ROWS).split(b'\0')[0].decode('ascii')
    except (X.ExtensionError, UnicodeDecodeError, struct.error):
        return None
    v = text[len(VERSION_ROW):] if text.startswith(VERSION_ROW) else None
    return v if v and BUILT_BY.fullmatch(v) else None


def lines(partition, features, built_by=None):
    """The screen's rows for a partition without the extension, and the extension features it gets;
    None for firmware patch.py can't build for (not an iPod Video's, or a patch finds unexpected bytes):
    then no screen, e.g. on the synthetic partitions of tests/test_extension.py. built_by: the Clickwheel
    version, the first row."""
    # A copy of patch.py of its own: a running patch.py changes its MODELS' edits while it builds (a
    # rename's edits become "from the name on the input to the new one"), which would judge other states.
    patch = _load('clickwheel_patch', 'patch.py')
    darkmode = _load('clickwheel_darkmode', 'darkmode.py')
    models = [m for m in patch.detect(partition) if patch.MODELS[m].get('extension')]
    if len(models) != 1:
        return None
    patches = patch.MODELS[models[0]]['patches']
    patches = {n: dict(p, edits=[]) if 'picture' in p or 'cipher' in p else p for n, p in patches.items()}
    states = patch.all_states(partition, patches)
    if 'mismatch' in states.values():
        return None
    if built_by is not None and not BUILT_BY.fullmatch(built_by):
        raise ValueError(f'not a version: {built_by!r}')
    lay = _load('extension', 'extension.py').layout(partition)
    start = lay['start']
    # (the dark mode: the iPod Video's only)
    accent = darkmode.accent_on(partition, start) if lay['profile'].name in ('5g', '55g') else None
    dark = accent and patch.state(partition, {'edits': darkmode.edits(accent, start), 'context': []}) == 'applied'
    out = [VERSION_ROW + built_by] if built_by else []
    for n in NAMES:
        if n in ('npmenu', 'catalog', 'releases') and n in features:    # (extension features; the 4G's catalog is one)
            out.append(NAMES[n])
            continue
        if n in ('npmenu', 'releases'):
            continue
        if n == 'dark':
            if dark:
                out.append(f'Dark mode: {accent.title()}')
            continue
        if n not in patches or states.get(n) not in ('applied', 'custom', 'outdated'):
            continue
        p = patches[n]
        if 'rename' in p:
            name = (patch.rename_name(partition, p) or b'').rstrip(b'\0').decode('ascii', 'replace')
            old = p['rename']['old'].rstrip(b'\0').decode('ascii', 'replace')
            out.append(f'Main menu title: {name}' if n == 'title' else f'{old} > {name}')
        elif n == 'logo':
            out.append('Own boot logo' if states[n] == 'custom' else 'Logo upside down')
        else:
            out.append(NAMES[n])
    return out if len(out) > bool(built_by) else out + ['No changes']


def changes(resource, keys, script_ids, rows, firmware='video'):
    """(resource updates {tag: {key: payload}}, script updates {id: record}) for the screen with these
    rows. resource(tag, key) -> the payload in use (Apple's, or another feature's update); keys(tag) ->
    Apple's keys; script_ids: the script functions there are already; firmware: a key of FIRMWARE."""
    N = _load('nowplaying', 'nowplaying.py')
    F = FIRMWARE[firmware]
    s_open, s_screen, s_nothing = F['scripts']
    if not rows or len(rows) > MAX_ROWS:
        raise ValueError(f'{len(rows)} rows')
    if {s_open, s_screen, s_nothing} & set(script_ids):
        raise ValueError('script ids already in use')
    finish = b'\x43\x05'
    scripts = {
        # as Apple opens Settings (the Video's 4305, the 4G's 2138): the title, push the screen script,
        # then Apple's after-push script (4073 / 0x79E)
        s_open: N.make_record(s_open, N.call(F['title'], N.integer(0x80), N.integer(S_TITLE))
                              + N.method(F['push'], N.symbol(s_screen), owner=F['app']) + N.call(F['after_push'])
                              + finish, parameters=1),
        # as Apple's Settings screen (4306 / 2139): the background, then the view
        s_screen: N.make_record(s_screen, N.method(F['set_background'], N.integer(F['background']), owner=F['renderer'])
                                + N.call(F['show_view'], N.integer(VIEW)) + finish, parameters=1),
        s_nothing: N.make_record(s_nothing, finish, parameters=1),
    }
    settings_menu, label_at = F['settings_menu'], F['label_at']
    settings = N.records(resource('Menu', settings_menu))
    about = bytearray(settings[0])
    about_command, about_label = F['about']
    if (len(about) != 40 or N.u32(about, 12) != about_command * 4 + 2
            or struct.unpack_from('<H', about, label_at)[0] != about_label or N.u32(about, 32) != about_label):
        raise ValueError('unexpected About row in Settings')

    def row(command, label, arrow=True):
        r = bytearray(about)
        struct.pack_into('<I', r, 4, 0x22)                  # no visibility condition (as Apple's later rows)
        struct.pack_into('<I', r, 12, command * 4 + 2)
        struct.pack_into('<HH', r, label_at, label, 0)
        struct.pack_into('<I', r, 32, label)
        if not arrow:
            struct.pack_into('<I', r, 4, 0x20)
            for at, value in F['plain'].items():
                struct.pack_into('<I', r, at, value)
        return bytes(r)

    updates = {'View': {}, 'Menu': {}, 'Str ': {}}
    # Settings: the Clickwheel row after About; on the 1G at the end (its settings seem kept by their row's place
    # in this menu: with a row after About its main menu lost every row with a setting, device 2026-12-17)
    settings.insert(F.get('row_at', 1) if F.get('row_at', 1) is not None else len(settings), row(s_open, S_TITLE))
    updates['Menu'][settings_menu] = struct.pack('<I', len(settings)) + b''.join(settings)
    # The screen: a copy of Apple's Settings screen pointing at the new list and menu
    list_view = F['list_view']
    parts = [bytearray(r) for r in N.records(resource('View', F['settings_view']))]
    for part, at, apple in ((0, F['list_at'], list_view), (1, 0x0C, list_view & 0xFFFF), (1, 0x14, list_view)):
        if N.u32(parts[part], at) != apple:
            raise ValueError('unexpected Settings view layout')
        struct.pack_into('<I', parts[part], at, LIST)
    child = bytearray(resource('View', list_view))
    if N.u32(child, 16) != settings_menu:
        raise ValueError('unexpected Settings list view')
    struct.pack_into('<I', child, 16, MENU)
    updates['View'][VIEW] = struct.pack('<I', len(parts)) + b''.join(parts)
    updates['View'][LIST] = bytes(child)
    updates['View'][MENU] = resource('View', settings_menu)         # the row widget
    menu = [row(s_nothing, S_ROWS + i, arrow=False) for i in range(len(rows))]
    updates['Menu'][MENU] = struct.pack('<I', len(menu)) + b''.join(menu)
    # Registered with the root view, like Apple's Settings screen
    root_view = F['root_view']
    root = N.records(resource('View', root_view))
    template = [r for r in root if N.u32(r, 12) == F['settings_view']]
    if len(template) != 1:
        raise ValueError('unexpected root view')
    r = bytearray(template[0])
    struct.pack_into('<I', r, 12, VIEW)
    root.append(bytes(r))
    updates['View'][root_view] = struct.pack('<I', len(root)) + b''.join(root)
    updates['Str '][S_TITLE] = b'Clickwheel\0'
    for i, text in enumerate(rows):
        updates['Str '][S_ROWS + i] = text.encode() + b'\0'
    for tag, new in updates.items():
        if any(k in keys(tag) for k in new if k not in (settings_menu, root_view)):
            raise ValueError('resource id already in use')
    return updates, scripts
