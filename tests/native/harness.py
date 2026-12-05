"""An ARM emulator for the iPod Video 1.3 firmware (Unicorn): runs Apple's own code and script VM on
a built osos. Developers only (needs .venv-dev: unicorn); no device access.

Ported from iPod Enhanced (github.com/sd-zhang/ipod-enhanced, targets/ipod55g/research_actions.py),
Copyright (c) 2026 sd-zhang, MIT License (see THIRD_PARTY_NOTICES.txt). OS allocation, graphics and
event boundaries are supplied by hooks; everything else executes the firmware's ARM code.
"""
import glob, os, struct, sys

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE
from unicorn import arm_const as arm

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import extension  # noqa: E402
import nowplaying  # noqa: E402

REG = [getattr(arm, f'UC_ARM_REG_R{i}') for i in range(13)]
APP, RENDERER, UI, QUERY, PREFS, OUT = (0x10001000, 0x10003000, 0x10005000, 0x10007000, 0x10009000, 0x10010000)
STACK, RETURN = 0x100fe000, 0x100ff000
CLASS_BASE, MEMBER_BASE = 0x4fee68, 0x10821690
TRUE, FALSE = 0xc0000002, 0xc0000000


def resources(image):
    """{tag: {key: (osos offset, size)}} through the directories in use (the BMap key Apple has twice
    is left out, as in iPod Enhanced's parser)."""
    out = {}
    for tag, (_, _, rows) in extension.resource_dirs(image).items():
        d, dup = {}, set()
        for k, o, s in rows:
            if k in d:
                dup.add(k)
            d[k] = (o, s)
        for k in dup:
            del d[k]
        out[tag] = d
    return out


def word(b, o):
    return struct.unpack_from('<I', b, o)[0]


def apple_osos(producers=False):
    """Apple's osos from a firmware dump on this Mac (5G or 5.5G; stripped of any extension), or
    None. producers: with the English Composers menu renamed (the caption follows it)."""
    paths = sorted(glob.glob(os.path.join(ROOT, 'firmware', '*.bin'))) + \
        sorted(glob.glob(os.path.expanduser('~/Library/Application Support/Clickwheel/iPod-5*/ipod.bin')))
    for p in paths:
        with open(p, 'rb') as f:
            buf = f.read()
        if len(buf) not in (0x4000000, 0xA000000):
            continue
        try:
            base = extension.strip(buf)
            lay = extension.layout(base)
            osos = bytearray(base[lay['start']:lay['start'] + lay['length']])
            extension.build_osos(bytes(osos), {'exp-layout'})        # Apple's 1.3 build?
        except extension.ExtensionError:
            continue
        at = nowplaying.COMPOSERS_STRING
        osos[at:at + 9] = b'Producers' if producers else b'Composers'
        return bytes(osos)
    return None


def built(producers=False):
    """(Apple's osos, the osos with the Now Playing menu, the code's symbols), or None."""
    stock = apple_osos(producers)
    if stock is None:
        return None
    image, _ = extension.build_osos(stock, {'npmenu'})
    return stock, image, nowplaying.code()[1]['symbols']


class Machine:
    def __init__(self, image):
        self.image = image
        self.cpu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        self.cpu.mem_map(0, 0x800000)
        self.cpu.mem_write(0, image)
        self.cpu.mem_map(0x10000000, 0x100000)
        self.cpu.mem_map(0x10700000, 0x100000)
        self.cpu.mem_write(0x10700000, image[0x700000:])
        self.cpu.mem_map(0x10800000, 0x100000)
        for entry in range(0x84058, 0x840d0, 20):         # the firmware's own data initialisation table
            source, dest, size = struct.unpack_from('<3I', image, entry)
            if 0x10800000 <= dest < 0x10900000:
                source &= 0x3ffffff
                self.cpu.mem_write(dest, image[source:source + size])
        self.hooks = {}
        self.cpu.hook_add(UC_HOOK_CODE, self.dispatch)
        self.cursor = 0x10020000
        self.allocations = {}
        self.freed = []
        for addr in (0x120cbc, 0x11e6ac):
            self.hook(addr, self.allocate)
        for addr in (0x11c794, 0x11ab70):
            self.hook(addr, self.free)

    def reg(self, n):
        return self.cpu.reg_read(REG[n])

    def read(self, a):
        return struct.unpack('<I', self.cpu.mem_read(a, 4))[0]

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

    def allocate(self):
        size = self.reg(0)
        if self.cpu.reg_read(arm.UC_ARM_REG_PC) == 0x11e6ac:
            assert size == 0
            size = self.reg(1)
        at = self.cursor
        self.cursor += (size + 15) & ~15
        assert self.cursor < 0x100d0000, (size, hex(self.cursor))
        self.allocations[at] = size
        return at

    def free(self):
        self.freed.append(self.reg(0))

    def call(self, address, *args):
        for r in REG:
            self.cpu.reg_write(r, 0)
        for r, value in zip(REG, args[:4]):
            self.cpu.reg_write(r, value & 0xffffffff)
        if len(args) > 4:
            self.write(STACK, *args[4:])
        self.cpu.reg_write(arm.UC_ARM_REG_SP, STACK)
        self.cpu.reg_write(arm.UC_ARM_REG_LR, RETURN)
        try:
            self.cpu.emu_start(address, RETURN, count=getattr(self, 'instruction_limit', 300000))
        except Exception as e:
            raise AssertionError(f'ARM failure at PC={self.cpu.reg_read(arm.UC_ARM_REG_PC):#x}, entry={address:#x}') from e
        assert self.cpu.reg_read(arm.UC_ARM_REG_PC) == RETURN, 'instruction limit'
        assert self.cpu.reg_read(arm.UC_ARM_REG_SP) == STACK, 'unbalanced stack'
        return self.reg(0)

    def member(self, typ, selector):
        fields = struct.unpack_from('<17H', self.image, CLASS_BASE + 34 * typ)
        assert fields[9] <= selector < fields[10]
        slot = MEMBER_BASE + 8 * (fields[14] - fields[15] + selector - fields[9])
        return self.read(slot), self.read(slot + 4)


