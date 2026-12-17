"""The Now Playing menu on Clickwheel's built firmware, in an ARM emulator: Apple's script VM, history,
widgets, query and index code run; graphics, storage and OS boundaries are supplied.

Ported from iPod Enhanced (targets/ipod55g/test_actions_native.py and test_actions_query_native.py,
Copyright (c) 2026 sd-zhang, MIT License), with Browse Composer added to every browse test.
Developers only:  .venv-dev/python/bin/python3 -m unittest discover -s tests/native -v
(skipped without unicorn or without a 5G/5.5G firmware dump on this Mac). No device access.
"""
import struct
import unittest

try:
    from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
    from unicorn import arm_const as arm
    import harness as H
    from harness import APP, RENDERER, UI, QUERY, PREFS, TRUE, FALSE, word
    BUILT = H.built()
except ImportError:                     # no unicorn (e.g. /usr/bin/python3, CI)
    BUILT = None

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'scripts'))
import nowplaying as N  # noqa: E402

PLAYING, QUEUE, OTG = 0x10010800, 0x10011000, 0x10012000
HEADER, OTG_HEADER, ORDER, SHUFFLE = 0x10013000, 0x10013100, 0x10014000, 0x10014100
TRACK, ENTRY, SECOND, SOURCES = 0x10015000, 0x10016000, 0x10016040, 0x10017000
DB, TEXT = 0x100d0000, 0x100ee000

# command script, leaf screen, getter, selector, symbol, query filter, mode, Apple's method, drawn view
KINDS = {
    'album': (N.ALBUM, 4164, 0x9f8a4, 0x111, 'actions_album', 0x628, 9, 0x1e8e04, 0x5fa3),
    'artist': (N.ARTIST, 4184, 0x9f8f0, 0x10f, 'actions_artist', 0x228, 5, 0x1e969c, 0x5fa4),
    'composer': (N.COMPOSER, 4184, 0x9f9d4, 0x110, 'actions_composer', 0x428, 7, 0x1ea5ec, 0x5fa4),
    # Browse Label opens what picking the label opens: Apple's Artists list (4201 -> screen 4202) here
    'label': (N.LABEL, 4202, 0x9fb8c, 0x112, 'actions_genre', 0x28, 3, 0x1e8e80, 0x5fa6),
}
LABELS = ['Browse Album', 'Browse Artist', 'Browse Composer', 'Browse Genre', 'Shuffle', 'Repeat', 'Sleep Timer']


def seed(m, removing=False):
    m.write(0x1081e9ec, 1)  # database scope singleton, initialised at boot
    m.write(UI + 0x1c, QUERY, PLAYING)
    m.write(QUERY, 1, QUEUE, QUEUE)
    m.write(QUERY + 0xca0, PREFS)
    m.write(QUERY + 0xce0, OTG)
    m.write(QUERY + 0xcfc, SOURCES, 1)
    m.write(SOURCES, QUEUE)
    for queue, header in ((QUEUE, HEADER), (OTG, OTG_HEADER)):
        m.write(queue + 4, 0x706c7374)
        m.write(queue + 0xc, 0x10018000)
        m.write(queue + 0x28, header)
        m.cpu.mem_write(header + 0x32, struct.pack('<H', 2))
        m.write(queue + 0x300, ORDER, SHUFFLE)
    live = OTG if removing else QUEUE
    m.write(PLAYING + 4, live)
    m.write(PLAYING + 0x14, 0)
    for entry, ident in ((ENTRY, 17), (SECOND, 18)):
        m.write(entry, live)
        m.write(entry + 0x10, ident)
        m.write(entry + 0x20, TRACK)
    m.write(TRACK + 0x24, ENTRY)
    m.write(ENTRY + 0x28, SECOND)
    m.write(ORDER + 0x10, ENTRY, SECOND)
    m.write(SHUFFLE + 0x10, SECOND, ENTRY)
    m.events = []
    m.hook(0x1ea6f8, lambda: m.events.append(('refresh-add',)))
    m.hook(0x1e7f08, lambda: m.events.append(('refresh-remove',)))
    m.hook(0xa7f9c, lambda: m.freed.append(m.reg(0)))


def metadata(m, text='Track Name'):
    """Every name getter returns `text` (length-prefixed UTF-16)."""
    m.write(UI + 0x28, 0x676608, TRACK, QUERY, 1)
    m.hook(0x255c60, lambda: 1)

    def get():
        m.cpu.mem_write(m.reg(1), struct.pack('<H', len(text)) + text.encode('utf-16le'))
        return 0
    for getter in (0x9f8a4, 0x9f8f0, 0x9f9d4, 0x9fb8c):
        m.hook(getter, get)
    # No library behind this track: Apple's list builders (artist, composer, album count) find nothing,
    # so the browse keeps the fixed title. The library tests below build real lists.
    for count in (0x9dec4, 0x9df68, 0x9de88, 0x9df94):
        m.hook(count, lambda: 0)


