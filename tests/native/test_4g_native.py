"""Apple's own iPod 4G 3.1.1 code in the emulator (harness4g.py): the functions the 4G's Browse will use,
run on objects the tests build, to check the map in docs/REVERSE_ENGINEERING.md ("Stage 2a").
Developers only:  .venv-dev/python/bin/python3 -m unittest discover -s tests/native -v
(skipped without unicorn or without a 4G firmware dump on this Mac). No device access.
"""
import struct
import unittest

try:
    import harness4g as H
    BASE = H.apple_partition()
except ImportError:                     # no unicorn (e.g. /usr/bin/python3, CI)
    BASE = None

# Stage 2a: per category the select function (ui, row), its count (query), its setter (query, i), the
# row field in the music screen, the mode for a row and for All
SELECT = {
    'artist': (0xC560C, 0x7157C, 0xC5594, 0x1828, 5, 4),
    'composer': (0xC593C, 0x71680, 0xC58C4, 0x182C, 7, 6),
    'album': (0xC5430, 0x714F8, 0xC53C0, 0x1830, 9, 5),
    'genre': (0xC5FFC, 0x7170C, 0xC5F78, 0x1834, 3, 2),
}
GETTERS = {'artist': (0x785F0, 0x28), 'composer': (0x786D4, 0x38), 'album': (0x785A4, 0x30), 'genre': (0x78840, 0x3C)}


@unittest.skipUnless(BASE, 'needs unicorn (.venv-dev) and a 4G firmware dump')
class Apple4G(unittest.TestCase):
    def machine(self):
        return H.Machine4G(BASE[H.OSOS:H.OSOS + H.APPLE_LEN])

    def test_data_is_laid_out_by_the_firmwares_table(self):
        m = self.machine()
        osos = BASE[H.OSOS:H.OSOS + H.APPLE_LEN]
        self.assertEqual(bytes(m.cpu.mem_read(0x10390004, 64)), osos[0x32DE04:0x32DE04 + 64])
        self.assertEqual(bytes(m.cpu.mem_read(0x1039D970, 64)), bytes(64))        # bss: zeros

    def test_shuffle_order(self):
        m = self.machine()
        query, playing = m.new(0xB00), m.new(0x100)
        self.assertEqual(m.call(0x6BD90, query), 1)                   # nothing playing
        m.write(query + 0x44, playing)
        self.assertEqual(m.call(0x6BD90, query), 1)
        m.cpu.mem_write(playing + 0xE4, b'\x01')
        self.assertEqual(m.call(0x6BD90, query), 2)                   # shuffled

    def test_playing_position_goes_through_the_player(self):
        m = self.machine()
        query, base, owner, player, playing = (m.new(0xB00), m.new(0x10), m.new(0x300), m.new(0x40), m.new(0x100))
        m.write(query, base)
        m.write(base + 4, owner)
        m.write(owner + 0x2A8, player)
        m.write(query + 0x44, playing)
        seen = []
        m.hook(0x7205C, lambda: seen.append((m.reg(0), m.reg(1), m.reg(2))) or 6)
        self.assertEqual(m.call(0x6BAB4, query), 0xFFFFFFFF)           # the player plays another list
        m.write(player, playing)
        self.assertEqual(m.call(0x6BAB4, query), 6)
        self.assertEqual(seen, [(player, 1, 0)])

    def test_name_getters_read_their_field(self):
        for kind, (getter, field) in GETTERS.items():
            with self.subTest(kind=kind):
                m = self.machine()
                track, db, buf = m.new(0x60), m.new(0x200), m.new(0x200)
                m.write(track, db)
                m.write(track + field, 0x1234)
                seen = []
                m.hook(0x76C90, lambda: seen.append((m.reg(1), m.reg(2))) or 0)
                m.call(getter, track, buf)
                self.assertEqual(seen, [(0x1234, buf)])

    def test_select_functions_store_row_and_mode(self):
        for kind, (select, count, setter, row_at, mode, all_mode) in SELECT.items():
            for row in (3, 0):
                with self.subTest(kind=kind, row=row):
                    m = self.machine()
                    ui, query = m.new(0x2000), m.new(0xB00)
                    m.write(ui + 0x1C, query)
                    seen = []
                    m.hook(count, lambda: 10)
                    m.hook(setter, lambda: seen.append((m.reg(0), m.reg(1))) or 0)
                    self.assertEqual(m.call(select, ui, row), 1)
                    self.assertEqual(seen, [(query, row - 1 if row else 0xFFFFFFFF)])
                    self.assertEqual(m.read(ui + row_at), row)
                    self.assertEqual(m.read8(ui + 0x18A5), mode if row else all_mode)


