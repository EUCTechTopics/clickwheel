"""The iPod 1G's Browse code (scripts/nowplaying/actions_1g.c) on Apple's 1G 1.5 code in an emulator (Unicorn):
Apple's own select functions and reset run; the playing track and the lists are stand-ins (no music database).
Developers only:  .venv-dev/python/bin/python3 -m unittest discover -s tests/native -v
(skipped without unicorn or without firmware/ipod1g.bin). No device access."""
import json, os, struct, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
NATIVE = os.path.join(ROOT, 'scripts', 'nowplaying')
PATH = os.path.join(ROOT, 'firmware', 'ipod1g.bin')
try:
    from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE
    from unicorn import arm_const as arm
    BASE = open(PATH, 'rb').read() if os.path.exists(PATH) else None
except ImportError:
    BASE = None

REG = [getattr(arm, f'UC_ARM_REG_R{i}') for i in range(13)] if BASE else []
SCRATCH, STACK, RETURN = 0x10000000, 0x100fe000, 0x100ff000
# per category: Apple's select (ui, row), count (query), name of row i, setter (query, i), getter (track, buffer),
# the music screen's selected row, the mode for a row
SELECT = {'artist': (0x5BD10, 0x35B68, 0x35CA8, 0x35FF8, 0x6F494, 0x1614, 5),
          'composer': (0x5BD84, 0x35B98, 0x35CE4, 0x36068, 0x6F444, 0x1618, 7),
          'album': (0x5BDF8, 0x35BC8, 0x35D20, 0x360D8, 0x6F480, 0x161C, 9),
          'genre': (0x5BE74, 0x35B38, 0x35C6C, 0x35F7C, 0x6F46C, 0x1620, 3)}
WORDS = {'artist': 0x2164D4, 'composer': 0x2164D8, 'album': 0x2164DC, 'genre': 0x2164E0}


def utf16(s):
    return struct.pack('<H', len(s)) + s.encode('utf-16le')


class Machine1G:
    def __init__(self, osos):
        self.cpu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        self.cpu.mem_map(0, 0x400000)
        self.cpu.mem_write(0, osos)
        self.cpu.mem_map(SCRATCH, 0x100000)
        self.cursor = SCRATCH
        self.hooks = {}
        self.cpu.hook_add(UC_HOOK_CODE, self.dispatch)

    def new(self, size):
        at = self.cursor
        self.cursor += (size + 15) & ~15
        return at

    def reg(self, n):
        return self.cpu.reg_read(REG[n])

    def read(self, a):
        return struct.unpack('<I', self.cpu.mem_read(a, 4))[0]

    def read8(self, a):
        return self.cpu.mem_read(a, 1)[0]

    def write(self, a, *v):
        self.cpu.mem_write(a, struct.pack(f'<{len(v)}I', *(x & 0xffffffff for x in v)))

    def hook(self, a, f):
        self.hooks[a] = f

    def dispatch(self, cpu, pc, size, context):
        if pc in self.hooks:
            value = self.hooks[pc]()
            if value is not None:
                cpu.reg_write(REG[0], value & 0xffffffff)
            cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))

    def call(self, address, *args):
        for r in REG:
            self.cpu.reg_write(r, 0)
        for r, value in zip(REG, args):
            self.cpu.reg_write(r, value & 0xffffffff)
        self.cpu.reg_write(arm.UC_ARM_REG_SP, STACK)
        self.cpu.reg_write(arm.UC_ARM_REG_LR, RETURN)
        self.cpu.emu_start(address, RETURN, count=300000)
        assert self.cpu.reg_read(arm.UC_ARM_REG_PC) == RETURN, 'instruction limit'
        return self.reg(0)


