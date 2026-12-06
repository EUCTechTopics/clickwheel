"""Build scripts/nowplaying/actions.bin and actions.json from actions.c (developers only).

Needs the dev toolchain in .venv-dev (see docs/DEVELOPERS.md): Apple's clang for the ARM7TDMI
code and ld.lld from the ziglang package to link it at its fixed address. The app never compiles:
it uses the committed actions.bin. tests/test_nowplaying.py checks the committed files equal a fresh
build when the toolchain is there.

  .venv-dev/python/bin/python3 tools/build_nowplaying.py           # (re)write the committed files
  .venv-dev/python/bin/python3 tools/build_nowplaying.py --check   # only compare
"""
import hashlib, json, os, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'scripts', 'nowplaying')
ADDRESS = 0x736400                  # extension.PAYLOAD
SYMBOLS = ('actions_artist', 'actions_composer', 'actions_album', 'actions_genre')


def build():
    from elftools.elf.elffile import ELFFile
    import ziglang
    with tempfile.TemporaryDirectory() as tmp:
        obj, elf = os.path.join(tmp, 'actions.o'), os.path.join(tmp, 'actions.elf')
        subprocess.run(['clang', '--target=armv4t-none-eabi', '-mcpu=arm7tdmi', '-marm', '-O2',
                        '-ffreestanding', '-fno-builtin', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables',
                        '-fno-ident', '-Wall', '-Wextra', '-Werror', '-c', os.path.join(SRC, 'actions.c'), '-o', obj],
                       check=True)
        zig = os.path.join(os.path.dirname(ziglang.__file__), 'zig')
        subprocess.run([zig, 'ld.lld', '-m', 'armelf', '-T', os.path.join(SRC, 'link.ld'), '--build-id=none',
                        '-o', elf, obj], check=True)
        with open(elf, 'rb') as f:
            e = ELFFile(f)
            code = bytearray()
            for s in e.iter_sections():
                if not s['sh_flags'] & 2 or not s['sh_size']:      # SHF_ALLOC
                    continue
                if s.name not in ('.text', '.rodata') or s['sh_flags'] & 1 or s['sh_type'] == 'SHT_NOBITS':
                    sys.exit(f'ERROR: section {s.name} is not allowed (code and read-only data only)')
                at = s['sh_addr'] - ADDRESS
                if at < len(code):
                    sys.exit('ERROR: overlapping sections')
                code.extend(bytes(at - len(code)))
                code.extend(s.data())
            syms = {s.name: s['st_value'] for s in e.get_section_by_name('.symtab').iter_symbols()
                    if s.name in SYMBOLS}
            undefined = [s.name for s in e.get_section_by_name('.symtab').iter_symbols()
                         if s['st_shndx'] == 'SHN_UNDEF' and s.name]
    if undefined:
        sys.exit(f'ERROR: undefined symbols {undefined}')
    if sorted(syms) != sorted(SYMBOLS):
        sys.exit(f'ERROR: symbols {syms}')
    code.extend(bytes(-len(code) % 4))
    meta = {'address': ADDRESS, 'size': len(code), 'sha256': hashlib.sha256(code).hexdigest(),
            'symbols': {k: syms[k] for k in SYMBOLS}}
    return bytes(code), meta


def main():
    code, meta = build()
    bin_path, json_path = os.path.join(SRC, 'actions.bin'), os.path.join(SRC, 'actions.json')
    text = json.dumps(meta, indent=2) + '\n'
    if '--check' in sys.argv:
        same = open(bin_path, 'rb').read() == code and open(json_path).read() == text
        print('OK: the committed actions.bin matches a fresh build' if same else 'DIFFERENT: rebuild and commit')
        sys.exit(0 if same else 1)
    with open(bin_path, 'wb') as f:
        f.write(code)
    with open(json_path, 'w') as f:
        f.write(text)
    print(f'wrote actions.bin ({len(code)} bytes) and actions.json: ' +
          ', '.join(f'{k} 0x{v:x}' for k, v in meta['symbols'].items()))


if __name__ == '__main__':
    main()