if __name__ == '__main__':
    unittest.main()


import json, os  # noqa: E402

NATIVE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'scripts', 'nowplaying')


def utf16(text):
    return struct.pack('<H', len(text)) + text.encode('utf-16le')


@unittest.skipUnless(BASE, 'needs unicorn (.venv-dev) and a 4G firmware dump')
class Browse4G(unittest.TestCase):
    """actions_4g.c on Apple's 4G code: the playing track and the lists are stand-ins (no music database in
    the emulator); Apple's own reset and select functions run."""

    def setUp(self):
        with open(os.path.join(NATIVE, 'actions_4g.bin'), 'rb') as f:
            self.code = f.read()
        with open(os.path.join(NATIVE, 'actions_4g.json')) as f:
            self.meta = json.load(f)

    def machine(self, names=('Help!', 'Abbey Road', 'Revolver'), playing='Abbey Road', kind='album'):
        m = H.Machine4G(BASE[H.OSOS:H.OSOS + H.APPLE_LEN])
        for base in (0, 0x10000000):                                  # the code where the extension puts it
            m.cpu.mem_write(base + self.meta['address'], self.code)
        ui, query, base, owner, entry, track, playing_list = (m.new(0x2000), m.new(0xB00), m.new(0x10), m.new(0x300),
                                                              m.new(0x40), m.new(0x60), m.new(0x100))
        m.write(ui + 0x1C, query)
        m.write(query, base)
        m.write(base + 4, owner)
        m.write(owner + 0x2A8, entry)
        m.write(entry, playing_list)
        m.write(entry + 0x20, track)
        m.write(query + 0x44, playing_list)
        select, count, setter, row_at, mode, _ = SELECT[kind]
        getter = GETTERS[kind][0]
        name_at = {'artist': 0x6E60C, 'composer': 0x6E774, 'album': 0x6E5D0, 'genre': 0x6E81C}[kind]
        m.selected = []
        m.hook(getter, lambda: m.cpu.mem_write(m.reg(1), utf16(playing)) if playing is not None else None)
        m.hook(count, lambda: len(names))
        m.hook(name_at, lambda: m.cpu.mem_write(m.reg(2), utf16(names[m.reg(1)])))
        m.hook(setter, lambda: m.selected.append((m.reg(0), m.reg(1))) or 0)
        m.hook(0xC6724, lambda: 0)          # (the reset's query part: Apple's database code)
        m.ui, m.query, m.track = ui, query, track
        return m

    def run_action(self, m, operation, kind='album'):
        return m.call(self.meta['symbols'][f'actions4g_{kind}'], m.ui, operation & 0xFFFFFFFF)

    def test_browse_selects_the_playing_songs_row_with_apples_select(self):
        for kind in SELECT:
            with self.subTest(kind=kind):
                m = self.machine(kind=kind)
                _, _, _, row_at, mode, _ = SELECT[kind]
                self.assertEqual(self.run_action(m, -2, kind), 1)           # there is a name
                self.assertEqual(m.selected, [])                            # (nothing changed)
                self.assertEqual(self.run_action(m, -3, kind), 1)
                self.assertEqual(m.selected, [(m.query, 1)])                # Apple's setter: row 2 - 1
                self.assertEqual(m.read(m.ui + row_at), 2)
                self.assertEqual(m.read8(m.ui + 0x18A5), mode)
                self.assertEqual(self.run_action(m, -8, kind), 1)           # found: the title can be the name

    def test_name_not_in_the_list_changes_nothing(self):
        m = self.machine(playing='Let It Be')
        self.assertEqual(self.run_action(m, -2), 1)
        self.assertEqual(self.run_action(m, -3), 0)
        self.assertEqual(m.selected, [])

    def test_no_playing_song_or_no_name(self):
        m = self.machine(playing='')
        self.assertEqual(self.run_action(m, -2), 0)
        self.assertEqual(self.run_action(m, -3), 0)
        m = self.machine()
        m.write(m.query + 0x44, 0)                                   # nothing playing
        self.assertEqual(self.run_action(m, -2), 0)
        m = self.machine()
        m.write(m.query + 0x44, m.new(0x100))                         # the entry plays another list
        self.assertEqual(self.run_action(m, -3), 0)
        self.assertEqual(m.selected, [])

    def test_ordinary_rows_go_to_apples_select(self):
        m = self.machine()
        self.assertEqual(self.run_action(m, 3), 1)
        self.assertEqual(m.selected, [(m.query, 2)])
        self.assertEqual(m.read(m.ui + 0x1830), 3)
        self.assertEqual(m.read8(m.ui + 0x18A5), 9)