@unittest.skipUnless(BASE, 'needs unicorn (.venv-dev) and firmware/ipod1g.bin')
class Browse1G(unittest.TestCase):
    built = False

    def setUp(self):
        with open(os.path.join(NATIVE, 'actions_1g.bin'), 'rb') as f:
            self.code = f.read()
        with open(os.path.join(NATIVE, 'actions_1g.json')) as f:
            self.meta = json.load(f)

    def osos(self):
        return BASE[0x4400:0x4400 + 0x315AA8]

    def machine(self, names=('Help!', 'Abbey Road', 'Revolver'), playing='Abbey Road', kind='album'):
        m = Machine1G(self.osos())
        m.cpu.mem_write(self.meta['address'], self.code)
        ui, query, base, owner, entry, track, playing_list = (m.new(0x2000), m.new(0x1000), m.new(0x10), m.new(0x300),
                                                              m.new(0x40), m.new(0x60), m.new(0x100))
        m.write(ui + 0x1C, query)
        m.write(query, base)
        m.write(base + 4, owner)
        m.write(owner + 0x2AC, entry)
        m.write(entry, playing_list)
        m.write(entry + 0x20, track)
        m.write(query + 0x48, playing_list)
        select, count, name_at, setter, getter, row_at, mode = SELECT[kind]
        m.selected = []
        m.hook(getter, lambda: m.cpu.mem_write(m.reg(1), utf16(playing)) if playing is not None else None)
        m.hook(count, lambda: len(names))
        m.hook(name_at, lambda: m.cpu.mem_write(m.reg(2), utf16(names[m.reg(1)])))
        m.hook(setter, lambda: m.selected.append((m.reg(0), m.reg(1))) or 0)
        m.hook(0x35F1C, lambda: 0)          # (the reset's query part: Apple's database code)
        m.ui, m.query = ui, query
        return m

    def run_action(self, m, operation, kind='album'):
        return m.call(self.meta['symbols'][f'actions1g_{kind}'], m.ui, operation)

    def test_browse_selects_the_playing_songs_row_with_apples_select(self):
        for kind in SELECT:
            with self.subTest(kind=kind):
                m = self.machine(kind=kind)
                *_, row_at, mode = SELECT[kind]
                m.write(m.ui + 0x1610, 7)                                   # a selection before: reset
                self.assertEqual(self.run_action(m, -2, kind), 1)
                self.assertEqual(m.selected, [])
                self.assertEqual(self.run_action(m, -3, kind), 1)
                self.assertEqual(m.selected, [(m.query, 1)])               # Apple's setter: row 2 - 1
                self.assertEqual(m.read(m.ui + row_at), 2)
                self.assertEqual(m.read8(m.ui + 0x1663), mode)
                self.assertEqual(m.read(m.ui + 0x1610), 0xFFFFFFFF)        # Apple's reset ran
                self.assertEqual(self.run_action(m, -8, kind), 1)

    def test_name_not_in_the_list_changes_nothing(self):
        m = self.machine(playing='Let It Be')
        self.assertEqual(self.run_action(m, -2), 1)
        self.assertEqual(self.run_action(m, -3), 0)
        self.assertEqual(m.selected, [])

    def test_no_playing_song(self):
        m = self.machine()
        m.write(m.query + 0x48, 0)
        self.assertEqual(self.run_action(m, -2), 0)
        m = self.machine()
        m.write(m.query + 0x48, m.new(0x100))                         # the entry plays another list
        self.assertEqual(self.run_action(m, -3), 0)
        m = self.machine(playing='')
        self.assertEqual(self.run_action(m, -2), 0)

    def test_ordinary_rows_go_to_apples_select(self):
        m = self.machine()
        self.assertEqual(self.run_action(m, 3), 1)
        self.assertEqual(m.selected, [(m.query, 2)])
        self.assertEqual(m.read(m.ui + 0x161C), 3)

    def top_row_machine(self, list_table=0x12C0C8, focused=True):
        """A renderer (Apple's renderer class table 0x128640) with a list in focus (Apple's list table) whose rows'
        widget is a stand-in; Apple's lookup returns the renderer, Apple's class check, row setter run."""
        m = self.machine()
        renderer, lst, rows, table = m.new(0x100), m.new(0x100), m.new(0x20), m.new(0x200)
        m.write(renderer, 0x128640)
        m.write(renderer + 0x24, lst if focused else 0)
        m.write(lst, list_table)
        m.write(lst + 0x90, rows)
        m.write(rows, table)
        stub = m.new(0x10)
        m.write(table + 0x110, (stub - table) & 0xffffffff)          # the row widget's setter (relative)
        m.rows = []
        m.hook(stub, lambda: m.rows.append((m.reg(0), m.reg(1))))
        m.updates = []
        update = (m.read(list_table + 0x148) + list_table) & 0xffffffff    # the list's update: Apple's drawing
        m.hook(update, lambda: m.updates.append(m.reg(0)))
        m.hook(0x14CCC, lambda: renderer if m.reg(0) == 0x2500 else 0)
        m.list, m.rows_widget = lst, rows
        return m

    def test_top_row_through_apples_row_setter(self):
        m = self.top_row_machine()
        self.assertEqual(self.run_action(m, -16), 1)
        self.assertEqual(m.rows, [(m.rows_widget, 0)])
        self.assertEqual(m.updates, [m.list])
        self.assertEqual(m.selected, [])

    def test_top_row_needs_a_list_in_focus(self):
        m = self.top_row_machine(focused=False)
        self.assertEqual(self.run_action(m, -16), 0)
        m = self.top_row_machine(list_table=0x12BF10)                 # another kind of list (not class 0x1800)
        self.assertEqual(self.run_action(m, -16), 0)
        self.assertEqual(m.rows, [])

    def test_the_table_words_are_apples_selects(self):
        o = self.osos()
        for kind, word in WORDS.items():
            self.assertEqual(struct.unpack_from('<I', o, word)[0], SELECT[kind][0])


if __name__ == '__main__':
    unittest.main()
