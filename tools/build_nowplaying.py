"""Build scripts/nowplaying/actions.bin and actions.json from actions.c (the iPod Video), and
actions_4g.bin / actions_4g.json from actions_4g.c (the iPod 4G) (developers only).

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
# target: (source, linker script, address (the profile's payload), output name, symbols)
TARGETS = {
    'video': ('actions.c', 'link.ld', 0x736400, 'actions',
              ('actions_artist', 'actions_composer', 'actions_album', 'actions_genre')),
    '4g': ('actions_4g.c', 'link_4g.ld', 0x357400, 'actions_4g',
           ('actions4g_artist', 'actions4g_composer', 'actions4g_album', 'actions4g_genre',
            'catalog4g_albums', 'catalog4g_songs')),
    '1g': ('actions_1g.c', 'link_1g.ld', 0x316400, 'actions_1g',
           ('actions1g_artist', 'actions1g_composer', 'actions1g_album', 'actions1g_genre')),
}


def build(target='video'):
    source, script, ADDRESS, _, SYMBOLS = TARGETS[target]
    from elftools.elf.elffile import ELFFile
    import ziglang
    with tempfile.TemporaryDirectory() as tmp:
        obj, elf = os.path.join(tmp, 'actions.o'), os.path.join(tmp, 'actions.elf')
        subprocess.run(['clang', '--target=armv4t-none-eabi', '-mcpu=arm7tdmi', '-marm', '-O2',
                        '-ffreestanding', '-fno-builtin', '-fno-unwind-tables', '-fno-asynchronous-unwind-tables',
                        '-fno-ident', '-Wall', '-Wextra', '-Werror', '-c', os.path.join(SRC, source), '-o', obj],
                       check=True)
        zig = os.path.join(os.path.dirname(ziglang.__file__), 'zig')
        subprocess.run([zig, 'ld.lld', '-m', 'armelf', '-T', os.path.join(SRC, script), '--build-id=none',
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
    ok = True
    for target, (_, _, _, name, _) in TARGETS.items():
        code, meta = build(target)
        bin_path, json_path = os.path.join(SRC, name + '.bin'), os.path.join(SRC, name + '.json')
        text = json.dumps(meta, indent=2) + '\n'
        if '--check' in sys.argv:
            same = (os.path.exists(bin_path) and open(bin_path, 'rb').read() == code
                    and open(json_path).read() == text)
            print(f'OK: the committed {name}.bin matches a fresh build' if same else f'DIFFERENT: {name}: rebuild and commit')
            ok = ok and same
            continue
        with open(bin_path, 'wb') as f:
            f.write(code)
        with open(json_path, 'w') as f:
            f.write(text)
        print(f'wrote {name}.bin ({len(code)} bytes) and {name}.json: ' +
              ', '.join(f'{k} 0x{v:x}' for k, v in meta['symbols'].items()))
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