@unittest.skipUnless(BASE, 'needs unicorn (.venv-dev) and a 4G firmware dump')
class Built4G(Browse4G):
    """The same, on the firmware as the extension builds it: the select methods' native table words lead to
    the Browse code where the extension put it."""

    def machine(self, **kw):
        out = H.extension.extend(BASE, {'npmenu'})
        lay = H.extension.layout(out)
        osos = out[lay['start']:lay['start'] + lay['profile'].osos_len]
        m = Browse4G.machine(self, **kw)
        m.cpu.mem_write(0, osos)                              # the built firmware instead of Apple's
        m.cpu.mem_write(0x10000000, osos)
        return m

    def run_action(self, m, operation, kind='album'):
        word = {'artist': 0x1E0060, 'composer': 0x1E0064, 'album': 0x1E0068, 'genre': 0x1E006C}[kind]
        return m.call(m.read(word), m.ui, operation & 0xFFFFFFFF)      # (as Apple's code calls the method)


@unittest.skipUnless(BASE, 'needs unicorn (.venv-dev) and a 4G firmware dump')
class MenuRow4G(Browse4G):
    """Operation -16 - row (actions_4g.c, select_menu_row): the Now Playing menu's list in focus gets that
    row. The list and its row widget are stand-ins with Apple's own tables (list 0x291A8, class 0x1800; row
    widget 0x22EAC), so Apple's class check (0x5D4E4), the list's setter (0xC60AC) and the row widget's
    (0xC6070, clamped to the rows) run; only the renderer lookup and the list's redraw are supplied."""

    LIST_TABLE, ROWS_TABLE, RENDERER_TABLE = 0x291A8, 0x22EAC, 0x23D7C

    def menu(self, menu_id=0x7102, focus_table=None, renderer=True, rows=7):
        m = self.machine()
        ren, lst, widget = m.new(0x40), m.new(0x100), m.new(0xA0)
        m.write(ren, self.RENDERER_TABLE)
        m.write(ren + 0x24, lst)
        m.write(lst, focus_table or self.LIST_TABLE)
        m.cpu.mem_write(lst + 0x1C, struct.pack('<H', menu_id))
        m.write(lst + 0x90, widget)
        m.write(lst + 0x9C, 0, rows)                       # the rows there are: [0, rows)
        m.write(widget, self.ROWS_TABLE)
        m.write(widget + 0x10, lst)
        m.write(widget + 0x8C, 0)
        m.hook(0x6C280, lambda: ren if renderer else 0)      # Apple's renderer accessor (group 0x2500)
        image = m.image
        update = self.LIST_TABLE + struct.unpack_from('<I', image, self.LIST_TABLE + 0x14C)[0]
        m.updates = []
        m.hook(update, lambda: m.updates.append(m.reg(0)))   # the list's redraw
        m.list, m.widget = lst, widget
        return m

    def test_the_tables_are_apples(self):
        image = self.machine().image
        rel = lambda table, slot: (table + struct.unpack_from('<I', image, table + slot)[0]) & 0xFFFFFFFF
        self.assertEqual(rel(self.LIST_TABLE, 0x140), 0xC60AC)
        self.assertEqual(rel(self.ROWS_TABLE, 0x110), 0xC6070)
        self.assertEqual(rel(self.ROWS_TABLE, 0x11C), 0x96FBC)            # its getter: +0x8C
        self.assertEqual(rel(self.RENDERER_TABLE, 0xC), 0x5E29C)          # class 0x2500 (the renderer)

    def test_selects_the_row_of_the_menu_in_focus(self):
        for row, menu in ((0, 0x7102), (1, 0x7102), (3, 0x7102), (2, 0x7109), (2, 0x710C)):   # (the 3 copies)
            m = self.menu(menu_id=menu)
            self.assertEqual(self.run_action(m, -16 - row), 1)
            self.assertEqual(m.read(m.widget + 0x8C), row)
            self.assertEqual(m.updates, [m.list])

    def test_clamped_to_the_rows_there_are(self):
        m = self.menu(rows=3)
        self.assertEqual(self.run_action(m, -16 - 5), 1)
        self.assertEqual(m.read(m.widget + 0x8C), 2)

    def test_nothing_without_the_menu_in_focus(self):
        for kw in ({'menu_id': 0x278D}, {'focus_table': self.RENDERER_TABLE}, {'renderer': False}):
            with self.subTest(**kw):
                m = self.menu(**kw)
                self.assertEqual(self.run_action(m, -16 - 2), 0)
                self.assertEqual(m.read(m.widget + 0x8C), 0)
                self.assertEqual(m.updates, [])

    def test_only_the_album_method(self):
        m = self.menu()
        m.hook(0xC560C, lambda: 0x55)                        # Apple's artist select gets the operation
        self.assertEqual(self.run_action(m, -18, 'artist'), 0x55)
        self.assertEqual(m.read(m.widget + 0x8C), 0)