@unittest.skipUnless(BUILT, 'needs unicorn (.venv-dev) and a 5G/5.5G firmware dump')
class NowPlayingNative(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stock, cls.image, cls.symbols = BUILT
        cls.res = H.resources(cls.image)

    def resource(self, tag, key):
        o, s = self.res[tag][key]
        return self.image[o:o + s]

    def machine(self, removing=False, vm=False):
        m = H.ScriptVM(self.image) if vm else H.Machine(self.image)
        seed(m, removing)
        return m

    def run_action(self, m, operation, name='actions_album'):
        return m.call(self.symbols[name], UI, operation)

    def vm(self, removing=False):
        m = self.machine(removing, True)
        for typ, raw, atom, vt in ((2, APP, 0x1392, 0x66fe10), (3, RENDERER, 0x1393, 0x66fa6c), (33, UI, 0x13a4, 0x670fbc)):
            m.write(raw, vt)
            m.bind(atom, typ, raw)
        for atom in range(0x1394, 0x1398):
            m.write(m.globals + 4 * (atom - 5010), FALSE)
        return m

    def selector_hook(self, m, typ, selector, fn):
        ptr, virtual = m.member(typ, selector)
        vt = {2: 0x66fe10, 3: 0x66fa6c, 33: 0x670fbc}[typ]
        m.hook(m.read(vt + ptr) if virtual else ptr, fn)

    # -- the build itself -------------------------------------------------------------------------

    def test_methods_point_at_the_code_and_apple_resources_are_unchanged(self):
        m = H.Machine(self.image)
        m.call(0x25aea0)               # the firmware's own member-table initialiser
        for selector, name in ((0x10f, 'actions_artist'), (0x110, 'actions_composer'), (0x111, 'actions_album'),
                               (0x112, 'actions_genre')):
            self.assertEqual(m.member(33, selector), (self.symbols[name], 0))
        for selector, apple in ((0x108, 0x1e7b98), (0x117, 0x1eee48), (0x119, 0x1ee56c), (0x124, 0x1e7628)):
            self.assertEqual(m.member(33, selector), (apple, 0))
        stock = H.resources(self.stock)
        for tag, rows in stock.items():
            for key, (o, s) in rows.items():
                if (tag, key) in (('TCmd', 0x2380), ('View', 0x5e15)):
                    continue
                self.assertEqual(self.resource(tag, key), self.stock[o:o + s], (tag, hex(key)))

    def test_resource_tree_links_all_contexts(self):
        for view, child, menu, count in ((0x7100, 0x7101, 0x7102, 8), (0x7107, 0x7108, 0x7109, 8),
                                         (0x710a, 0x710b, 0x710c, 7)):
            parent = N.records(self.resource('View', view))
            listing = N.records(self.resource('View', child))
            self.assertEqual((word(parent[0], 0x64), word(parent[1], 0xc), word(parent[1], 0x14)), (child,) * 3)
            self.assertEqual(word(listing[0], 0xc), menu)
            self.assertEqual(len(N.records(self.resource('Menu', menu))), count)
        keys = [word(r, 12) for r in N.records(self.resource('View', 0x5e15))]
        for key in (0x7100, 0x7107, 0x710a):
            self.assertEqual(keys.count(key), 1)

    def test_stock_toggle_rows_keep_native_cycle_command(self):
        rows = N.records(self.resource('Menu', 0x7102))
        for row, prop in ((rows[4], 0x6057), (rows[5], 0x605b)):
            self.assertEqual(word(row, 12), 4320 * 4 + 2)
            self.assertEqual(word(row, 28), 0x60000000 | prop)
            self.assertEqual(word(row, 4), 0x22)

    # -- native code ------------------------------------------------------------------------------

    def test_native_selector_fallthrough(self):
        m = self.machine()
        seen = []
        for name, (_, _, _, _, sym, _, _, original, _) in KINDS.items():
            m.hook(original, lambda original=original: seen.append((original, m.reg(0), m.reg(1))) or 37)
            self.assertEqual(m.call(self.symbols[sym], UI, 7), 37)
        self.assertEqual(seen, [(0x1e8e04, UI, 7), (0x1e969c, UI, 7), (0x1ea5ec, UI, 7), (0x1e8e80, UI, 7)])

    def test_browse_missing_and_empty_metadata_has_no_mutation(self):
        for name, (_, _, _, _, sym, _, _, _, _) in KINDS.items():
            m = self.machine()
            before = bytes(m.cpu.mem_read(QUERY, 0xd10))
            self.assertEqual(self.run_action(m, -3, sym), 0, name)
            metadata(m, '')
            self.assertEqual(self.run_action(m, -3, sym), 0, name)
            self.assertEqual(bytes(m.cpu.mem_read(QUERY, 0xd10)), before, name)

    def test_browse_availability_only_does_not_reset(self):
        for name, (_, _, _, _, sym, _, _, _, _) in KINDS.items():
            m = self.machine()
            metadata(m, 'Álbum 🎵')
            before = bytes(m.cpu.mem_read(QUERY, 0xd10))
            self.assertEqual(self.run_action(m, -2, sym), 1, name)
            self.assertEqual(bytes(m.cpu.mem_read(QUERY, 0xd10)), before, name)

    def test_native_browse_reset_keeps_playback_and_copies_filter(self):
        for name, (_, _, getter, _, sym, offset, mode, _, _) in KINDS.items():
            with self.subTest(name):
                m = self.machine()
                metadata(m, 'Café')
                reads = []
                get = m.hooks[getter]
                m.hook(getter, lambda: reads.append(getter) or get())
                playing = bytes(m.cpu.mem_read(PLAYING, 0x30))
                m.write(QUERY + 0x10, 12, 13, 14, 15)
                for off in (0xc88, 0xc8c):
                    m.write(QUERY + off, 0x10019000 + off)
                self.assertEqual(self.run_action(m, -3, sym), 1)
                self.assertEqual(reads, [getter])          # its own field, nobody else's
                self.assertEqual(bytes(m.cpu.mem_read(QUERY + offset, 10)), b'\x04\x00C\x00a\x00f\x00\xe9\x00')
                for other in (0x228, 0x428, 0x628):
                    if other != offset:
                        self.assertEqual(m.read(QUERY + other), 0)
                self.assertEqual(bytes(m.cpu.mem_read(PLAYING, 0x30)), playing)
                self.assertEqual(m.read(QUERY + 0x10), 0xffffffff)
                self.assertEqual(m.read(QUERY + 0x18), 0xffffffff)
                self.assertEqual(m.read(QUERY + 0xc88), 0)
                self.assertIn(0x10019000 + 0xc88, m.freed)
                self.assertEqual(m.cpu.mem_read(UI + 0x48d, 1)[0], mode)

    def test_browse_source_failure_does_not_install_filter(self):
        for name, (_, _, _, _, sym, offset, _, _, _) in KINDS.items():
            m = self.machine()
            metadata(m)
            m.write(QUERY + 0xd00, 0)
            self.assertEqual(self.run_action(m, -3, sym), 0)
            self.assertEqual(m.read(QUERY + offset), 0)

    def test_context_modes_and_stale_action_guard(self):
        m = self.machine()
        self.assertEqual(self.run_action(m, -5), 0x7100)
        self.assertEqual(self.run_action(m, -7), 0)
        m.write(PLAYING + 4, OTG)
        m.write(ENTRY, OTG)
        m.write(SECOND, OTG)
        self.assertEqual(self.run_action(m, -5), 0x7107)
        self.assertEqual(self.run_action(m, -6), 0)
        self.assertEqual(m.events, [])

    def test_no_queue_invalid_index_and_special_entries(self):
        for offset, value in ((PLAYING + 4, 0), (PLAYING + 0x14, 2), (PLAYING + 0x14, 0xffffffff), (ENTRY + 0x10, 0)):
            m = self.machine()
            m.write(offset, value)
            self.assertEqual(self.run_action(m, -5), 0x710a)
            self.assertEqual(self.run_action(m, -6), 0)
        m = self.machine()
        m.cpu.mem_write(ENTRY + 0x1d, b'\x01')
        self.assertEqual(self.run_action(m, -5), 0x710a)

    def test_otg_capacity_and_allocation_failure_no_dirty(self):
        m = self.machine()
        m.cpu.mem_write(OTG_HEADER + 0x32, struct.pack('<H', 1000))
        self.assertEqual(self.run_action(m, -6), 0)
        m.cpu.mem_write(OTG_HEADER + 0x32, struct.pack('<H', 999))
        m.hook(0xd1df0, lambda: 0)
        self.assertEqual(self.run_action(m, -6), 0)
        self.assertEqual(m.cpu.mem_read(PREFS + 0xb76, 1), b'\0')
        self.assertEqual(m.events, [])

    def test_native_add_clones_exact_shuffled_duplicate(self):
        m = self.machine()
        new = 0x10016100
        m.cpu.mem_write(QUEUE + 0xec, b'\x01')

        def allocate_entry():
            self.assertEqual(m.reg(0), OTG)
            m.write(new, OTG)
            m.write(new + 0x10, 77)
            return new
        m.hook(0xd1df0, allocate_entry)
        m.hook(0xd6614, lambda: m.events.append(('insert', m.reg(0), m.reg(1), m.reg(2))))
        m.hook(0xb2bc4, lambda: m.events.append(('notify', m.reg(0), m.reg(1), m.reg(2))))
        self.assertEqual(self.run_action(m, -6), 1)
        self.assertEqual(m.read(new + 0x18), 18)   # the exact (shuffled) entry, same underlying track
        self.assertEqual(m.read(new + 0x20), TRACK)
        self.assertEqual(m.events, [('insert', new, 0, 1), ('notify', OTG + 0x30, 0x61706c69, new), ('refresh-add',)])
        self.assertEqual(m.cpu.mem_read(PREFS + 0xb76, 1), b'\x01')

    def test_native_remove_notifies_before_free_and_unlinks_track(self):
        m = self.machine(True)
        m.hook(0xb2bc4, lambda: m.events.append(('notify', m.reg(1), m.reg(2), m.read(TRACK + 0x24))))
        m.hook(0x96030, lambda: m.events.append(('free', m.reg(1), m.read(TRACK + 0x24))))
        m.hook(0xad504, lambda: m.events.append(('reindex', m.reg(0))))
        self.assertEqual(self.run_action(m, -7), 1)
        self.assertEqual(m.events, [('notify', 0x64706c69, ENTRY, ENTRY), ('free', ENTRY, SECOND),
                                    ('reindex', OTG), ('refresh-remove',)])
        self.assertEqual(m.read(TRACK + 0x24), SECOND)
        self.assertEqual(m.cpu.mem_read(PREFS + 0xb76, 1), b'\x01')

    def test_native_remove_uses_current_index_when_track_changes(self):
        m = self.machine(True)
        m.write(PLAYING + 0x14, 1)
        seen = []
        m.hook(0x95958, lambda: seen.append(m.reg(0)) or 0)
        m.hook(0xad504, lambda: 0)
        self.assertEqual(self.run_action(m, -7), 1)
        self.assertEqual(seen, [SECOND])

    # -- scripts, history and screens ------------------------------------------------------------

    def test_native_vm_screen_live_queue_and_stock_keys(self):
        for removing, expected in ((False, 0x7100), (True, 0x7107)):
            m = self.vm(removing)
            calls = []
            for typ, selector in ((2, 0x7c), (3, 0x9d), (3, 0xb6)):
                self.selector_hook(m, typ, selector,
                                   lambda selector=selector: calls.append((selector, m.reg(1), m.reg(2), m.reg(3))) or 0)
            self.assertEqual(m.run(N.SCREEN, 0), TRUE)
            self.assertIn((0x7c, 3, 0x6f, 4017 * 4 + 2), calls)
            self.assertIn((0x7c, 3, 0x6e, 3973 * 4 + 2), calls)
            self.assertIn((0x7c, 2, 0x10, 4220 * 4 + 2), calls)
            self.assertIn((0xb6, expected, 0, 0), calls)

    def test_native_vm_empty_context_omits_otg(self):
        m = self.vm()
        m.write(PLAYING + 4, 0)
        seen = []
        for typ, selector in ((2, 0x7c), (3, 0x9d)):
            self.selector_hook(m, typ, selector, lambda: 0)
        self.selector_hook(m, 3, 0xb6, lambda: seen.append(m.reg(1)) or 0)
        self.assertEqual(m.run(N.SCREEN, 0), TRUE)
        self.assertEqual(seen, [0x710a])

    def test_otg_flashes_the_selected_row(self):
        """Add / Remove flash the selected row (Apple's RENDERER.0xC7 on the real menu widgets), as Apple's own
        add to On-The-Go does, not a fixed row."""
        for atom, view, row in ((N.ADD, 0x7100, 7), (N.REMOVE, 0x7107, 7), (N.ADD, 0x7100, 2)):   # (row 7: Add)
            with self.subTest(atom=atom, row=row):
                m = H.VMWidgets(self.image)
                menu = self.widget_menu(m, view)
                m.write(RENDERER + 0x28, menu)
                m.bind(0x1393, 3, RENDERER)
                m.bind(0x13a4, 33, UI)
                m.call(0x17f3b0, m.read(menu + 0xa8), row)          # Apple's setter: the row, and that one is selected
                m.hook(self.symbols['actions_album'], lambda: 1)      # the add / remove succeeded
                seen = []
                self.selector_hook(m, 3, 0xcc, lambda: seen.append(m.reg(1)) or 0)
                self.assertEqual(m.run(atom, 0), TRUE)
                self.assertEqual(seen, [row])

    def test_native_vm_failed_otg_does_not_flash(self):
        m = self.vm()
        m.write(PLAYING + 4, 0)
        seen = []
        self.selector_hook(m, 3, 0xcc, lambda: seen.append(m.reg(1)) or 0)
        for atom in (N.ADD, N.REMOVE):
            self.assertEqual(m.run(atom, 0), TRUE)
        self.assertEqual(seen, [])

    def history(self, m):
        history = 0x10018000
        m.hook(0x25a974, m.allocate)
        m.hook(0x25a8f4, m.free)
        m.hook(0x13d080, lambda: 0)   # kernel ownership registration
        m.hook(0x1d2b6c, lambda: 0)   # app display snapshot
        for off in (0x64, 0x8c, 0xb4):
            m.call(0x13b604, APP + off)
        m.write(0x1081da80, APP)
        m.call(0x13ca24, history)
        m.write(APP + 0xe0, history)
        m.navigation = []
        m.hook(0x140384, lambda: m.navigation.append(('dispatch', m.reg(0))) or 1)
        for selector in (0x71, 0x72, 0x75, 0x7c, 0x7d, 0x7e, 0x7f):
            self.selector_hook(m, 2, selector,
                               lambda selector=selector: m.navigation.append((selector, m.reg(1), m.reg(2), m.reg(3))) or 0)
        for selector in range(0x9d, 0xe7):
            try:
                self.selector_hook(m, 3, selector, lambda: 0)
            except AssertionError:
                pass
        for selector in range(0x107, 0x196):
            if selector not in (0x10f, 0x110, 0x111, 0x112):
                self.selector_hook(m, 33, selector, lambda: 0)
        m.write(m.globals + 4 * (0x13a5 - 5010), 0x5fdd * 2 + 1)
        for atom in range(0x1398, 0x13a4):
            m.write(m.globals + 4 * (atom - 5010), FALSE)
        for atom in (0x13a6, 0x13a7, 0x13a0):
            m.write(m.globals + 4 * (atom - 5010), FALSE)
        # 4102/4103 enter/suspend the Now Playing timer controller: its scheduling is supplied.
        m.write(0x1001d000, 0x1001d100)
        m.write(0x1001d19c, 0x1001d300, 0x1001d304)
        m.hook(0x1001d300, lambda: 0)
        m.hook(0x1001d304, lambda: 0)
        m.bind(0x13a3, 32, 0x1001d000)
        m.write(0x1001a000, 0)
        m.bind(0x13d5, 56, 0x1001a000)
        m.hook(0x248138, lambda: 0)
        return history

    def history_chain(self, m, history):
        result, node = [], m.read(history + 4)
        while node:
            result.append(m.read(node + 0x24) // 4)
            node = m.read(node + 0x10)
            self.assertLess(len(result), 20)
        return result

    def test_native_hold_center_open_consumes_release_and_keeps_home_back(self):
        m = self.vm()
        history = self.history(m)
        for atom in (4002, 4244):
            m.call(0x1d27e8, APP, atom * 4 + 2)
        self.assertEqual(m.run(4244, 0), TRUE)
        self.assertIn((0x7c, 2, 0x6f, N.OPEN * 4 + 2), m.navigation)
        self.assertEqual(m.run(N.OPEN, 0), TRUE)
        self.assertEqual(self.history_chain(m, history), [N.SCREEN, 4244, 4002])
        self.assertEqual(m.navigation[-1], (0x7c, 3, 0x6f, 4008 * 4 + 2))
        self.assertEqual(m.run(3973, 0), TRUE)        # Menu pops one level
        self.assertEqual(self.history_chain(m, history), [4244, 4002])
        self.assertEqual(m.run(4239, FALSE), TRUE)    # leaving Now Playing removes hold Center
        self.assertTrue(any(e[:3] == (0x7d, 2, 0x6f) for e in m.navigation))
        # hold Menu (2, 0x6e) is never touched
        self.assertFalse(any(e[0] in (0x7c, 0x7d) and e[1:3] == (2, 0x6e) for e in m.navigation))

    def test_native_browse_replaces_old_query_history_then_menu_returns_actions(self):
        for name, (command, leaf, *_rest) in KINDS.items():
            with self.subTest(name):
                m = self.vm()
                history = self.history(m)
                metadata(m, 'Café')
                for atom in (4002, 4202, 4244, N.SCREEN):
                    m.call(0x1d27e8, APP, atom * 4 + 2)
                self.assertEqual(m.run(command, 0), TRUE)
                self.assertEqual(self.history_chain(m, history), [leaf, N.SCREEN, 4244, 4002])
                self.assertEqual(m.run(3973, 0), TRUE)
                self.assertEqual(self.history_chain(m, history), [N.SCREEN, 4244, 4002])
                self.assertEqual(m.run(3969, 0), TRUE)   # Home unwinds and frees the old nodes
                self.assertEqual(self.history_chain(m, history), [4002])
                self.assertTrue(m.freed)

    def test_native_browse_missing_metadata_stays_in_actions(self):
        for name, (command, *_rest) in KINDS.items():
            m = self.vm()
            history = self.history(m)
            for atom in (4002, 4244, N.SCREEN):
                m.call(0x1d27e8, APP, atom * 4 + 2)
            before = self.history_chain(m, history)
            self.assertEqual(m.run(command, 0), TRUE)
            self.assertEqual(self.history_chain(m, history), before, name)

    def test_native_browse_reuses_safe_initialized_parents(self):
        for name, (command, leaf, *_rest) in KINDS.items():
            with self.subTest(name):
                m = self.vm()
                history = self.history(m)
                metadata(m, 'Café')
                m.instruction_limit = 1000000
                m.hooks.pop(0x140384)          # run the real activation and cleanup too
                m.call(0x1d27e8, APP, 4002 * 4 + 2)
                self.assertEqual(m.run(4246), TRUE)
                self.assertEqual(m.run(N.OPEN, 0), TRUE)
                head = m.read(history + 4)
                playing = bytes(m.cpu.mem_read(PLAYING, 0x30))
                callbacks = []

                def observe(cpu, pc, size, context):
                    if pc == 0x140384:
                        callbacks.append(m.reg(0) // 4)
                m.cpu.hook_add(UC_HOOK_CODE, observe)
                for _ in range(2):
                    callbacks.clear()
                    self.assertEqual(m.run(command, 0), TRUE)
                    self.assertEqual(callbacks, [leaf])
                    self.assertEqual(self.history_chain(m, history), [leaf, N.SCREEN, 4244, 4002])
                    self.assertEqual(m.read(m.read(history + 4) + 0x10), head)
                    self.assertNotIn(head, m.freed)
                    self.assertEqual(bytes(m.cpu.mem_read(PLAYING, 0x30)), playing)
                    self.assertEqual(m.read(m.globals + 4 * (0x1394 - 5010)), FALSE)
                    self.assertEqual(m.run(3973, 0), TRUE)
                    self.assertEqual(m.read(history + 4), head)
                self.assertEqual(m.run(3973, 0), TRUE)
                self.assertEqual(self.history_chain(m, history), [4244, 4002])
                self.assertEqual(m.run(3969, 0), TRUE)
                self.assertEqual(self.history_chain(m, history), [4002])

    def test_parent_reuse_guard_is_read_only_and_rejects_other_history(self):
        for parents in ((4002, 4244, N.SCREEN), (4002, 4202, 4244, N.SCREEN), (4002, N.SCREEN),
                        (4244, N.SCREEN), (4202, 4002, 4244, N.SCREEN)):
            m = self.vm()
            history = self.history(m)
            for atom in parents:
                m.call(0x1d27e8, APP, atom * 4 + 2)
            before = {history: bytes(m.cpu.mem_read(history, 0x2c))}
            node = m.read(history + 4)
            while node:
                before[node] = bytes(m.cpu.mem_read(node, 0x30))
                node = m.read(node + 0x10)
            self.assertEqual(self.run_action(m, -4), int(parents == (4002, 4244, N.SCREEN)))
            for address, data in before.items():
                self.assertEqual(bytes(m.cpu.mem_read(address, len(data))), data)
        m = self.vm()
        history = self.history(m)
        for atom in (4002, 4244, N.SCREEN):
            m.call(0x1d27e8, APP, atom * 4 + 2)
        nodes, node = [], m.read(history + 4)
        while node:
            nodes.append(node)
            node = m.read(node + 0x10)
        cases = [(0x1081da80, bytes(4)), (APP + 0xe0, bytes(4)), (history, bytes(4)), (history + 4, bytes(4)),
                 (history + 8, b'\x01')]
        for node in nodes:
            cases.extend(((node, bytes(4)), (node + 0x1c, b'\x01'), (node + 0x1d, b'\x01')))
        for address, value in cases:
            before = bytes(m.cpu.mem_read(address, len(value)))
            m.cpu.mem_write(address, value)
            self.assertEqual(self.run_action(m, -4), 0)
            self.assertEqual(bytes(m.cpu.mem_read(address, len(value))), value)
            m.cpu.mem_write(address, before)
        self.assertEqual(self.run_action(m, -4), 1)

    def test_reused_parents_survive_metadata_change_without_callbacks(self):
        for name, (command, _, getter, *_rest) in KINDS.items():
            with self.subTest(name):
                m = self.vm()
                history = self.history(m)
                metadata(m, 'Café')
                for atom in (4002, 4244, N.SCREEN):
                    m.call(0x1d27e8, APP, atom * 4 + 2)
                head = m.read(history + 4)
                calls = []
                get = m.hooks[getter]

                def fail_second_read():
                    calls.append('metadata')
                    return get() if len(calls) == 1 else -1
                m.hook(getter, fail_second_read)
                m.navigation.clear()
                self.assertEqual(m.run(command, 0), TRUE)
                self.assertEqual(calls, ['metadata', 'metadata'])
                self.assertEqual(m.read(history + 4), head)
                self.assertFalse(any(event[0] == 'dispatch' for event in m.navigation))
                self.assertEqual(m.read(m.globals + 4 * (0x1394 - 5010)), FALSE)

    def test_reused_browse_preserves_drawing_mode_including_failures(self):
        for name, (command, leaf, getter, _, _, _, _, _, view) in KINDS.items():
            for mode in (FALSE, TRUE):
                for outcome in ('success', 'missing', 'reread', 'source'):
                    with self.subTest(name=name, mode=mode, outcome=outcome):
                        m = self.vm()
                        history = self.history(m)
                        metadata(m, 'Café')
                        for atom in (4002, 4244, N.SCREEN):
                            m.call(0x1d27e8, APP, atom * 4 + 2)
                        head = m.read(history + 4)
                        m.hooks.pop(0x140384)
                        for selector in (0xb3, 0xb4, 0xb6):
                            ptr, virtual = m.member(3, selector)
                            m.hooks.pop(m.read(0x66fa6c + ptr) if virtual else ptr, None)
                        m.hook(0x19ec64, lambda: RENDERER)
                        m.hook(0x254620, lambda: 0)
                        m.write(0x1081ec78, 0x10)
                        shown = []
                        for offset in (0xe4, 0xec):
                            m.hook(m.read(0x66fa6c + offset), lambda: shown.append(m.reg(1)) or 0)
                        drawing = m.globals + 4 * (0x1394 - 5010)
                        m.write(drawing, mode)
                        reads = []
                        get = m.hooks[getter]

                        def read_metadata():
                            reads.append(True)
                            if outcome == 'missing' or (outcome == 'reread' and len(reads) == 2):
                                return -1
                            return get()
                        m.hook(getter, read_metadata)
                        if outcome == 'source':
                            m.hook(0xb29b0, lambda: -1)
                        query = bytes(m.cpu.mem_read(QUERY, 0xd10))
                        playing = bytes(m.cpu.mem_read(PLAYING, 0x30))
                        writes, callbacks = [], []
                        m.cpu.hook_add(UC_HOOK_MEM_WRITE,
                                       lambda cpu, access, address, size, value, context: writes.append(value),
                                       begin=drawing, end=drawing + 3)
                        m.cpu.hook_add(UC_HOOK_CODE, lambda cpu, pc, size, context: callbacks.append(m.reg(0) // 4),
                                       begin=0x140384, end=0x140384)
                        self.assertEqual(m.run(command, 0), TRUE)
                        self.assertEqual(len(reads), 1 if outcome == 'missing' else 2)
                        self.assertEqual(m.read(drawing), mode)
                        self.assertEqual(m.read(RENDERER + 0x10c), 0)
                        self.assertEqual(bytes(m.cpu.mem_read(PLAYING, 0x30)), playing)
                        if outcome == 'success':
                            self.assertEqual(self.history_chain(m, history), [leaf, N.SCREEN, 4244, 4002])
                            self.assertEqual(m.read(m.read(history + 4) + 0x10), head)
                            self.assertEqual(callbacks, [leaf])
                            self.assertEqual(shown, [view] if mode == FALSE else [])
                        else:
                            self.assertEqual(m.read(history + 4), head)
                            self.assertEqual(bytes(m.cpu.mem_read(QUERY, 0xd10)), query)
                            self.assertEqual(callbacks, [])
                            self.assertEqual(shown, [])
                        self.assertEqual(writes, [])

    def test_native_browse_draws_only_destination_through_real_history_callbacks(self):
        for name, (command, _, _, _, _, _, _, _, view) in KINDS.items():
            with self.subTest(name):
                m = self.vm()
                history = self.history(m)
                metadata(m, 'Café')
                m.instruction_limit = 1000000
                for atom in (4002, 4202, 4244, N.SCREEN):
                    m.call(0x1d27e8, APP, atom * 4 + 2)
                m.hooks.pop(0x140384)
                for selector in (0xb3, 0xb4, 0xb6):
                    ptr, virtual = m.member(3, selector)
                    m.hooks.pop(m.read(0x66fa6c + ptr) if virtual else ptr, None)
                m.hook(0x19ec64, lambda: RENDERER)
                m.hook(0x254620, lambda: 0)
                m.write(0x1081ec78, 0x10)
                shown = []
                for offset in (0xe4, 0xec):
                    m.hook(m.read(0x66fa6c + offset), lambda: shown.append(m.reg(1)) or 0)
                self.assertEqual(m.run(command, 0), TRUE)
                self.assertEqual(shown, [view])
                self.assertEqual(m.read(RENDERER + 0x10c), 0)
                self.assertEqual(m.read(m.globals + 4 * (0x1394 - 5010)), FALSE)

    # -- the screens' widgets ---------------------------------------------------------------------

    def widget_menu(self, m, view, image=None):
        record = next(r for r in N.records(self.resource('View', 0x5e15)) if word(r, 12) == view)
        root = m.construct(record)
        menu = m.children(m.children(root)[1])[0]
        m.call(0x23cb0c, menu)
        self.assertTrue(m.read(menu + 0xa8))       # the real row widget was built
        return menu

    def captions(self, image, view):
        m = H.Widgets(image)
        o, size = H.resources(image)['View'][0x5e15]
        record = next(r for r in N.records(image[o:o + size]) if word(r, 12) == view)
        root = m.construct(record)
        menu = m.children(m.children(root)[1])[0]
        m.call(0x23cb0c, menu)
        out = []
        for index in range(m.read(menu + 0xb8)):
            pointer = m.call(0x1bf740, m.item(menu, index))
            out.append(bytes(m.cpu.mem_read(pointer, 64)).split(b'\0')[0].decode())
        self.assertEqual(m.debug, [])
        return out

    def test_native_widgets_construct_every_context_and_resolve_actual_captions(self):
        for view, extra in ((0x7100, ['Add to On-The-Go']), (0x7107, ['Remove from On-The-Go']), (0x710a, [])):
            self.assertEqual(self.captions(self.image, view), LABELS + extra)

    def test_hidden_rows_are_left_out_and_the_rest_still_work(self):
        image, _ = H.extension.build_osos(self.stock, {'npmenu', 'np-hide-artist', 'np-hide-otg'})
        shown = [l for l in LABELS if l != 'Browse Artist']
        for view in (0x7100, 0x7107, 0x710a):           # no On-The-Go row in any of them
            self.assertEqual(self.captions(image, view), shown)
        # Shuffle and Repeat are rows 3 and 4 now: Apple's cycle command still reads them from the row
        m = H.VMWidgets(image)
        o, size = H.resources(image)['View'][0x5e15]
        record = next(r for r in N.records(image[o:o + size]) if word(r, 12) == 0x7100)
        root = m.construct(record)
        menu = m.children(m.children(root)[1])[0]
        m.call(0x23cb0c, menu)
        m.write(RENDERER + 0x28, menu)
        m.bind(0x1393, 3, RENDERER)
        m.bind(0x13b3, 35, H.WIDGET_SETTINGS)
        calls = []
        m.hook(0x156ef4, lambda: calls.append(tuple(m.reg(i) for i in range(4))) or 0)
        for index, key in ((3, 0x6057), (4, 0x605b)):
            m.write(m.read(menu + 0xa8) + 0xa4, index)
            self.assertEqual(m.run(4320, 0), TRUE)
            self.assertEqual(calls[-1], (H.WIDGET_SETTINGS, key, 0x6000, 0x60be))

    def test_every_row_hidden_is_refused(self):
        with self.assertRaises(H.extension.ExtensionError):
            H.extension.build_osos(self.stock, {'npmenu'} | {H.extension.NP_HIDE + r for r in N.ROWS})

    def test_captions_follow_the_labels_rename(self):
        osos = bytearray(self.stock)
        osos[N.GENRES_STRING:N.GENRES_STRING + 6] = b'Labels'
        image, _ = H.extension.build_osos(bytes(osos), {'npmenu'})
        self.assertEqual(self.captions(image, 0x710a), [l.replace('Genre', 'Label') for l in LABELS])
        o, s = H.resources(image)['Str '][N.S_LABEL_TITLE]
        self.assertEqual(image[o:o + s], b'Labels\0')

    def test_captions_follow_the_producers_rename(self):
        _, image, _ = H.built(producers=True)
        self.assertEqual(self.captions(image, 0x710a), [l.replace('Composer', 'Producer') for l in LABELS])
        res = H.resources(image)
        o, s = res['Str '][N.S_COMPOSER_TITLE]
        self.assertEqual(image[o:o + s], b'Producer Albums\0')

    def test_native_stock_cycle_script_reads_real_selected_menu_properties(self):
        m = H.VMWidgets(self.image)
        menu = self.widget_menu(m, 0x7100)
        m.write(RENDERER + 0x28, menu)
        m.bind(0x1393, 3, RENDERER)
        m.bind(0x13b3, 35, H.WIDGET_SETTINGS)
        calls = []
        m.hook(0x156ef4, lambda: calls.append(tuple(m.reg(i) for i in range(4))) or 0)
        for index, key in ((4, 0x6057), (5, 0x605b)):         # Shuffle, Repeat
            m.write(m.read(menu + 0xa8) + 0xa4, index)
            self.assertEqual(m.run(4320, 0), TRUE)
            self.assertEqual(calls[-1], (H.WIDGET_SETTINGS, key, 0x6000, 0x60be))
            self.assertEqual(m.call(0x257260, menu), index)

    def test_native_sleep_picker_uses_sleep_setting_from_selected_action_row(self):
        for view in (0x7100, 0x7107, 0x710a):
            with self.subTest(hex(view)):
                m = H.VMWidgets(self.image)
                menu = self.widget_menu(m, view)
                m.write(APP, 0x66fe10)
                history = self.history(m)
                self.selector_hook(m, 2, 0x70, lambda: 0)
                for selector in (0xc4, 0xc5):
                    ptr, virtual = m.member(3, selector)
                    m.hooks.pop(m.read(0x66fa6c + ptr) if virtual else ptr, None)
                m.write(RENDERER + 0x28, menu)
                m.bind(0x1393, 3, RENDERER)
                m.bind(0x1392, 2, APP)
                m.bind(0x13b3, 35, H.WIDGET_SETTINGS)
                m.write(m.read(menu + 0xa8) + 0xa4, 6)            # Sleep Timer
                calls = []
                m.hook(0x156ec4, lambda: calls.append((m.reg(1), m.reg(2))) or 0)
                self.assertEqual(m.run(4326, 0), TRUE)
                self.assertEqual(calls, [(0x6081, 0x6000)])
                self.assertEqual(self.history_chain(m, history), [4328])
                self.selector_hook(m, 3, 0xc4, lambda: 30)
                writes = []
                m.hook(0x156ef4, lambda: writes.append(tuple(m.reg(i) for i in (1, 2, 3))) or 0)
                self.assertEqual(m.run(4330, 0), TRUE)
                self.assertEqual(writes, [(0x6081, 0x6000, 30)])


# -- the real query and album index (Apple's predicate 0x1142A8 and album list) -------------------

PERSON = 'Café 🎵'
LABEL = 'Ninja Tune ✓'


@unittest.skipUnless(BUILT, 'needs unicorn (.venv-dev) and a 5G/5.5G firmware dump')
class NowPlayingQueryNative(unittest.TestCase):
    setUpClass = classmethod(NowPlayingNative.setUpClass.__func__)
    resource = NowPlayingNative.resource
    machine = NowPlayingNative.machine
    vm = NowPlayingNative.vm
    selector_hook = NowPlayingNative.selector_hook
    history = NowPlayingNative.history
    history_chain = NowPlayingNative.history_chain

    def library(self, m, rows, current=0):
        """rows: (artist, album, composer[, genre]). Artists and composers share the database's name
        pool (+0xE0), albums (+0x138) and genres (+0x190) have their own. The genre is Pop if not given."""
        rows = [tuple(r) + ('Pop',) * (4 - len(r)) for r in rows]
        entries, records = [], []
        pools = {DB + 0xe0: {}, DB + 0x138: {}, DB + 0x190: {}}
        string_at = 0x100e0000
        for index, (artist, album, composer, genre) in enumerate(rows):
            record = 0x100d3000 + index * 0x200
            entry = 0x100d9000 + index * 0x40
            m.write(record, DB)
            for field, pool, name, ident in ((0x2c, DB + 0xe0, artist, 2 * index + 1),
                                             (0x3c, DB + 0xe0, composer, 2 * index + 2),
                                             (0x34, DB + 0x138, album, index + 1),
                                             (0x40, DB + 0x190, genre, index + 1)):
                m.write(record + field, ident)
                data = name.encode('utf-16le')
                m.cpu.mem_write(string_at, data)
                pools[pool][ident] = (string_at, data)
                string_at += 0x200
            m.write(entry, QUEUE)
            m.write(entry + 0x20, record)
            entries.append(entry)
            records.append(record)
        m.write(QUERY + 0xcf8, DB)
        m.write(QUERY + 0xce4, QUEUE)
        m.write(ORDER + 0x10, *entries)
        album_order = sorted(range(len(rows)), key=lambda i: rows[i][1])
        m.write(QUEUE + 0x314, ORDER + 0x200)
        m.write(ORDER + 0x210, *(entries[i] for i in album_order))
        # Apple's list builders read the library sorted by album (sort 6), artist (7), composer (24) or
        # genre (9)
        orders = {6: album_order, 7: sorted(range(len(rows)), key=lambda i: rows[i][0]),
                  24: sorted(range(len(rows)), key=lambda i: rows[i][2]),
                  9: sorted(range(len(rows)), key=lambda i: rows[i][3])}
        m.cpu.mem_write(HEADER + 0x32, struct.pack('<H', len(entries)))
        m.write(UI + 0x28, 0x676608, records[current], QUERY, 1)
        m.hook(0x255c60, lambda: 1)
        m.hook(0xa8178, m.allocate)
        m.hook(0xa7f9c, m.free)
        m.hook(0xa7200, lambda: 0)
        m.hook(0xb9f20, lambda: 0)

        def sorted_entry():
            order = orders[m.reg(1)]
            return entries[order[m.reg(3)]] if m.reg(3) < len(rows) else 0

        def storage_pointer():
            pointer, data = pools[m.reg(0)][m.reg(1)]
            m.write(m.reg(2), pointer)
            m.write(m.reg(3), len(data))
            return 0

        def storage_copy():
            _, data = pools[m.reg(0)][m.reg(1)]
            maximum = m.read(m.cpu.reg_read(arm.UC_ARM_REG_SP))
            data = data[:maximum]
            m.cpu.mem_write(m.reg(2), data)
            m.write(m.reg(3), len(data))
            return 0

        def reset_entry_cache():
            for entry in entries:
                m.cpu.mem_write(entry + 0x1c, b'\0')
            return 0
        m.hook(0x9c8e4, sorted_entry)
        m.hook(0x9efe0, storage_pointer)
        m.hook(0x9eff8, storage_copy)
        m.hook(0xb79e0, reset_entry_cache)
        return entries

    def query_vm(self, rows):
        m = self.vm()
        history = self.history(m)
        entries = self.library(m, rows)
        for address in (0x1e90cc, 0x1e7728, 0x1e7628, 0x1e7f08):   # real album refresh/count/context
            m.hooks.pop(address, None)
        m.hook(m.read(0x670fbc + 0x54), lambda: 0)
        for atom in (4002, 4202, 4244, N.SCREEN):
            m.call(0x1d27e8, APP, atom * 4 + 2)
        return m, history, entries

    def text(self, m, address):
        count = struct.unpack('<H', m.cpu.mem_read(address, 2))[0]
        self.assertLessEqual(count, 255)
        return bytes(m.cpu.mem_read(address + 2, count * 2)).decode('utf-16le')

    def album_names(self, m):
        count = m.call(0x1e7728, UI)
        names = []
        for index in range(count):
            self.assertEqual(m.call(0x9c9fc, QUERY, index, TEXT), 0)
            names.append(self.text(m, TEXT))
        return names

    ROWS = [(PERSON, 'Alpha', 'Other', LABEL), ('Other', 'Beta', PERSON, 'Jazz'), ('Other', 'Gamma', 'Someone', 'Jazz'),
            (PERSON, 'Delta', PERSON, LABEL)]

    def test_artist_and_composer_show_their_own_albums(self):
        for command, filt, mode, albums, matches in ((N.ARTIST, 0x228, 5, ['Alpha', 'Delta'], [1, 0, 0, 1]),
                                                     (N.COMPOSER, 0x428, 7, ['Beta', 'Delta'], [0, 1, 0, 1])):
            with self.subTest(command):
                m, history, entries = self.query_vm(self.ROWS)
                m.write(UI + 0x28, 0x676608, 0x100d3000 + 3 * 0x200, QUERY, 1)   # playing: Delta
                playing = bytes(m.cpu.mem_read(PLAYING, 0x30))
                self.assertEqual(m.run(command, 0), TRUE)
                self.assertEqual(self.history_chain(m, history), [4184, N.SCREEN, 4244, 4002])
                self.assertEqual(self.album_names(m), albums)
                self.assertEqual(m.read(UI + 0xc4), 3)         # two albums plus the All row
                self.assertEqual([m.call(0x1142a8, QUERY, e, 0) for e in entries], matches)
                self.assertEqual(self.text(m, QUERY + filt), PERSON)
                for other in (0x228, 0x428, 0x628):
                    if other != filt:
                        self.assertEqual(self.text(m, QUERY + other), '')
                self.assertEqual(m.cpu.mem_read(UI + 0x48d, 1)[0], mode)
                self.assertEqual(bytes(m.cpu.mem_read(PLAYING, 0x30)), playing)

    def titles(self, setup):
        """For each browse: the two arguments its scripts pass to Apple's title script 4020, from a test
        build where 4020 hands them to a watched renderer method (0xCC)."""
        flash = lambda arg: N.symbol(N.RENDERER) + N.op(0x35, 0xCC) + b'\x39' + N.op(0x54, arg) + N.op(0x3A, 1) + b'\x02'
        probe = flash(0) + flash(1) + b'\x43\x05'                 # (0xCC takes one argument)
        changes = N.changes

        def with_probe(*a, **k):
            updates, scripts = changes(*a, **k)
            return updates, {**scripts, 4020: N.make_record(4020, probe, parameters=2)}
        N.changes = with_probe
        try:
            image, _ = H.extension.build_osos(self.stock, {'npmenu'})
        finally:
            N.changes = changes
        out = {}
        for name, (command, *_rest) in KINDS.items():
            m = H.ScriptVM(image)
            seed(m)
            for typ, raw, atom, vt in ((2, APP, 0x1392, 0x66fe10), (3, RENDERER, 0x1393, 0x66fa6c),
                                       (33, UI, 0x13a4, 0x670fbc)):
                m.write(raw, vt)
                m.bind(atom, typ, raw)
            for atom in range(0x1394, 0x1398):
                m.write(m.globals + 4 * (atom - 5010), FALSE)
            history = self.history(m)
            self.library(m, self.ROWS)
            for address in (0x1e90cc, 0x1e7728, 0x1e7628, 0x1e7f08):
                m.hooks.pop(address, None)
            m.hook(m.read(0x670fbc + 0x54), lambda: 0)
            for atom in (4002, 4202, 4244, N.SCREEN):
                m.call(0x1d27e8, APP, atom * 4 + 2)
            m.write(UI + 0x28, 0x676608, 0x100d3000 + 3 * 0x200, QUERY, 1)    # playing: Delta
            setup(m)
            seen = []
            self.selector_hook(m, 3, 0xCC, lambda: seen.append(m.reg(1)) or 0)
            self.assertEqual(m.run(command, 0), TRUE)
            calls = [tuple(seen[i:i + 2]) for i in range(0, len(seen), 2)]
            out[name] = calls[-1]          # (the parents' titles come first: Now Playing, the menu)
        return out

    def test_title_is_the_name_when_its_row_is_found(self):
        titles = self.titles(lambda m: None)
        self.assertEqual(titles, {'album': (0x6380, 0x63af), 'artist': (0x6380, 0x63ad),
                                  'composer': (0x6380, 0x63ae), 'label': (0x6380, 0x63b0)})

    def test_title_falls_back_to_the_fixed_heading(self):
        def no_lists(m):
            for count in (0x9dec4, 0x9df68, 0x9de88, 0x9df94):
                m.hook(count, lambda: 0)
        titles = self.titles(no_lists)
        self.assertEqual(titles, {'album': (0x80, N.S_ALBUM_TITLE), 'artist': (0x80, N.S_ARTIST_TITLE),
                                  'composer': (0x80, N.S_COMPOSER_TITLE), 'label': (0x80, N.S_LABEL_TITLE)})

    def test_browsed_row_is_the_name_in_apples_list(self):
        # Delta is playing: artist and composer Café 🎵, album Delta
        for command, sym, row_at, name_at, expected in ((N.ARTIST, 'actions_artist', 0x3f0, 0x9cabc, PERSON),
                                                        (N.COMPOSER, 'actions_composer', 0x3f4, 0x9ccc4, PERSON),
                                                        (N.ALBUM, 'actions_album', 0x3f8, 0x9c9fc, 'Delta')):
            with self.subTest(sym):
                m, history, entries = self.query_vm(self.ROWS)
                m.write(UI + 0x28, 0x676608, 0x100d3000 + 3 * 0x200, QUERY, 1)
                self.assertEqual(m.run(command, 0), TRUE)
                row = m.read(UI + row_at)
                self.assertGreater(row, 0)
                self.assertEqual(m.call(self.symbols[sym], UI, -8), 1)
                self.assertEqual(m.call(name_at, QUERY, row - 1, TEXT), 0)   # Apple's name at that row
                self.assertEqual(self.text(m, TEXT), expected)

    def label_image(self, form):
        """The Now Playing menu built on Apple's osos with the label list opening `form`: artists
        (Apple's), composers or albums (patch.py's 'composers' / 'albums' on the 5G; osos offsets)."""
        osos = bytearray(self.stock)
        if form != 'artists':
            import patch
            for o, old, new in patch.MODELS['5g']['patches'][form]['edits']:
                o -= 0x4600
                self.assertEqual(bytes(osos[o:o + len(old)]), old)
                osos[o:o + len(new)] = new
        image, _ = H.extension.build_osos(bytes(osos), {'npmenu'})
        return image

    def label_state(self, m, entries):
        """What a label pick leaves behind: filters, the genre row and index, mode, matching tracks."""
        return {'filters': [self.text(m, QUERY + o) for o in (0x28, 0x228, 0x428, 0x628)],
                'indexes': [m.read(QUERY + o) for o in (0xc, 0x10, 0x14)],
                'row': m.read(UI + 0x3fc),
                'mode': m.cpu.mem_read(UI + 0x48d, 1)[0],
                'tracks': [m.call(0x1142a8, QUERY, e, 0) for e in entries]}

    def test_browse_label_opens_what_picking_the_label_opens(self):
        # Delta is playing (label LABEL, also on Alpha); Apple's own pick: 4209 with LABEL's row in the
        # label list (row 0 is All; the list is sorted: Jazz, LABEL)
        for form, leaf, lists in (('artists', 4202, (0x9dec4, 0x9cabc, [PERSON])),
                                  ('composers', 4174, (0x9df68, 0x9ccc4, ['Other', PERSON])),
                                  ('albums', 4184, (0x9de88, 0x9c9fc, ['Alpha', 'Delta']))):
            with self.subTest(form):
                self.image = self.label_image(form)
                states = []
                for how in ('browse', 'apple'):
                    m, history, entries = self.query_vm(self.ROWS)
                    m.write(UI + 0x28, 0x676608, 0x100d3000 + 3 * 0x200, QUERY, 1)
                    playing = bytes(m.cpu.mem_read(PLAYING, 0x30))
                    if how == 'browse':
                        self.assertEqual(m.run(N.LABEL, 0), TRUE)
                        self.assertEqual(self.history_chain(m, history), [leaf, N.SCREEN, 4244, 4002])
                        self.assertEqual(m.call(self.symbols['actions_genre'], UI, -8), 1)
                    else:
                        # Music (the library source), Labels (4207, Apple's list builder 0x12B), the row
                        m.call(0xb29b0, QUERY, 0)
                        m.call(0xb2894, QUERY, 1, 3)
                        m.hooks.pop(m.member(33, 0x12b)[0])
                        self.assertEqual(m.run(4207, 0), TRUE)
                        self.assertEqual(self.history_chain(m, history)[0], 4208)
                        self.selector_hook(m, 3, 0xc7, lambda: 2)
                        self.assertEqual(m.run(N.PICKED, 0), TRUE)
                        self.assertEqual(self.history_chain(m, history)[:2], [leaf, 4208])
                    self.assertEqual(bytes(m.cpu.mem_read(PLAYING, 0x30)), playing)
                    count, name_at, names = lists
                    found = []
                    for index in range(m.call(count, QUERY)):
                        self.assertEqual(m.call(name_at, QUERY, index, TEXT), 0)
                        found.append(self.text(m, TEXT))
                    self.assertEqual(sorted(found), sorted(names))
                    states.append(self.label_state(m, entries))
                browse, apple = states
                self.assertEqual(browse['filters'], [LABEL, '', '', ''])
                self.assertEqual(browse['tracks'], [1, 0, 0, 1])
                self.assertEqual(browse['mode'], 3)
                self.assertEqual(browse['row'], 2)
                self.assertEqual(browse['indexes'][0], 1)
                self.assertEqual(browse, apple)

    def test_browse_label_without_its_row_still_filters(self):
        # The label's row isn't found (no list): its name is the filter, Apple's lists are dropped and
        # the title is the fixed heading (operation -8 says not found)
        m, history, entries = self.query_vm(self.ROWS)
        m.write(UI + 0x28, 0x676608, 0x100d3000 + 3 * 0x200, QUERY, 1)
        m.hook(0x9df94, lambda: 0)
        self.assertEqual(m.run(N.LABEL, 0), TRUE)
        self.assertEqual(self.history_chain(m, history), [4202, N.SCREEN, 4244, 4002])
        self.assertEqual(self.text(m, QUERY + 0x28), LABEL)
        self.assertEqual([m.call(0x1142a8, QUERY, e, 0) for e in entries], [1, 0, 0, 1])
        self.assertEqual(m.read(UI + 0x3fc), 0xffffffff)
        self.assertEqual(m.call(self.symbols['actions_genre'], UI, -8), 0)

    def test_label_script_follows_the_label_switches(self):
        for form in ('artists', 'composers', 'albums'):
            with self.subTest(form):
                image = self.label_image(form)
                o, s = H.resources(image)['TCmd'][0x2380]
                code = N.script_functions(image[o:o + s])[N.LABEL]
                self.assertIn(N.PICKED_FORMS[form][2][:-2], code)

    def test_composer_with_one_album_stays_on_albums(self):
        m, history, _ = self.query_vm([(PERSON, 'Alpha', 'Solo'), ('Solo', 'Gamma', 'Other')])
        m.write(UI + 0x28, 0x676608, 0x100d3000, QUERY, 1)   # playing: the first track (composer Solo)
        self.assertEqual(m.run(N.COMPOSER, 0), TRUE)
        self.assertEqual(self.history_chain(m, history), [4184, N.SCREEN, 4244, 4002])
        self.assertEqual(self.album_names(m), ['Alpha'])
        self.assertEqual(m.read(UI + 0xc4), 2)

    def test_composer_album_selection_opens_filtered_songs(self):
        m, history, entries = self.query_vm(self.ROWS)
        m.write(UI + 0x28, 0x676608, 0x100d3000 + 0x200, QUERY, 1)   # playing: Beta (composer PERSON)
        self.assertEqual(m.run(N.COMPOSER, 0), TRUE)
        self.assertEqual(self.album_names(m), ['Beta', 'Delta'])
        self.selector_hook(m, 3, 0xc7, lambda: 2)                       # row 2: Delta (row 0 is All)
        self.assertEqual(m.run(4185, 0), TRUE)
        self.assertEqual(self.history_chain(m, history), [4164, 4184, N.SCREEN, 4244, 4002])
        self.assertEqual(self.text(m, QUERY + 0x428), PERSON)
        self.assertEqual(self.text(m, QUERY + 0x628), 'Delta')
        self.assertEqual([m.call(0x1142a8, QUERY, e, 0) for e in entries], [0, 0, 0, 1])
        self.assertEqual(m.run(3973, 0), TRUE)
        self.assertEqual(self.history_chain(m, history), [4184, N.SCREEN, 4244, 4002])
        self.assertEqual(m.run(3973, 0), TRUE)
        self.assertEqual(self.history_chain(m, history), [N.SCREEN, 4244, 4002])

    def test_repeated_album_artist_composer_use_native_query_with_real_callbacks(self):
        m, history, entries = self.query_vm(self.ROWS)
        m.instruction_limit = 1000000
        m.hooks.pop(0x140384)
        playing = bytes(m.cpu.mem_read(PLAYING, 0x30))
        for command, leaf, predicate in ((N.ARTIST, 4184, [1, 0, 0, 1]), (N.ALBUM, 4164, [1, 0, 0, 0]),
                                         (N.COMPOSER, 4184, [1, 0, 0, 0]), (N.ARTIST, 4184, [1, 0, 0, 1])):
            self.assertEqual(m.run(command, 0), TRUE)
            self.assertEqual(self.history_chain(m, history), [leaf, N.SCREEN, 4244, 4002])
            self.assertEqual([m.call(0x1142a8, QUERY, e, 0) for e in entries], predicate)
            self.assertEqual(bytes(m.cpu.mem_read(PLAYING, 0x30)), playing)
            self.assertEqual(m.run(3973, 0), TRUE)
            self.assertEqual(self.history_chain(m, history), [N.SCREEN, 4244, 4002])
        self.assertEqual(m.run(3969, 0), TRUE)
        self.assertEqual(self.history_chain(m, history), [4002])


if __name__ == '__main__':
    unittest.main(verbosity=2)
