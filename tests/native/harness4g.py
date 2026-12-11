"""An ARM emulator for the iPod 4G 3.1.1 firmware (Unicorn), as harness.py is for the iPod Video: runs
Apple's own code on a built osos, with memory laid out by the firmware's own data initialisation table.
Developers only (needs .venv-dev: unicorn); no device access. The 4G's addresses are in
docs/REVERSE_ENGINEERING.md ("iPod 4G 3.1.1", "Stage 2a").
"""
import glob, os, struct, sys

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_HOOK_CODE
from unicorn import arm_const as arm

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import extension  # noqa: E402

REG = [getattr(arm, f'UC_ARM_REG_R{i}') for i in range(13)]
OSOS = 0x4600                       # osos's start in the partition
APPLE_LEN = 0x356F14
DATA_INIT = 0x203B8                 # the firmware's data initialisation table: 12 entries of 20 bytes
                                    # (source, destination, size, zeros after it, destination + size)
SCRATCH = 0x10500000                # objects the tests build (above the firmware's data and bss)
STACK, RETURN = 0x105fe000, 0x105ff000


def apple_partition():
    """A 4G 3.1.1 firmware copy on this Mac without its extension, or None."""
    for p in sorted(glob.glob(os.path.expanduser('~/Library/Application Support/Clickwheel/*/ipod.bin'))):
        with open(p, 'rb') as f:
            buf = f.read()
        if len(buf) != 0x2000000:
            continue
        try:
            base = extension.strip(buf)
            if extension.layout(base)['profile'].name == '4g':
                return base
        except extension.ExtensionError:
            continue
    return None


class Machine4G:
    def __init__(self, osos):
        self.image = osos
        self.cpu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        self.cpu.mem_map(0, 0x400000)                      # osos (the extended one is 0x380000)
        self.cpu.mem_write(0, osos)
        self.cpu.mem_map(0x10000000, 0x600000)             # SDRAM: osos's copy, the data, our objects
        self.cpu.mem_write(0x10000000, osos)
        self.cpu.mem_map(0x14000000, 0x600000)             # the uncached view of the same memory
        self.cpu.mem_map(0x40000000, 0x20000)              # the internal RAM
        for e in range(DATA_INIT, DATA_INIT + 20 * 12, 20):
            source, dest, size, zero, end = struct.unpack_from('<5I', osos, e)
            assert end == dest + size, 'not the data initialisation table'
            if not size and not zero:
                continue
            source &= 0x3FFFFFF
            if size:
                self.cpu.mem_write(dest, osos[source:source + size])
            if zero:
                self.cpu.mem_write(dest + size, bytes(zero))
        self.hooks = {}
        self.cpu.hook_add(UC_HOOK_CODE, self.dispatch)
        self.cursor = SCRATCH

    def new(self, size):
        """Zeroed memory for an object a test builds."""
        at = self.cursor
        self.cursor += (size + 15) & ~15
        assert self.cursor < STACK - 0x10000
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
        """Replace the function at `a`: f() runs instead (its result, if any, in r0)."""
        self.hooks[a] = f

    def dispatch(self, cpu, pc, size, context):
        if pc in self.hooks:
            value = self.hooks[pc]()
            if value is not None:
                cpu.reg_write(REG[0], value & 0xffffffff)
            cpu.reg_write(arm.UC_ARM_REG_PC, cpu.reg_read(arm.UC_ARM_REG_LR))

    def call(self, address, *args, regs=None):
        """Run the function at `address` with r0-r3 = args (more on the stack) and any other registers
        from `regs` ({number: value}); returns r0."""
        for r in REG:
            self.cpu.reg_write(r, 0)
        for r, value in zip(REG, args[:4]):
            self.cpu.reg_write(r, value & 0xffffffff)
        for n, value in (regs or {}).items():
            self.cpu.reg_write(REG[n], value & 0xffffffff)
        if len(args) > 4:
            self.write(STACK, *args[4:])
        self.cpu.reg_write(arm.UC_ARM_REG_SP, STACK)
        self.cpu.reg_write(arm.UC_ARM_REG_LR, RETURN)
        try:
            self.cpu.emu_start(address, RETURN, count=300000)
        except Exception as e:
            raise AssertionError(f'ARM failure at PC={self.cpu.reg_read(arm.UC_ARM_REG_PC):#x}, entry={address:#x}') from e
        assert self.cpu.reg_read(arm.UC_ARM_REG_PC) == RETURN, 'instruction limit'
        assert self.cpu.reg_read(arm.UC_ARM_REG_SP) == STACK, 'unbalanced stack'
        return self.reg(0)