class ScriptVM(Machine):
    def __init__(self, image):
        super().__init__(image)
        self.call(0x25aea0)
        assert self.call(0xd6424, 0x106468, 8192) == 1
        assert self.call(0xfc270) == 1
        assert self.call(0xe0d80) == 1
        offset, size = resources(image)['TCmd'][0x2380]
        self.call(0x106280, offset, size)
        self.root = self.read(0x108c880c)
        self.globals = self.read(0x10822ac0)

    def object(self, typ, raw):
        obj = self.call(0xc81b0, CLASS_BASE + 34 * typ, self.root, self.read(0x108c8810))
        self.write(obj + 0x2c, raw | 1)
        return obj

    def bind(self, atom, typ, raw):
        obj = self.object(typ, raw)
        self.call(0x15ffd8, self.globals + 4 * (atom - 5010), obj)
        return obj

    def run(self, atom, *args):
        assert self.call(0xd6220, atom * 4 + 2, OUT, OUT + 4) == 1
        if args:
            self.write(OUT + 0x100, *args)
        assert self.call(0xd466c, self.root, self.read(OUT), len(args), OUT + 0x100, OUT + 8) == 1
        return self.read(OUT + 8)


# Display boundary for View/Menu construction: the framebuffer/display ancestor, allocation and the
# resource registry are supplied; class factories, resource recursion, menu models and items run ARM.
WIDGET_TASK, WIDGET_SETTINGS, WIDGET_INPUT = 0x10019000, 0x1001c000, 0x1001a000


class WidgetFixture:
    def __init__(self, image):
        super().__init__(image)
        self.hook(0x101800, lambda: WIDGET_TASK)
        self.hook(0x255b18, lambda: 0x1001b000)
        self.write(0x1001b0a4, 0x1001b400)
        self.write(0x1001b480, 0x1001b800)
        self.cpu.mem_write(0x1001b814, b'\x02\x00')
        self.write(RENDERER, 0x66fa6c)
        self.write(WIDGET_SETTINGS, 0x66c8f0)
        self.write(WIDGET_SETTINGS + 0x98, QUERY)
        self.write(QUERY + 0xca0, PREFS)
        self.call(0xf3dc0, PREFS + 8)
        self.hook(0x1d3050, lambda: {0x5e00: RENDERER, 0x6000: WIDGET_SETTINGS}.get(self.reg(0), 0))
        self.hook(0x13d480, lambda: 0)
        self.addresses = {(int.from_bytes(t.encode(), 'big'), k): a
                          for t, rs in resources(image).items() for k, (a, s) in rs.items()}
        self.hook(0x21f3dc, lambda: self.addresses.get((self.reg(0), self.reg(1)), 0))

        def provider():
            pointer = self.addresses.get((self.reg(1), self.reg(2) & 0xffffffff), 0)
            if not pointer:
                pointer = self.addresses.get((self.reg(1), self.reg(2) & 0xffff), 0)
            self.write(self.reg(3), pointer)
            return int(bool(pointer))
        self.hook(0x1d021c, provider)
        for at in (0x25a974, 0x11ca20, 0x11e6ac):
            self.hook(at, self.widget_allocate)
        for at in (0x11ab70, 0x25a8f4):
            self.hook(at, self.free)
        self.debug = []
        self.hook(0x26c0ac, lambda: self.debug.append(chr(self.reg(0) & 255)) or self.reg(0))
        self.call(0x170874)

    def widget_allocate(self):
        old, size = 0, self.reg(0)
        if self.cpu.reg_read(arm.UC_ARM_REG_PC) == 0x11e6ac:
            old, size = self.reg(0), self.reg(1)
        at = self.cursor
        self.cursor += (size + 15) & ~15
        assert self.cursor < 0x100d0000
        self.allocations[at] = size
        if old:
            self.cpu.mem_write(at, bytes(self.cpu.mem_read(old, min(size, self.allocations[old]))))
        return at

    def construct(self, record):
        self.cpu.mem_write(WIDGET_INPUT, record[4:])
        return self.call(0x21a4f4, RENDERER, 0, WIDGET_INPUT, 0x1d2310, 0)

    def children(self, obj):
        count, array = self.read(obj + 0x7c), self.read(obj + 0x80)
        assert count < 20
        return tuple(self.read(array + 4 * i) for i in range(count))

    def item(self, menu, index):
        return self.call(0x2183ec, self.read(menu + 0x144), index)


class Widgets(WidgetFixture, Machine):
    pass


class VMWidgets(WidgetFixture, ScriptVM):
    pass