@unittest.skipUnless(BASE, 'needs unicorn (.venv-dev) and a 4G firmware dump')
class OnTheGo4G(Browse4G):
    """Operations -5 / -6 / -7 (actions_4g.c, otg): the playing entry and the two playlists are stand-ins with
    Apple's tag, so Apple's playlist check (0xAA4F4) runs; Apple's add (0x47EA4), remove (0x515E0), the
    playlist's notification (0xAA490), the lists dropped after it (0x9129C, 0x912C4) and the Now Playing
    update (0xE0DE4) are recorded."""

    PLST = 0x706C7374

    def otg_machine(self, from_otg=False, count=3):
        m = self.machine()
        base = m.read(m.query)
        playing = m.read(m.query + 0x44)
        otg = playing if from_otg else m.new(0x100)
        m.write(m.query + 0x48, otg)
        header = m.new(0x40)
        for lst in (playing, otg):
            m.write(lst + 4, self.PLST)
            m.write(lst + 0x24, header)
        m.cpu.mem_write(header + 0x2E, struct.pack('<H', count))
        m.base, m.playing, m.otg = base, playing, otg
        m.entry = m.read(m.read(base + 4) + 0x2A8)
        m.calls = []
        for at, name in ((0x47EA4, 'add'), (0x515E0, 'remove'), (0xAA490, 'changed'), (0x9129C, 'drop1'),
                         (0x912C4, 'drop2'), (0xE0DE4, 'now playing')):
            m.hook(at, lambda name=name: m.calls.append((name, m.reg(0), m.reg(1))) or (m.new(0x30) if name == 'add' else 0))
        return m

    def test_which_copy_of_the_menu(self):
        self.assertEqual(self.run_action(self.otg_machine(), -5), 0x7100)                  # Add
        self.assertEqual(self.run_action(self.otg_machine(from_otg=True), -5), 0x7107)     # Remove
        m = self.otg_machine()
        m.write(m.query + 0x48, 0)                                     # no On-The-Go playlist
        self.assertEqual(self.run_action(m, -5), 0x710A)
        m = self.otg_machine()
        m.write(m.otg + 4, 0)                                          # not a playlist
        self.assertEqual(self.run_action(m, -5), 0x710A)
        m = self.otg_machine()
        m.write(m.query + 0x44, m.new(0x100))                          # the entry plays another list
        self.assertEqual(self.run_action(m, -5), 0x710A)
        self.assertEqual(m.calls, [])

    def test_add(self):
        m = self.otg_machine()
        self.assertEqual(self.run_action(m, -6), 1)
        self.assertEqual(m.calls, [('add', m.entry, m.otg), ('now playing', m.ui, m.calls[-1][2])])
        self.assertEqual(m.read8(m.base + 0xB46), 1)                   # saved at the next sync / sleep
        self.assertEqual(self.run_action(m, -7), 0)                    # (not playing from On-The-Go)

    def test_add_refused(self):
        m = self.otg_machine(count=1000)                               # Apple's limit
        self.assertEqual(self.run_action(m, -6), 0)
        m = self.otg_machine()
        m.hook(0x47EA4, lambda: 0)                                     # Apple's add failed
        self.assertEqual(self.run_action(m, -6), 0)
        self.assertEqual(m.read8(m.base + 0xB46), 0)
        self.assertEqual(self.run_action(self.otg_machine(from_otg=True), -6), 0)

    def test_remove(self):
        m = self.otg_machine(from_otg=True)
        self.assertEqual(self.run_action(m, -7), 1)
        self.assertEqual([c[:2] for c in m.calls], [('remove', m.entry), ('changed', m.otg), ('drop1', m.query),
                                                    ('drop2', m.query), ('now playing', m.ui)])
        self.assertEqual(m.read8(m.base + 0xB46), 1)
        m = self.otg_machine(from_otg=True)
        m.hook(0x515E0, lambda: 0xFFFFFFCE)                            # Apple's remove refused
        self.assertEqual(self.run_action(m, -7), 0)
        self.assertEqual(m.read8(m.base + 0xB46), 0)


@unittest.skipUnless(BASE, 'needs unicorn (.venv-dev) and a 4G firmware dump')
class BuiltOnTheGo4G(OnTheGo4G, Built4G):
    """The same through the select methods' table words of the built firmware."""


@unittest.skipUnless(BASE, 'needs unicorn (.venv-dev) and a 4G firmware dump')
class BuiltMenuRow4G(MenuRow4G, Built4G):
    """The same through the select methods' table words of the built firmware."""


def branch(at, target, link):
    """The ARM b / bl at `at` to `target`."""
    return (0xEB000000 if link else 0xEA000000) | (((target - at - 8) >> 2) & 0xFFFFFF)


@unittest.skipUnless(BASE, 'needs unicorn (.venv-dev) and a 4G firmware dump')
class Catalog4G(unittest.TestCase):
    """The catalog order's code (actions_4g.c, catalog4g_albums / catalog4g_songs) on Apple's 4G code: the
    builder's slot choice and Apple's own category switch with its first instruction patched."""

    def machine(self, label=True, catalog=True, category=3):
        with open(os.path.join(NATIVE, 'actions_4g.bin'), 'rb') as f:
            code = f.read()
        with open(os.path.join(NATIVE, 'actions_4g.json')) as f:
            self.meta = json.load(f)
        m = H.Machine4G(BASE[H.OSOS:H.OSOS + H.APPLE_LEN])
        self.assertEqual(m.read(0x4A224), 0xE3A0B006)                 # Apple's mov r11, #6
        self.assertEqual(m.read(0x79418), 0xE5900A74)                 # Apple's ldr r0, [r0, #0xA74]
        for base in (0, 0x10000000):
            m.cpu.mem_write(base + self.meta['address'], code)
            m.write(base + 0x79418, branch(0x79418, self.meta['symbols']['catalog4g_songs'], False))
        query, playlist = m.new(0xB00), m.new(0x400)
        m.cpu.mem_write(query + 0x70, struct.pack('<H', 6 if label else 0))
        m.write(query + 0xA74, category)
        m.write(playlist + 0x2F4, m.new(0x40) if catalog else 0)
        m.hook(0x6BDAC, lambda: playlist)
        m.query, m.playlist = query, playlist
        return m

    def test_album_lists_take_the_catalog_list_with_a_label(self):
        for label, catalog, slot in ((True, True, 0x24), (False, True, 6), (True, False, 6), (False, False, 6)):
            with self.subTest(label=label, catalog=catalog):
                m = self.machine(label, catalog)
                m.call(self.meta['symbols']['catalog4g_albums'], regs={5: m.query, 8: m.playlist, 11: 0x55})
                self.assertEqual(m.reg(11), slot)

    def test_category_switch(self):
        apple = {0: 9, 1: 7, 2: 24, 3: 6, 4: 5, 5: 1, 6: 36, 7: 7}
        for category, slot in apple.items():
            for label, catalog in ((True, True), (False, True), (True, False)):
                with self.subTest(category=category, label=label, catalog=catalog):
                    m = self.machine(label, catalog, category)
                    want = 0x24 if category == 3 and label and catalog else slot
                    self.assertEqual(m.call(0x79418, m.query, regs={1: 0x111, 2: 0x222, 3: 0x333}), want)
                    self.assertEqual((m.reg(1), m.reg(2), m.reg(3)), (0x111, 0x222, 0x333))
