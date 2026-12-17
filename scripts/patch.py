#!/usr/bin/env python3
"""Build a patched iPod firmware image from a backup. Never touches the device.

Supported (--model, default 4g):
  4g     iPod 4th gen click wheel (iPod Q21), firmware 3.1.1
  5g     iPod Video 5th gen, the build in the user's backup          (--5g is short for --model 5g)
  55g    iPod Video 5.5th gen: the same osos and aupd as 5g, laid out in 2048-byte sectors (160 MiB partition)
  nano   iPod nano 1st gen, the build in the user's backup (osos 0x54EF30 bytes; 64 MiB like the 5g)
  photo  iPod photo / iPod color (iPod P98), firmware 1.2.1 (4.2.1)  (--photo is short for --model photo)

Usage:
  python3 scripts/patch.py --check                      # inspect firmware/ipod_fw_backup.bin, change nothing
  python3 scripts/patch.py --labels --composers         # -> firmware/ipod_fw_patched.bin
  python3 scripts/patch.py --5g --check                 # inspect firmware/ipod5g_fw_backup.bin
  python3 scripts/patch.py --5g --labels --composers    # -> firmware/ipod5g_fw_patched.bin
  python3 scripts/patch.py --photo --check              # inspect firmware/ipodphoto_fw_backup.bin
  python3 scripts/patch.py --labels -i IN.bin -o OUT.bin
  python3 scripts/patch.py --photo --labels --plan --json  # what would change, as JSON; writes nothing
  python3 scripts/patch.py --photo --exact --labels     # labels on, every other patch removed
  python3 scripts/patch.py --photo --exact              # remove all patches (back to the original bytes)

  python3 scripts/patch.py --find "Composers"           # read-only string search (for new renames)

Patches:
  --labels     rename the English "Genres" menu labels to "Labels" (5 strings)
  --composers  after picking a genre/label, show Composers instead of Artists (1 byte)
  --producers  rename the English "Composers" menu labels to "Producers" (5 strings)
  --mixes [NAME]  iPod 4G and iPod Video: rename the English "Podcasts" menus to NAME (default "Mixes"; at most 8
               characters; 4 strings, "Video Podcasts" stays)
  --volume     remove the built-in (European) volume limit (2 bytes)
  --clicker    iPod Video: Settings > Clicker also offers Speaker and Headphones (9 instructions)
  --npmenu [ROWS]  iPod Video: hold Center on Now Playing: Browse Album / Artist / Composer / Label, Shuffle, Repeat,
               Sleep Timer, On-The-Go (in the extension: osos 256 KiB longer, the images after it moved);
               ROWS chooses the rows, e.g. album,composer,shuffle,repeat,sleep,otg
  --dnd FILE   iPod photo and iPod Video: your own "Do not disconnect" picture (100x100 BMP; "keep" = keep the current one)
  --logo       iPod photo and iPod Video: the boot Apple logo upside down (in the encrypted aupd image)
  --logo-image FILE   iPod photo and iPod Video: your own boot logo (photo 78x100, Video 62x78 BMP;
                      "keep" = keep the current one, "mirror" = Apple's logo mirrored left-right)

--exact: build exactly the selection. Patches that are named are applied; patches that are not named
are put back to their original bytes (removed) if the input has them. Without --exact a build only
adds patches and leaves the others as they are in the input.

Safety: the input must be a full firmware partition of the selected model whose osos image has the
exact expected size and a valid checksum, and every patched location must contain exactly the
expected original bytes (or already the patched bytes). Otherwise the script stops without writing.
"""
import argparse, hashlib, json, os, re, struct, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # (the app runs python -I)
import extension                # noqa: E402  (the iPod Video's extension: scripts/extension.py)

ENTRY = 0x4200                  # first image-directory entry (format v3: dir_off 0x4000 + 0x200)
CHK_OFF = ENTRY + 28            # osos checksum field (partition offset 0x421C)

# The iPod Video's Music menu (Menu resource 0x5F78, osos 0x4AF348): a count (10), then 10 rows of 40 bytes,
# each with its own label, command and visibility condition, so any order of them works. Apple's order:
MUSIC_ROWS = ('playlists', 'artists', 'albums', 'compilations', 'songs', 'podcasts', 'radio', 'genres',
              'composers', 'audiobooks')
_MUSIC_MENU = bytes.fromhex(
    '2400000024000000b23e0000b2400000000000000000000083ff08030000017a83ff000000000000'    # Playlists (4140)
    '2400000024000000b23e0000a2410000000000000000000082ff09030000017a82ff000000000000'    # Artists (4200)
    '2400000024000000b23e00005a410000000000000000000081ff0a030000017a81ff000000000000'    # Albums (4182)
    '2400000024000000b23e00005e41000000000000000000007a5f0b030000017a7a5f000000000000'    # Compilations (4183)
    '2400000024000000b23e000006410000000000000000000080ff0c030000017a80ff000000000000'    # Songs (4161)
    '2400000024000000b23e00007a4100000000000000000000075a0d030000017a075a000000000000'    # Podcasts (4190)
    '2400000024000000b23e00001a4c0000000000000000000011580e030000017a1158000000000000'    # Radio (4870)
    '2400000024000000b23e0000be41000000000000000000007fff0f030000017a7fff000000000000'    # Genres (4207)
    '2400000024000000b23e00003641000000000000000000007eff10030000017a7eff000000000000'    # Composers (4173)
    '2400000020000000b23e0000e24000000000000000000000406400000000017a4064000000000000'    # Audiobooks (4152)
)


# The main menu (Menu 0x5E1E, osos 0x4AEC5C: 31 rows) holds the same categories for Settings > Main
# Menu: Music, Photos, Videos, then these nine rows (osos 0x4AECD8), then Extras, Speakers and Radio.
# Each is shown or hidden by its own string id (scripts 3995/3993: the setting for that id, then the
# renderer finds the row by id), not by position, so they too can be rearranged. They follow the
# Music order; Radio keeps Apple's place, after Speakers.
MAIN_ROWS = ('playlists', 'artists', 'albums', 'compilations', 'songs', 'podcasts', 'genres', 'composers',
             'audiobooks')
_MAIN_MENU = bytes.fromhex(
    '2400000026000000ae3e0000b24000000000000002000000965f0b03cc5e0800965f000000000000'    # Playlists (4140)
    '2400000026000000ae3e00009e41000000000000020000007c5f0c03cc5e08007c5f000000000000'    # Artists (4199)
    '2400000026000000ae3e00004a4100000000000002000000805f0d03cc5e0800805f000000000000'    # Albums (4178)
    '2400000026000000ae3e00004e4100000000000002000000815f0e03cc5e0800815f000000000000'    # Compilations (4179)
    '2400000026000000ae3e00000641000000000000020000007d5f0f03cc5e08007d5f000000000000'    # Songs (4161)
    '2400000026000000ae3e00007641000000000000020000009f5f1003cc5e08009f5f000000000000'    # Podcasts (4189)
    '2400000022000000ae3e0000ba4100000000000002000000825f0000cc5e0800825f000000000000'    # Genres (4206)
    '2400000022000000ae3e00002e4100000000000002000000835f0000cc5e0800835f000000000000'    # Composers (4171)
    '2400000022000000ae3e0000e24000000000000002000000975f0000cc5e0800975f000000000000'    # Audiobooks (4152)
)


# Settings > Main Menu (Menu 0x6018, osos 0x4AF804: 28 rows), the switches for the main menu: after
# Music, all ten music items (osos 0x4AF82C, Apple's order differs: Audiobooks before Genres, Radio
# last), then Search. Each row toggles the setting of its own string id (command 4320 reads the
# selected row's property), so they too follow the Music order (all ten, Radio included).
SETTINGS_ROWS = ('playlists', 'artists', 'albums', 'compilations', 'songs', 'podcasts', 'audiobooks', 'genres',
                 'composers', 'radio')
_SETTINGS_MENU = bytes.fromhex(
    '2400000026000000b23e00008243000000000000000000005fff0903965f00605fff000000000000'    # Playlists
    '2400000026000000b23e00008243000000000000000000005eff0a037c5f00605eff000000000000'    # Artists
    '2400000026000000b23e00008243000000000000000000005dff0b03805f00605dff000000000000'    # Albums
    '2400000026000000b23e00008243000000000000000000005cff0c03815f00605cff000000000000'    # Compilations
    '2400000026000000b23e00008243000000000000000000005bff0d037d5f00605bff000000000000'    # Songs
    '2400000026000000b23e00008243000000000000000000005aff0e039f5f00605aff000000000000'    # Podcasts
    '2400000026000000b23e000082430000000000000000000059ff0f03975f006059ff000000000000'    # Audiobooks
    '2400000026000000b23e000082430000000000000000000058ff1003825f006058ff000000000000'    # Genres
    '2400000022000000b23e000082430000000000000000000057ff0000835f006057ff000000000000'    # Composers
    '2400000022000000b23e000082430000000000000000000056ff0000985f006056ff000000000000'    # Radio
)


def rows_in_order(apple, names, order, row=40):
    """Apple's rows (`apple`, one per name in `names`) in `order` (names not in `names` left out)."""
    return b''.join(apple[names.index(x) * row:(names.index(x) + 1) * row] for x in order if x in names)


def music_menu(names):
    """The Music menu's rows in this order (MUSIC_ROWS names; all ten)."""
    rows = {n: _MUSIC_MENU[40 * i:40 * (i + 1)] for i, n in enumerate(MUSIC_ROWS)}
    return b''.join(rows[n] for n in names)



# The iPod 4G 3.1.1 (docs/REVERSE_ENGINEERING.md, "Music menu order on the 4G"): its Music menu (Menu 0x25EE,
# partition 0x1B609C: a u32 count, then 8 rows of 40 bytes) has no Compilations or Radio. The main menu's
# music rows (Menu 0x2512 rows 1-8, partition 0x1B5AA0) and Settings > Main Menu's (Menu 0x278F rows 1-8,
# partition 0x1B64BC) list the same eight in the same order; the main menu shows or hides each by its
# string id (scripts 1878/1876: the setting for that id, then the renderer finds the row by id), and each
# Settings row toggles the setting of its own id, so both can follow any order, as on the Video.
MUSIC_ROWS_4G = ('playlists', 'artists', 'albums', 'songs', 'podcasts', 'genres', 'composers', 'audiobooks')
_MUSIC_MENU_4G = bytes.fromhex(
    '2400000024000000921d00001a20000000000000a6ff07030000000001500000a6ff000000000000'    # Playlists (2054)
    '2400000024000000921d0000ea20000000000000a5ff08030000000001500000a5ff000000000000'    # Artists (2106)
    '2400000024000000921d0000ae20000000000000a4ff09030000000001500000a4ff000000000000'    # Albums (2091)
    '2400000024000000921d00006620000000000000a3ff0a030000000001500000a3ff000000000000'    # Songs (2073)
    '2400000024000000921d0000c620000000000000a2ff0b030000000001500000a2ff000000000000'    # Podcasts (2097)
    '2400000024000000921d00000621000000000000a1ff0c030000000001500000a1ff000000000000'    # Genres (2113)
    '2400000024000000921d00009220000000000000a0ff0d030000000001500000a0ff000000000000'    # Composers (2084)
    '2400000024000000921d00004a200000000000009fff0e0300000000015000009fff000000000000'    # Audiobooks (2066)
)
_MAIN_MENU_4G = bytes.fromhex(
    '24000000260000008e1d00001a2000000000000005260803ae250000080000000526000000000000'    # Playlists
    '24000000260000008e1d0000e620000000000000f1250903ae25000008000000f125000000000000'    # Artists
    '24000000260000008e1d0000a620000000000000f5250a03ae25000008000000f525000000000000'    # Albums
    '24000000260000008e1d00006620000000000000f2250b03ae25000008000000f225000000000000'    # Songs
    '24000000260000008e1d0000c2200000000000000c260c03ae250000080000000c26000000000000'    # Podcasts
    '24000000260000008e1d00000221000000000000f6250d03ae25000008000000f625000000000000'    # Genres
    '24000000260000008e1d00008a20000000000000f7250e03ae25000008000000f725000000000000'    # Composers
    '24000000260000008e1d00004a2000000000000006260f03ae250000080000000626000000000000'    # Audiobooks
)
_SETTINGS_MENU_4G = bytes.fromhex(
    '2400000026000000921d0000ae210000000000007cff080305260000802700007cff000000000000'    # Playlists
    '2400000026000000921d0000ae210000000000007bff0903f1250000802700007bff000000000000'    # Artists
    '2400000026000000921d0000ae210000000000007aff0a03f5250000802700007aff000000000000'    # Albums
    '2400000026000000921d0000ae2100000000000079ff0b03f22500008027000079ff000000000000'    # Songs
    '2400000026000000921d0000ae2100000000000078ff0c030c2600008027000078ff000000000000'    # Podcasts
    '2400000026000000921d0000ae2100000000000077ff0d03f62500008027000077ff000000000000'    # Genres
    '2400000026000000921d0000ae2100000000000076ff0e03f72500008027000076ff000000000000'    # Composers
    '2400000026000000921d0000ae2100000000000075ff0f03062600008027000075ff000000000000'    # Audiobooks
)
_SWAPPED_4G = ('playlists', 'composers', 'albums', 'songs', 'podcasts', 'genres', 'artists', 'audiobooks')

# The iPod 1G 1.5 (the same scheme as the 4G's, docs/REVERSE_ENGINEERING.md "iPod 1G"): its Music menu (Menu
# 0x25A6, partition 0x2C57D4: a u32 count, then 7 rows) has no Podcasts, Compilations or Radio; the main
# menu's music rows (Menu 0x2512 rows 1-7, partition 0x2C5438) and Settings > Main Menu's (Menu 0x2791 rows
# 1-7, partition 0x2C5C48) follow, as on the 4G (each toggles / is shown by its own string id).
MUSIC_ROWS_1G = ('playlists', 'artists', 'albums', 'songs', 'genres', 'composers', 'audiobooks')
_MUSIC_MENU_1G = bytes.fromhex(
    '240000002400000016130000d614000000000000d4ff070300000000813b0000d4ff000000000000'    # Playlists
    '2400000024000000161300004a15000000000000d3ff080300000000813b0000d3ff000000000000'    # Artists
    '2400000024000000161300003615000000000000d2ff090300000000813b0000d2ff000000000000'    # Albums
    '2400000024000000161300000215000000000000d1ff0a0300000000813b0000d1ff000000000000'    # Songs
    '2400000024000000161300006215000000000000d0ff0b0300000000813b0000d0ff000000000000'    # Genres
    '2400000024000000161300001e15000000000000cfff0c0300000000813b0000cfff000000000000'    # Composers
    '240000002400000016130000e614000000000000ceff0d0300000000813b0000ceff000000000000'    # Audiobooks
)
_MAIN_MENU_1G = bytes.fromhex(
    '240000002600000012130000d614000000000000b62508037725000008000000b625000000000000'    # Playlists
    '2400000026000000121300004615000000000000a82509037725000008000000a825000000000000'    # Artists
    '2400000026000000121300002e15000000000000ab250a037725000008000000ab25000000000000'    # Albums
    '2400000026000000121300000215000000000000a9250b037725000008000000a925000000000000'    # Songs
    '2400000026000000121300005e15000000000000ac250c037725000008000000ac25000000000000'    # Genres
    '2400000026000000121300001615000000000000ad250d037725000008000000ad25000000000000'    # Composers
    '240000002600000012130000e614000000000000b7250e037725000008000000b725000000000000'    # Audiobooks
)
_SETTINGS_MENU_1G = bytes.fromhex(
    '240000002600000016130000f215000000000000aaff0803b625000080270000aaff000000000000'    # Playlists
    '240000002600000016130000f215000000000000a9ff0903a825000080270000a9ff000000000000'    # Artists
    '240000002600000016130000f215000000000000a8ff0a03ab25000080270000a8ff000000000000'    # Albums
    '240000002600000016130000f215000000000000a7ff0b03a925000080270000a7ff000000000000'    # Songs
    '240000002600000016130000f215000000000000a6ff0c03ac25000080270000a6ff000000000000'    # Genres
    '240000002600000016130000f215000000000000a5ff0d03ad25000080270000a5ff000000000000'    # Composers
    '240000002600000016130000f215000000000000a4ff0e03b725000080270000a4ff000000000000'    # Audiobooks
)
_SWAPPED_1G = ('playlists', 'composers', 'albums', 'songs', 'genres', 'artists', 'audiobooks')

MODELS = {
    '4g': {
        'name': 'iPod 4G firmware 3.1.1',
        'part_size': 33554432,
        'osos_len': 0x356F14,
        'input': 'ipod_fw_backup.bin',
        'output': 'ipod_fw_patched.bin',
        # Can hold the extension too (scripts/extension.py, profile 4g): its layout test and the Now Playing
        # menu with Apple's own rows (Shuffle, Repeat, Sleep Timer; nowplaying.changes_4g).
        'extension': True,
        'extension_features': ('exp-layout', 'npmenu', 'catalog', 'releases'),
        'patches': {
            'musicorder': {
                # As the Video's (below): the Music menu's 8 rows rearranged in place, the hidden ones after
                # the shown ones and its count (Apple's 8) how many the iPod shows; the main menu's and
                # Settings > Main Menu's music rows follow. Without a list: Composers where Artists is.
                'desc': 'The Music menu in your own order, with the rows you hide left out (rearranged in place)',
                'permute': {'names': MUSIC_ROWS_4G, 'row': 40, 'apple': _MUSIC_MENU_4G,
                            'also': [{'offset': 0x1B5AA0, 'names': MUSIC_ROWS_4G, 'apple': _MAIN_MENU_4G},
                                     {'offset': 0x1B64BC, 'names': MUSIC_ROWS_4G, 'apple': _SETTINGS_MENU_4G}]},
                'edits': [(0x1B60A0, _MUSIC_MENU_4G, rows_in_order(_MUSIC_MENU_4G, MUSIC_ROWS_4G, _SWAPPED_4G)),
                          (0x1B5AA0, _MAIN_MENU_4G, rows_in_order(_MAIN_MENU_4G, MUSIC_ROWS_4G, _SWAPPED_4G)),
                          (0x1B64BC, _SETTINGS_MENU_4G, rows_in_order(_SETTINGS_MENU_4G, MUSIC_ROWS_4G, _SWAPPED_4G)),
                          (0x1B609C, struct.pack('<I', 8), struct.pack('<I', 8))],     # its row count: all shown
                # the Music menu: the menu before it (ends 0xFF59, 0) and the one after (2 rows); the main
                # menu: its count (23) and Music row before the music rows, Extras after them; Settings >
                # Main Menu: its count (21) and Music row before, Extras after
                'context': [(0x1B6094, bytes.fromhex('59ff0000' '00000000'),
                             0x1B61E0, bytes.fromhex('02000000' '24000000')),
                            (0x1B5A74, bytes.fromhex('17000000' '24000000260000008e1d00005e20000000000000f3250703ae25000008000000f325000000000000'),
                             0x1B5BE0, bytes.fromhex('24000000220000008e1d0000c61e00000000000004260000ae250000080000000426000000000000')),
                            (0x1B6490, bytes.fromhex('15000000' '2400000026000000921d0000ae210000000000007dff0703f3250000802700007dff000000000000'),
                             0x1B65FC, bytes.fromhex('2400000022000000921d0000ae2100000000000074ff0000042600008027000074ff000000000000'))],
            },
            'title': {
                # The main menu's title "iPod" (in the list Main Menu, About, Legal, iPod): your own text,
                # at most 7 characters (the slot is 8 bytes; one NUL stays as the end).
                'desc': 'English main menu title "iPod" -> your own (1 string, up to 7 characters)',
                'rename': {'old': b'iPod\x00\x00\x00\x00', 'max': 7},
                'edits': [(0x1B9CC0, b'iPod\x00\x00\x00\x00', b'Music\x00\x00\x00')],
                'context': [(0x1B9CB0, b'About\x00\x00\x00Legal\x00\x00\x00', 0x1B9CC8, b'Cancel\x00\x00')],
            },
            'labels': {
                'desc': 'English "Genres" -> "Labels" (5 menu strings)',
                'edits': [(o, b'Genres', b'Labels') for o in (0x1B7C3C, 0x1B8248, 0x1B95F2, 0x1B9788, 0x1B9B4C)],
                'context': [],
            },
            'composers': {
                'desc': 'Genre/Label list opens Composers instead of Artists (script func #268: name 0x83B -> 0x823)',
                'edits': [(0x1BF558, b'\x3b', b'\x23')],
                # bytes around the edit that must match exactly
                'context': [(0x1BF552, bytes.fromhex('3a000202' '3b08'), 0x1BF559, bytes.fromhex('39540000' '3a0001' '0243'))],
            },
            'albums': {
                # Picking a label opens its albums: #268's last NAME (0x83B, open Artists) -> 0x82A (#243, open
                # Albums), as the composer "item picked" handler #239 does after selecting a composer. The 4G
                # filters a list by the last selection, so the label's albums are listed. Replaces --composers.
                'desc': 'Genre/Label list opens the label\'s albums (script func #268: name 0x83B -> 0x82A)',
                'replaces': ['composers'],
                'edits': [(0x1BF558, b'\x3b', b'\x2a')],
                'context': [(0x1BF552, bytes.fromhex('3a000202' '3b08'), 0x1BF559, bytes.fromhex('39540000' '3a0001' '0243'))],
            },
            'producers': {
                'desc': 'English "Composers" -> "Producers" (5 menu strings)',
                'edits': [(o, b'Composers', b'Producers') for o in (0x1B7C44, 0x1B822C, 0x1B95E6, 0x1B977C, 0x1B9B70)],
                'context': [],
            },
            'mixes': {
                # The English "Podcasts" strings: settings list, menu lists and the Music menu (the same
                # four places as on the iPod Video). NUL-terminated in padded slots of 9 or 11 bytes.
                'desc': 'English "Podcasts" -> your own name (4 menu strings)',
                'rename': {'old': b'Podcasts', 'default': 'Mixes'},
                'edits': [(o, b'Podcasts', b'Mixes\x00\x00\x00') for o in (0x1B7D10, 0x1B95FE, 0x1B9790, 0x1B9B5C)],
                'context': [],
            },
            'volume': {
                # Volume-cap check at osos 0x799E8 (1 caller, which sets the max volume: capped 216, else 256):
                #   ldr r0,=0x1039DA34; ldr r0,[r0,#0x138]; and r0,r0,#1; mov pc,lr
                # 'and r0,r0,#1' (01 00 00 e2) -> 'and r0,r0,#0' (00 01 00 e2): never capped.
                'desc': 'No built-in volume limit (volume-cap check always answers "no")',
                'edits': [(0x7DFF0, b'\x01\x00', b'\x00\x01')],
                'context': [(0x7DFE8, bytes.fromhex('08009fe5' '380190e5'), 0x7DFF2, bytes.fromhex('00e2' '0ef0a0e1' '34da3910'))],
            },
        },
    },
    '5g': {
        'name': 'iPod Video 5G (osos 0x735A00 bytes)',
        'part_size': 67108864,
        'osos_len': 0x735A00,
        'input': 'ipod5g_fw_backup.bin',
        'aupd_flashed': 0x4258,         # aupd is the third directory entry (see the photo's note)
        'output': 'ipod5g_fw_patched.bin',
        # Can hold the extension (scripts/extension.py): osos 256 KiB longer, the images after it moved
        # down. Everything else in this file works on extension.strip() of the input.
        'extension': True,
        'patches': {
            'title': {
                # The main menu's title "iPod" (in the list Main Menu, About, Legal, iPod): your own text,
                # at most 7 characters (the slot is 8 bytes; one NUL stays as the end).
                'desc': 'English main menu title "iPod" -> your own (1 string, up to 7 characters)',
                'rename': {'old': b'iPod\x00\x00\x00\x00', 'max': 7},
                'edits': [(0x4B89E4, b'iPod\x00\x00\x00\x00', b'Music\x00\x00\x00')],
                'context': [(0x4B89D4, b'About\x00\x00\x00Legal\x00\x00\x00', 0x4B89EC, b'**PRE-RE')],
            },
            'labels': {
                'desc': 'English "Genres" -> "Labels" (5 menu strings)',
                'edits': [(o, b'Genres', b'Labels') for o in (0x4B5A04, 0x4B6760, 0x4B7FB6, 0x4B8158, 0x4B8818)],
                'context': [],
            },
            'composers': {
                'desc': 'Genre/Label list opens Composers instead of Artists (script func #248: name 0x1069 -> 0x104C)',
                'edits': [(0x4BEEFA, b'\x69', b'\x4c')],
                'context': [(0x4BEEF4, bytes.fromhex('3a000202' '3b10'), 0x4BEEFB, bytes.fromhex('39540000' '3a0001' '0243'))],
            },
            'albums': {
                # Picking a label opens its albums (no composer or artist list in between). Rewrites the
                # label "item picked" handler (script func #248, osos 0x4BA8C4, same length) to: fetch the
                # index (unchanged); library.0x108() (resets the selections, as Music > Albums does
                # first); library.selectGenre(index); openAlbums(0x6380, 0x63B0) (#219, the album opener,
                # with the title command the label path already used). Replaces --composers (same bytes).
                'desc': 'Genre/Label list opens the label\'s albums (script func #248 rewritten, same length)',
                'replaces': ['composers'],
                'edits': [(0x4BEEDC, bytes.fromhex('3b13a4350112395600003a0001023b0fb4395863805863b03a0002023b1069395400003a0001024305'),
                           bytes.fromhex('3b13a4350108393a0000023b13a4350112395600003a0001023b1054395863805863b03a0002024305'))],
                # #248's header and start, and the start of #249 after it
                'context': [(0x4BEEBA, bytes.fromhex('711001000100040042003b13933500c7393a0000570000515600003c00011307002a'),
                             0x4BEF05, bytes.fromhex('000000721001000200050070'))],
            },
            'producers': {
                'desc': 'English "Composers" -> "Producers" (5 menu strings)',
                'edits': [(o, b'Composers', b'Producers') for o in (0x4B5A0C, 0x4B6744, 0x4B7FA6, 0x4B814C, 0x4B884C)],
                'context': [],
            },
            'mixes': {
                # The English "Podcasts" strings (not "Video Podcasts"): main menu, Music menu, settings
                # lists. Each is NUL-terminated in a padded slot, so a shorter name ends with NULs.
                # A free name ('rename'): the user picks it (default "Mixes"), at most 8 characters.
                'desc': 'English "Podcasts" -> your own name (4 menu strings)',
                'rename': {'old': b'Podcasts', 'default': 'Mixes'},
                'edits': [(o, b'Podcasts', b'Mixes\x00\x00\x00') for o in (0x4B58B8, 0x4B5B04, 0x4B7FDA, 0x4B8828)],
                'context': [],
            },
            'catalog': {
                # A label's albums, and its songs under All, in catalog order. Two places pick the album
                # order (slot 6 = Finder's sort number 4); both get a piece of code in the image's tail
                # padding (osos 0x7358D0.., zeros after the 55AA55AA end marker; the firmware's variables
                # start at 0x10800000) that uses slot 0x24 instead when a label (genre) is selected (the
                # selected name's length at db+0x28) and the playlist has a sorted list there (sort number
                # 24, which Finder never writes; Clickwheel adds it, see scripts/catalog_list.py):
                # - the menu list builder (osos 0xD080C): 'mov r1,#6' at 0xD088C (album lists);
                # - the category -> slot switch (osos 0xA00D0; song lists such as Labels > label > All >
                #   All, and what plays from them): its first instruction, for category 3 (album). It keeps
                #   every register but r0 (a caller relies on r3) and calls 0x9BB98 for the playlist.
                # Albums and Artists > artist stay A-Z, and without the list nothing changes. Found
                # 2026-12-02 (docs/REVERSE_ENGINEERING.md); device-tested.
                'desc': 'Albums and songs under a label sorted by the catalog number in the album name (with the list Clickwheel adds)',
                'edits': [(0xD4E8C, bytes.fromhex('0610a0e3'), bytes.fromhex('0f9419eb')),     # mov r1,#6 -> bl 0x7358D0
                          (0x739ED0, bytes(32), bytes.fromhex('b812d5e1000051e354129d158c139115000051132410a0130610a0031eff2fe1')),
                          (0xA46D0, bytes.fromhex('340c90e5'), bytes.fromhex('06561aea')),     # ldr r0,[r0,#0xc34] -> b 0x7358F0
                          (0x739EF0, bytes(76), bytes.fromhex(
                              '0f502de9341c90e5030051e30b00001ab812d0e1000051e30800000aa198e5eb000050e30500000a8c0390e5000050e3'
                              '0200000a0f50bde82400a0e31eff2fe10f50bde8340c90e5e5a9e5ea'))],
                # the first version (album lists only): on an iPod it reads 'outdated', and Apply updates it
                'earlier': [[(0xD4E8C, bytes.fromhex('0610a0e3'), bytes.fromhex('0f9419eb')),
                             (0x739ED0, bytes(32), bytes.fromhex('b812d5e1000051e354129d158c139115000051132410a0130610a0031eff2fe1'))]],
                # the end marker before the padding, the album case of 0xD080C around its edit, the rest of
                # the 0xA00D0 switch, and the start of 0x9BB98 (current playlist)
                'context': [(0x739EC0, bytes.fromhex('55aa55aa'),
                             0xD4E64, bytes.fromhex('60029de5040050e31c00000a090000ca020150e3020050131f00001a600c95e5000050e3d201001a')),
                            (0xD4E90, bytes.fromhex('48379fe53c108de52e0000ea'),
                             0xD5074, bytes.fromhex('54029de53c109de50060a0e3010180e0940490e5000050e3')),
                            (0xA46D4, bytes.fromhex('090050e300f18f90190000ea080000ea170000ea080000ea090000ea0a0000ea0b0000ea0c0000ea0d0000ea100000ea0d0000ea0900a0e31eff2fe11800a0e31eff2fe10600a0e31eff2fe10500a0e31eff2fe10100a0e31eff2fe12400a0e31eff2fe12800a0e31eff2fe12a00a0e31eff2fe10700a0e31eff2fe1'),
                             0xA0198, bytes.fromhex('0020a0e104e02de5310000eb081092e5000051e30200001ae40c90e5000050e304f09d140100a0e104f09de4'))],
            },
            'logo': {
                # The 62x78 RGB565 boot logo (iPodWizard index 417) in the aupd image, which is RC4-encrypted
                # with a key hidden in its security block (aupd_rc4_key). The pixels follow a 28-byte 'LoGo'
                # header (until 2026-11-27 patch.py read them 4 bytes early, which shifted pictures 2 pixels). The aupd checksum (directory field 0x426C) is the byte sum of the decrypted aupd.
                'desc': 'Boot Apple logo (62x78, in aupd): upside down, or your own BMP',
                'cipher': {'image': 'aupd', 'offset': 0xCF9E08, 'height': 78, 'width': 62, 'row_bytes': 124,
                           'rc4': True,
                           # 'LoGo' tag (byte-reversed), 0, height 78, width 62, row bytes 124, 52, 0, length 9672, 0
                           'header': bytes.fromhex('6f476f4c00000000' '4e003e00' '7c003400' '00000000' 'c8250000' '00000000'),
                           'stock_sha256': 'bc6955e6d2ac92827ef2c89c1dcc7e308a0dfce0eb2abef7cecc05b438e1dfb7',
                           # originals/5g-logo.bin saved with the old, 4-byte-early layout: still accepted
                           'legacy_stock_sha256': '2ed2994e187f559927c6c33d8a6b8bb919e3e1517b5ff22de89899f7b1fda6e7',
                           # iPodWizard's flip (a 24-bit colour round trip shifts some pixels by 1 step): counts as
                           # 'applied'; XOR with this delta (pixel offset 0x58 onward) gives Apple's logo back
                           'wizard_flip': {'sha256': 'a3c19a0de2f70aad69ef3912b2c64832b5fdddfdb18d6f5ad6417db25cd464eb',
                                           'delta': '5g_logo.xor', 'delta_offset': 0x54, 'delta_length': 9552,
                                           'delta_sha256': 'c1921e6edd619643d1cb900b1f248b0d036a0af7832b716f9c743b23a07a83f3'},
                           'checksum': 0x426C},
                'context': [],
            },
            'volume': {
                # The getter behind the built-in (European) volume cap, osos 0xA0348, 2 callers:
                #   ldr r0,=0x108710DC; ldr r0,[r0,#0x94]; and r0,r0,#1; bx lr
                # 'and r0,r0,#1' (01 00 00 e2) -> 'and r0,r0,#0' (00 01 00 e2, 0 rotated): never capped.
                'desc': 'No built-in volume limit (volume-cap check always answers "no")',
                'edits': [(0xA4950, b'\x01\x00', b'\x00\x01')],
                'context': [(0xA4948, bytes.fromhex('08009fe5' '940090e5'), 0xA4952, bytes.fromhex('00e2' '1eff2fe1' 'dc108710'))],
            },
            'musicorder': {
                # The Music menu (Menu 0x5F78, osos 0x4AF348: a u32 row count, then 10 rows of 40 bytes):
                # its rows rearranged in place (same size). Any order of Apple's own rows is 'applied';
                # without a list: Composers where Artists is. Hidden rows go after the shown ones and the
                # count says how many the iPod shows (2026-12-08; Apple's 10).
                'desc': 'The Music menu in your own order, with the rows you hide left out (rearranged in place)',
                # The main menu's music rows follow (the 'also' region: the same order without Radio).
                'permute': {'names': MUSIC_ROWS, 'row': 40, 'apple': _MUSIC_MENU,
                            'also': [{'offset': 0x4B32D8, 'names': MAIN_ROWS, 'apple': _MAIN_MENU},
                                     {'offset': 0x4B3E30, 'names': SETTINGS_ROWS, 'apple': _SETTINGS_MENU}]},
                'edits': [(0x4B394C, _MUSIC_MENU,
                           music_menu(('playlists', 'composers', 'albums', 'compilations', 'songs', 'podcasts', 'radio',
                                       'genres', 'artists', 'audiobooks'))),
                          (0x4B32D8, _MAIN_MENU,
                           rows_in_order(_MAIN_MENU, MAIN_ROWS, ('playlists', 'composers', 'albums', 'compilations',
                                                                 'songs', 'podcasts', 'genres', 'artists', 'audiobooks'))),
                          (0x4B3E30, _SETTINGS_MENU,
                           rows_in_order(_SETTINGS_MENU, SETTINGS_ROWS, ('playlists', 'composers', 'albums', 'compilations',
                                                                         'songs', 'podcasts', 'radio', 'genres', 'artists',
                                                                         'audiobooks'))),
                          (0x4B3948, struct.pack('<I', 10), struct.pack('<I', 10))],     # its row count: all shown
                # the menu before it (ends with 0x30FF, 0) and the menu after it (2 rows);
                # the main menu: its count (31), the Videos row before the music rows, Extras after them
                'context': [(0x4B3940, bytes.fromhex('30ff0000' '00000000'),
                             0x4B3ADC, bytes.fromhex('02000000' '24000000')),
                            (0x4B325C, bytes.fromhex('1f000000'),
                             0x4B32B0, bytes.fromhex('2400000026000000ae3e00003a4b00000000000002000000995f0a03cc5e0800995f000000000000')),
                            (0x4B3440, bytes.fromhex('2400000022000000ae3e0000ba3f0000'),
                             0x4B3440, b''),
                            # Settings > Main Menu: its count (28) and Music row before, Search after
                            (0x4B3E04, bytes.fromhex('1c000000' '2400000026000000b23e000082430000000000000000000060ff08037e5f006060ff000000000000'),
                             0x4B3FC0, bytes.fromhex('2400000022000000b23e00008243000000000000000000004c6000008b5f00604c60000000000000'))],
            },
            'clicker': {
                # Settings > Clicker: Apple's code has four choices (On, Off, Speaker, Headphones; byte
                # Settings+0x4a = 0..3) but the cycle wraps after Off, and the two hidden ones have their
                # outputs swapped. The click routine (osos 0xA69DC) reads flags at 0x1081D9C4: bit 0 alone =
                # the built-in speaker (0xCD430(85, 3000)), bit 1 alone = mixed into the audio (headphones),
                # both = both. 9 instructions, in 3 places (found by sd-zhang/ipod-enhanced, MIT; checked on
                # our 5.5G copy, whose osos is identical to the one they pinned):
                # - the setter (osos 0x192368..): cmp r1,#1 -> #3 (cycle through all four); Speaker (2)
                #   bic #1/orr #2 -> bic #2/orr #1; Headphones (3) bic #2/orr #1 -> bic #1/orr #2;
                # - the first refresh (osos 0x193804..): bit 0 only -> 2 (Speaker), bit 1 only -> 3;
                # - the live refresh (osos 0x193E3C..): flags 2 -> 3, flags 1 -> 2.
                # On and Off, the saved setting's format and Apple's video rule (On = speaker only while a
                # video plays) stay as they are.
                'desc': 'Settings > Clicker cycles On, Off, Speaker, Headphones (9 instructions)',
                'edits': [(0x196968, bytes.fromhex('010051e34a10c4e54a80c4c5da14d4e1000051e3030080030900000a010051e3'
                                                   '0300c0030600000a020051e30100c003020080030200000a030051e30200c00301008003'),
                           bytes.fromhex('030051e34a10c4e54a80c4c5da14d4e1000051e3030080030900000a010051e3'
                                         '0300c0030600000a020051e30200c003010080030200000a030051e30100c00302008003')),
                          (0x197E04, bytes.fromhex('0300a0e34a00c4e5070000ea020010e33720c4e50300000a0200a0e3'),
                           bytes.fromhex('0200a0e34a00c4e5070000ea020010e33720c4e50300000a0300a0e3')),
                          (0x19843C, bytes.fromhex('0200a0030200000a010055e30100a0130300a003'),
                           bytes.fromhex('0300a0030200000a010055e30100a0130200a003'))],
                'context': [(0x196944, bytes.fromhex('f010d5e1060051e1771081124a10c4150600001a4a10d4e5011081e2011ca0e1411ca0e1'),
                             0x1969AC, bytes.fromhex('982094e50010a0e10200a0e1')),
                            (0x197DE4, bytes.fromhex('010010e30110a0e30020a0e30600000a020010e33710c4e54a20c4150700001a'),
                             0x197E20, bytes.fromhex('4a00c4e53610c4e5010000ea4a10c4e5')),
                            (0x19842C, bytes.fromhex('030055e30000a0030500000a020055e3'),
                             0x198450, bytes.fromhex('da14d4e1000051e1'))],
            },
            'dnd': {
                # The "Do not disconnect" picture (iPodWizard index 372, ID 25561): 100x100 RGB565 in osos, with
                # the 5G's 28-byte picture header. Apple's pixels are identical to the iPod photo's.
                'desc': '"Do not disconnect" picture (100x100) replaced by your own BMP',
                'picture': {'header': 0x496918, 'layout': '5g', 'height': 100, 'width': 100, 'row_bytes': 200, 'bpp': 16,
                            'original_sha256': 'd988199fbbff1f087b1285f970ea577ce7feb082164e00725cae1b356cd844e3'},
                'context': [],
            },
        },
    },
    'photo': {
        'name': 'iPod photo / color firmware 1.2.1 (build 4.2.1)',
        'part_size': 33554432,
        'osos_len': 0x523514,
        # sha256 of the osos image in Apple's iPod_5.1.2.1 / iPod_11.1.2.1 updater (Firmware-11.4.2.1);
        # informational: the checks below are what decide.
        'stock_osos_sha256': '9321189b846a7317f4f575075696056e9a18c79644886a00055a402259c6fadc',
        'input': 'ipodphoto_fw_backup.bin',
        # aupd directory entry, u32 at +8: Apple's updater files ship 0; the iPod sets it to 1 once it has
        # flashed aupd into the boot ROM. A changed aupd only reaches the boot ROM (the boot logo) when
        # this is 0 again, so a build that changes aupd (or --reflash) resets it.
        'aupd_flashed': 0x4230,
        'output': 'ipodphoto_fw_patched.bin',
        'patches': {
            'title': {
                # The main menu's title "iPod" (in the list Main Menu, About, Legal, iPod): your own text,
                # at most 7 characters (the slot is 8 bytes; one NUL stays as the end).
                'desc': 'English main menu title "iPod" -> your own (1 string, up to 7 characters)',
                'rename': {'old': b'iPod\x00\x00\x00\x00', 'max': 7},
                'edits': [(0x273F04, b'iPod\x00\x00\x00\x00', b'Music\x00\x00\x00')],
                'context': [(0x273EF4, b'About\x00\x00\x00Legal\x00\x00\x00', 0x273F0C, b'Cancel\x00\x00')],
            },
            'labels': {
                'desc': 'English "Genres" -> "Labels" (5 menu strings)',
                'edits': [(o, b'Genres', b'Labels') for o in (0x27176C, 0x271D88, 0x2735E2, 0x2737C4, 0x273DA0)],
                'context': [],
            },
            'composers': {
                'desc': 'Genre/Label list opens Composers instead of Artists (script func #281: name 0x9EC -> 0x9D1)',
                'edits': [(0x27A088, b'\xec', b'\xd1')],
                # the whole genre "item picked" handler: selectGenre (prop 0xF0), UI command 0x331B, open list
                'context': [(0x27A06A, bytes.fromhex('3b0bb13500f0395600003a000102' '3b090d3958330058331b3a000202' '3b09'),
                             0x27A089, bytes.fromhex('39540000' '3a0001' '0243'))],
            },
            'albums': {
                # Picking a label opens its albums: #281's last NAME (0x9EC, open Artists) -> 0x9D9 (#254, open
                # Albums), as the composer handler does after selecting a composer (the photo filters by the
                # last selection, like the 4G). Replaces --composers.
                'desc': 'Genre/Label list opens the label\'s albums (script func #281: name 0x9EC -> 0x9D9)',
                'replaces': ['composers'],
                'edits': [(0x27A088, b'\xec', b'\xd9')],
                'context': [(0x27A06A, bytes.fromhex('3b0bb13500f0395600003a000102' '3b090d3958330058331b3a000202' '3b09'),
                             0x27A089, bytes.fromhex('39540000' '3a0001' '0243'))],
            },
            'producers': {
                'desc': 'English "Composers" -> "Producers" (5 menu strings)',
                'edits': [(o, b'Composers', b'Producers') for o in (0x271774, 0x271D6C, 0x2735D2, 0x2737B8, 0x273DD4)],
                'context': [],
            },
            'mixes': {
                # The English "Podcasts" strings: settings list, the Music menu and two menu lists (the
                # same four places as on the 4G). NUL-terminated in padded slots of 9 or 11 bytes.
                'desc': 'English "Podcasts" -> your own name (4 menu strings)',
                'rename': {'old': b'Podcasts', 'default': 'Mixes'},
                'edits': [(o, b'Podcasts', b'Mixes\x00\x00\x00') for o in (0x271848, 0x273606, 0x2737CC, 0x273DB0)],
                'context': [],
            },
            'volume': {
                # Volume-cap check at osos 0x83278 (1 caller, which sets the max volume: capped 216, else 256):
                #   ldr r0,=0x1053C3B4; ldr r0,[r0,#0x138]; and r0,r0,#1; mov pc,lr
                # 'and r0,r0,#1' (01 00 00 e2) -> 'and r0,r0,#0' (00 01 00 e2): never capped.
                'desc': 'No built-in volume limit (volume-cap check always answers "no")',
                'edits': [(0x87880, b'\x01\x00', b'\x00\x01')],
                'context': [(0x87878, bytes.fromhex('08009fe5' '380190e5'), 0x87882, bytes.fromhex('00e2' '0ef0a0e1' 'b4c35310'))],
            },
            'dnd': {
                # The "Do not disconnect" picture (iPodWizard index 97, ID 13115): 100x100 RGB565 in osos,
                # replaced by the user's own BMP. Any content counts as 'applied'; 'original' is Apple's.
                'desc': '"Do not disconnect" picture (100x100) replaced by your own BMP',
                'picture': {'header': 0x247A08, 'height': 100, 'width': 100, 'row_bytes': 200, 'bpp': 16,
                            'original_sha256': 'd988199fbbff1f087b1285f970ea577ce7feb082164e00725cae1b356cd844e3'},
                'context': [],
            },
            'logo': {
                # The 78x100 RGB565 boot logo (iPodWizard index 179) lives in the encrypted aupd image. The
                # encryption is a position-based XOR stream; the key for the logo's 15,600 bytes was
                # recovered from three dumps (stock, iPodWizard-flipped, iPodWizard custom picture with
                # its BMP), and checked against all three. The aupd checksum (directory field 0x4244) is
                # the byte sum of the decrypted aupd, so it moves by the change in the pixel byte sum.
                'desc': 'Boot Apple logo (78x100, in aupd): upside down, or your own BMP',
                'cipher': {'image': 'aupd', 'offset': 0x5DDAB4, 'height': 100, 'width': 78, 'row_bytes': 156,
                           'key': 'photo_logo.key',
                           'key_sha256': '1fa3e45fb36e0f2e7b1c34b2d4997592912bcacc46623f5251c68e4e4f7111da',
                           'stock_sha256': '5153e22e0eb08008e9523a188aa1c57b70f0693c175e7caef4afe7dd19eb65c4',
                           # the rest of aupd (logo bytes zeroed) must be exactly this, or the key doesn't apply
                           'rest_sha256': '6e16120827071e7746286bd2794affeb955188ce973abe843a1b434881f5652b',
                           'checksum': 0x4244},
                'context': [],
            },
        },
    },
}

def _tracks(plain, indented, indent):
    """Songs -> Tracks: English "Songs" strings (the menus, Shuffle Songs, All Songs, About, Shuffle's choice)
    in slots with room for "Tracks" (each "Songs" + 2 NULs), and Settings > Main Menu's indented one, whose
    slot is full: its indent gets shorter (the iPod Video, photo and nano: a no-break space instead of the em
    space before the word joiner; the 4G and 1G: an ordinary space instead of the no-break space)."""
    edits = [(o, b'Songs\x00\x00', b'Tracks\x00') for o in plain]
    if indent == 'em':
        edits += [(o, b'\xe2\x80\x83\xe2\x81\xa0Songs\x00', b'\xc2\xa0\xe2\x81\xa0Tracks\x00') for o in indented]
    else:
        edits += [(o, b'\xc2\xa0Songs\x00', b' Tracks\x00') for o in indented]
    return {'desc': 'English "Songs" -> "Tracks" (menu strings, Shuffle Songs, All Songs)', 'edits': edits, 'context': []}


MODELS['4g']['patches']['tracks'] = _tracks(
    (0x1B7C24, 0x1B7D08, 0x1B7D40, 0x1B8254, 0x1B9340, 0x1B9574, 0x1B979C, 0x1B9B7C), (0x1B9608,), 'nbsp')
MODELS['photo']['patches']['tracks'] = _tracks(
    (0x271744, 0x271840, 0x271880, 0x271D94, 0x273208, 0x273548, 0x2737D8, 0x273DE0), (0x273610,), 'em')
# the iPod Video 5G (the 5.5G's: _shifted): also the column title " Songs " (as " Albums ")
MODELS['5g']['patches']['tracks'] = _tracks(
    (0x4B59DC, 0x4B5AFC, 0x4B5BBC, 0x4B676C, 0x4B7930, 0x4B7EE4, 0x4B8160, 0x4B8858), (0x4B7FE4,), 'em')
MODELS['5g']['patches']['tracks']['edits'].append((0x4B701C, b' Songs \x00', b' Tracks\x00'))


def _shifted(base, name, part_size, osos_len, files, osos_delta, aupd_delta):
    """A model whose osos and aupd hold exactly the same bytes as `base`'s, at other partition offsets
    (the image directory itself, with the checksum fields and the aupd flag, stays at 0x4200)."""
    import copy
    m = copy.deepcopy(base)
    m.update({'name': name, 'part_size': part_size, 'osos_len': osos_len, 'input': files[0], 'output': files[1]})
    for p in m['patches'].values():
        if 'edits' in p:
            p['edits'] = [(o + osos_delta, old, new) for o, old, new in p['edits']]
        p['context'] = [(a + osos_delta, pre, b + osos_delta, post) for a, pre, b, post in p.get('context', [])]
        if 'earlier' in p:
            p['earlier'] = [[(o + osos_delta, old, new) for o, old, new in e] for e in p['earlier']]
        for x in p.get('permute', {}).get('also', []):
            x['offset'] += osos_delta
        if 'picture' in p:
            p['picture']['header'] += osos_delta
        if 'cipher' in p:
            x = p['cipher']
            x['offset'] += aupd_delta
            for k in ('wizard_flip', 'legacy_stock_sha256'):   # those exist only for the 5G user's own dumps
                x.pop(k, None)
    return m

# iPod Video 5.5G: the 160 MiB partition uses 2048-byte sectors, so every image starts one 2048-byte
# sector after its directory offset (0x200 on the others); osos (0x5000, not 0x4600) and aupd
# (0xC3C800, not 0xC3A400) hold byte-identical contents to the 5G's 1.3 build (checked on a 5.5G
# dump: osos identical to 5G stock, aupd decrypts to the 5G's plaintext with the same checksum).
MODELS['55g'] = _shifted(MODELS['5g'], 'iPod Video 5.5G (osos 0x735A00 bytes, 2048-byte sectors)',
                         167772160, 0x736000, ('ipod55g_fw_backup.bin', 'ipod55g_fw_patched.bin'),
                         0x5000 - 0x4600, 0xC3C800 - 0xC3A400)
MODELS['55g']['sector'] = 0x800

# iPod nano 1st gen (USB product 0x120A): same image format, script VM and aupd encryption as the 5G,
# its own osos build (0x54EF30 bytes, version 0xC009). Partition offsets (osos at 0x4600):
# - English strings: "Genres" and "Composers" five times each, in the same contexts as on the 5G.
# - Script function table at osos 0x32089C (809 entries, trailer u32 0x10E93, u32 0x30000 at 0x321540),
#   names 0xE93 + i. Genre "item picked" handler #244 (0xF87: select prop 0x104, UI cmd 0x63A7) ends
#   with openArtists 0xF7F (#236: builds 0x117, descriptor #237 setRoot(1)); openComposers is 0xF62
#   (#207: builds 0x118, descriptor #209 setRoot(2)). Composers patch: that NAME operand 7F -> 62.
# - Volume cap getter at osos 0x24C28, identical to the 5G's (object 0x10731DAC, field 0x94, bit 0),
#   2 callers; one does the 256/216 maximum-volume choice at osos 0x317D4.
# - Boot logo: aupd (RC4, key from its security block) holds the 5G's 'LoGo' picture with the same
#   pixels; pixels at partition 0x1593724. The "Do not disconnect" picture isn't identified (the nano's
#   own 100x100 picture is a check mark, its pictures use format 0x2565), so --dnd is not offered.
MODELS['nano'] = {
    'name': 'iPod nano 1st gen (osos 0x54EF30 bytes)',
    'part_size': 67108864,
    'osos_len': 0x54EF30,
    'input': 'ipodnano_fw_backup.bin',
    'output': 'ipodnano_fw_patched.bin',
    'aupd_flashed': 0x4258,
    'patches': {
        'title': {
            # The main menu's title "iPod" (in the list Main Menu, About, Legal, iPod): your own text,
            # at most 7 characters (the slot is 8 bytes; one NUL stays as the end).
            'desc': 'English main menu title "iPod" -> your own (1 string, up to 7 characters)',
            'rename': {'old': b'iPod\x00\x00\x00\x00', 'max': 7},
            'edits': [(0x324C00, b'iPod\x00\x00\x00\x00', b'Music\x00\x00\x00')],
            'context': [(0x324BF0, b'About\x00\x00\x00Legal\x00\x00\x00', 0x324C08, b'**PRE-RE')],
        },
        'labels': {
            'desc': 'English "Genres" -> "Labels" (5 menu strings)',
            'edits': [(o, b'Genres', b'Labels') for o in (0x3209D4, 0x3219A8, 0x324406, 0x3245C8, 0x324A34)],
            'context': [],
        },
        'composers': {
            'desc': 'Genre/Label list opens Composers instead of Artists (script func #244: name 0xF7F -> 0xF62)',
            'edits': [(0x32A7B8, b'\x7f', b'\x62')],
            'context': [(0x32A7B2, bytes.fromhex('3a000202' '3b0f'), 0x32A7B9, bytes.fromhex('39540000' '3a0001' '0243'))],
        },
        'producers': {
            'desc': 'English "Composers" -> "Producers" (5 menu strings)',
            'edits': [(o, b'Composers', b'Producers') for o in (0x3209DC, 0x32198C, 0x3243F6, 0x3245BC, 0x324A68)],
            'context': [],
        },
        'logo': {
            'desc': 'Boot Apple logo (62x78, in aupd): upside down, or your own BMP',
            'cipher': dict(MODELS['5g']['patches']['logo']['cipher'], offset=0x1593724),
            'context': [],
        },
        'volume': {
            'desc': 'No built-in volume limit (volume-cap check always answers "no")',
            'edits': [(0x29230, b'\x01\x00', b'\x00\x01')],
            'context': [(0x29228, bytes.fromhex('08009fe5' '940090e5'), 0x29232, bytes.fromhex('00e2' '1eff2fe1' 'ac1d7310'))],
        },
    },
}
for k in ('wizard_flip', 'legacy_stock_sha256'):        # those exist only for the 5G user's own dumps
    MODELS['nano']['patches']['logo']['cipher'].pop(k, None)

# iPod 1st generation (scroll wheel, FireWire), firmware 1.5: the same partition format with an older image
# directory (version 2): each image starts right at its directory offset (osos at 0x4400, not 0x4600), and the
# osos checksum is the byte sum from there. Its menus are English, French and Dutch; the patches change the English
# ones. Read and written on a Mac with FireWire
# (not Clickwheel's own; see docs/DEVELOPERS.md). Its 5 "Composers" strings: the menu, "All Composers" and
# three menu lists, all followed by NULs, so they're swapped at the same length.
MODELS['1g'] = {
    'name': 'iPod 1st generation (firmware 1.5, osos 0x315AA8 bytes)',
    'part_size': 33554432,
    'osos_len': 0x315AA8,
    'dir_version': 2,
    'input': 'ipod1g_fw_backup.bin',
    'output': 'ipod1g_fw_patched.bin',
    # Can hold the extension (scripts/extension.py, profile 1g): Settings > Clickwheel and the layout's test.
    'extension': True,
    'extension_features': ('exp-layout', 'npmenu', 'releases'),
    'patches': {
        'musicorder': {
            # as the 4G's: the Music menu's 7 rows rearranged in place (hidden ones after the shown ones, its
            # count how many show); the main menu's and Settings > Main Menu's music rows follow
            'desc': 'The Music menu in your own order, with the rows you hide left out (rearranged in place)',
            'permute': {'names': MUSIC_ROWS_1G, 'row': 40, 'apple': _MUSIC_MENU_1G,
                        'also': [{'offset': 0x2C5438, 'names': MUSIC_ROWS_1G, 'apple': _MAIN_MENU_1G},
                                 {'offset': 0x2C5C48, 'names': MUSIC_ROWS_1G, 'apple': _SETTINGS_MENU_1G}]},
            'edits': [(0x2C57D8, _MUSIC_MENU_1G, rows_in_order(_MUSIC_MENU_1G, MUSIC_ROWS_1G, _SWAPPED_1G)),
                      (0x2C5438, _MAIN_MENU_1G, rows_in_order(_MAIN_MENU_1G, MUSIC_ROWS_1G, _SWAPPED_1G)),
                      (0x2C5C48, _SETTINGS_MENU_1G, rows_in_order(_SETTINGS_MENU_1G, MUSIC_ROWS_1G, _SWAPPED_1G)),
                      (0x2C57D4, struct.pack('<I', 7), struct.pack('<I', 7))],
            # the Music menu: the menu before it (ends 0, 0) and the one after (0x10 rows); the main menu: its
            # count (19) and Music row, Extras after; Settings > Main Menu: its count (17) and Music row, Extras
            'context': [(0x2C57D0, bytes.fromhex('00000000'), 0x2C58F0, bytes.fromhex('10000000' '24000000')),
                        (0x2C540C, bytes.fromhex('13000000' '240000002600000012130000fa14000000000000aa2507037725000008000000aa25000000000000'),
                         0x2C5550, bytes.fromhex('240000002600000012130000fe13000000000000b5250f037725000008000000b525000000000000')),
                        (0x2C5C1C, bytes.fromhex('11000000' '240000002600000016130000f215000000000000abff0703aa25000080270000abff000000000000'),
                         0x2C5D60, bytes.fromhex('240000002600000016130000f215000000000000a3ff0f03b525000080270000a3ff000000000000'))],
        },
        'title': {
            # The main menu's title "iPod" (in the list Main Menu, About, Legal, iPod; the script table right
            # after its 8-byte slot): your own text, at most 7 characters, as on the 4G
            'desc': 'English main menu title "iPod" -> your own (1 string, up to 7 characters)',
            'rename': {'old': b'iPod\x00\x00\x00\x00', 'max': 7},
            'edits': [(0x2C8584, b'iPod\x00\x00\x00\x00', b'Music\x00\x00\x00')],
            'context': [(0x2C8574, b'About\x00\x00\x00Legal\x00\x00\x00', 0x2C858C, bytes.fromhex('27060000'))],
        },
        'composers': {
            # Picking a label opens its Composers: the label "item picked" script (1370, the 4G's #268) ends
            # with name 0x553 (open Artists, the 4G's 0x83B) -> 0x546 (open Composers, the 4G's 0x823)
            'desc': 'Genre/Label list opens Composers instead of Artists (script 1370: name 0x553 -> 0x546)',
            'edits': [(0x2CBFBE, b'\x53', b'\x46')],
            'context': [(0x2CBFB8, bytes.fromhex('3a0002023b05'), 0x2CBFBF, bytes.fromhex('395400003a00010243'))],
        },
        'albums': {
            # Picking a label opens its albums: -> 0x54C (open Albums, the 4G's 0x82A), as the artist and
            # composer "item picked" scripts (1365, 1353) do. Replaces --composers.
            'desc': 'Genre/Label list opens the label\'s albums (script 1370: name 0x553 -> 0x54C)',
            'replaces': ['composers'],
            'edits': [(0x2CBFBE, b'\x53', b'\x4c')],
            'context': [(0x2CBFB8, bytes.fromhex('3a0002023b05'), 0x2CBFBF, bytes.fromhex('395400003a00010243'))],
        },
        'audiobooks': {
            # The English "Audiobooks" menu and lists (4 strings; one list indents its items with a UTF-8
            # no-break space before the name, which stays) -> your own name, default Mixies.
            'desc': 'English "Audiobooks" -> your own name (4 menu strings, up to 10 characters)',
            'rename': {'old': b'Audiobooks'},
            'edits': [(o, b'Audiobooks', b'Mixies\x00\x00\x00\x00') for o in (0x2C6ED8, 0x2C81C2, 0x2C8364, 0x2C84BC)],
            'context': [],
        },
        'labels': {
            # the English ones only (the firmware also has French and Dutch menus, with "Genres" in French)
            'desc': 'English "Genres" -> "Labels" (5 menu strings)',
            'edits': [(o, b'Genres', b'Labels') for o in (0x2C6E68, 0x2C7108, 0x2C81DE, 0x2C837C, 0x2C8488)],
            'context': [],
        },
        'producers': {
            'desc': 'English "Composers" -> "Producers" (5 menu strings)',
            'edits': [(o, b'Composers', b'Producers') for o in (0x2C6E70, 0x2C70EC, 0x2C81D2, 0x2C8370, 0x2C84A0)],
            'context': [],
        },
    },
}

MODELS['nano']['patches']['tracks'] = _tracks(
    (0x3209AC, 0x320AAC, 0x320B5C, 0x3219B4, 0x323EFC, 0x324354, 0x3245D0, 0x324A74), (0x324434,), 'em')
MODELS['1g']['patches']['tracks'] = _tracks(
    (0x2C6E50, 0x2C6EEC, 0x2C6F00, 0x2C7114, 0x2C7E24, 0x2C8188, 0x2C8384, 0x2C84AC), (0x2C81E8,), 'nbsp')


def sector(buf):
    """Sector size of a firmware partition: 2048 bytes for the 5.5G's 160 MiB partition, else 512."""
    return next((m.get('sector', 0x200) for m in MODELS.values() if m['part_size'] == len(buf) and 'sector' in m), 0x200)

def image_gap(buf):
    """From an image's directory offset to its data: one sector on most iPods; nothing on the 1st/2nd
    generation (image directory version 2), whose images start right at their directory offset."""
    return 0 if struct.unpack_from('<H', buf, 0x10A)[0] == 2 else sector(buf)

JSON = False


def flip_rows(d, row_bytes, height):
    return b''.join(d[r * row_bytes:(r + 1) * row_bytes] for r in reversed(range(height)))

def mirror_rows(d, row_bytes, height, width):
    """Left-right mirror of 16-bit pixels (any row padding stays at the end of the row)."""
    out = bytearray(d)
    for r in range(height):
        o = r * row_bytes
        for c in range(width):
            out[o + 2 * c:o + 2 * c + 2] = d[o + 2 * (width - 1 - c):o + 2 * (width - c)]
    return bytes(out)

def patchdata(name, size, sha):
    try:
        d = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'patchdata', name), 'rb').read()
    except OSError:
        d = b''
    if len(d) != size or hashlib.sha256(d).hexdigest() != sha:
        fail(f'scripts/patchdata/{name} is missing or damaged')
    return d

def aupd_rc4_key(sec):
    """The 4-byte RC4 key hidden in an image's security block (the sector before its data: 512 bytes, or
    2048 on the 5.5G, where the sum runs over the whole 2048 bytes), or None when no marker is enabled.
    BadBlox's method (ipodlinux.org wiki "Flash Decryption")."""
    M = 0xFFFFFFFF
    offs = (0x5, 0x25, 0x6F, 0x69, 0x15, 0x4D, 0x40, 0x34)
    word = lambda p: struct.unpack_from('<I', sec, p)[0]
    def enabled(m):
        d = m ^ (m & 0xFF) * 0x01010101
        a, b, c = d >> 24, d >> 16 & 0xFF, d >> 8 & 0xFF
        return a != 0 and a < b < c and (a & 0xF) > (b & 0xF) > (c & 0xF) != 0
    for i in range(7):
        m = word(offs[i] * 4)
        if not enabled(m):
            continue
        key = m ^ word(offs[i + 1] * 4 + 8) ^ 0x54C3A298
        r1 = 0x6F
        for n in range(2, len(sec) // 4, 2):
            a, b = word(n * 4), word(n * 4 + 4)
            r1 = ((r1 ^ (a | b >> 16)) + ((a & 0xFFFF) | b)) & M
        return struct.pack('<I', key ^ r1)
    return None

def rc4(key, n):
    s = list(range(256))
    j = 0
    for i in range(256):
        j = (j + s[i] + key[i % len(key)]) & 255
        s[i], s[j] = s[j], s[i]
    out = bytearray(n)
    i = j = 0
    for k in range(n):
        i = (i + 1) & 255
        j = (j + s[i]) & 255
        s[i], s[j] = s[j], s[i]
        out[k] = s[(s[i] + s[j]) & 255]
    return bytes(out)

_rc4_cache = {}

def cipher_key(buf, x):
    """The keystream over a 'cipher' patch's pixels, or None when it can't be derived from this input."""
    n = x['height'] * x['row_bytes']
    if not x.get('rc4'):
        return patchdata(x['key'], n, x['key_sha256'])
    ks = image_stream(buf, x)
    rel = x['offset'] - {i['type']: i for i in images(buf)}[x['image']]['offset']
    return None if ks is None else ks[rel:rel + n]

def image_stream(buf, x):
    """RC4 keystream over the whole image a 'cipher' patch lives in (key from its security block)."""
    img = {i['type']: i for i in images(buf)}.get(x['image'])
    if not img:
        return None
    sec = bytes(buf[img['offset'] - sector(buf):img['offset']])     # the sector before the data
    key = aupd_rc4_key(sec)
    if key is None:
        return None
    if (key, img['length']) not in _rc4_cache:
        _rc4_cache[key, img['length']] = rc4(key, img['length'])
    return _rc4_cache[key, img['length']]

def cipher_plain(buf, x):
    """The decrypted picture of a 'cipher' patch, or None when the image around it isn't the expected one."""
    img = {i['type']: i for i in images(buf)}.get(x['image'])
    n = x['height'] * x['row_bytes']
    o = x['offset']
    if not img or not (img['offset'] <= o and o + n <= img['offset'] + img['length']):
        return None
    if not x.get('rc4'):
        rest = bytearray(buf[img['offset']:img['offset'] + img['length']])
        rest[o - img['offset']:o - img['offset'] + n] = bytes(n)
        if hashlib.sha256(rest).hexdigest() != x['rest_sha256']:
            return None
        return extension.xor_bytes(bytes(buf[o:o + n]), cipher_key(buf, x))
    # RC4: the key is right and aupd intact when the picture header decrypts as expected and the
    # decrypted image's byte sum equals the checksum in the directory
    ks = image_stream(buf, x)
    if ks is None:
        return None
    rel = o - img['offset']
    data = buf[img['offset']:img['offset'] + img['length']]
    h = x['header']
    if extension.xor_bytes(data[rel - len(h):rel], ks[rel - len(h):rel]) != h:
        return None
    plain = extension.xor_bytes(data, ks)
    if extension.byte_sum(plain) != struct.unpack_from('<I', buf, x['checksum'])[0]:
        return None
    return plain[rel:rel + n]

def wizard_unflip(plain, x):
    """Apple's picture from iPodWizard's flipped one (exact), or None when it isn't that one."""
    w = x.get('wizard_flip')
    if not w or hashlib.sha256(plain).hexdigest() != w['sha256']:
        return None
    d = patchdata(w['delta'], w['delta_length'], w['delta_sha256'])
    out = bytearray(plain)
    for i, v in enumerate(d):
        out[w['delta_offset'] + i] ^= v
    return bytes(out)

def cipher_state(buf, x):
    plain = cipher_plain(buf, x)
    if plain is None:
        return 'mismatch'
    if hashlib.sha256(plain).hexdigest() == x['stock_sha256']:
        return 'original'
    if hashlib.sha256(flip_rows(plain, x['row_bytes'], x['height'])).hexdigest() == x['stock_sha256'] \
            or wizard_unflip(plain, x) is not None:
        return 'applied'
    return 'custom'

# Apple's original pictures: a custom "Do not disconnect" picture or boot logo replaces Apple's in place,
# so Apple's is saved first, as <model>-<patch>.bin: on the iPod (.clickwheel/originals, kept up to date
# by scripts/originals.py at every Apply) and on the Mac (next to the firmware copy, --originals). A
# saved file counts only when its sha256 is Apple's: the same pictures on every iPod of a model.
# The dark mode's pictures (exp-darkbg, darkmode.INPLACE) are a set: 'pictures' {ID: Apple's sha256},
# saved as one file of records (u16 ID, u32 length, the picture), valid only when every one is Apple's.

def picture_patches(patches):
    """The patches that replace Apple's pictures."""
    return [n for n, p in patches.items() if 'picture' in p or 'cipher' in p or 'pictures' in p]

def original_sha256(p):
    return p['picture']['original_sha256'] if 'picture' in p else p['cipher']['stock_sha256']

def pack_pictures(pics):
    return b''.join(struct.pack('<HI', k, len(v)) + v for k, v in sorted(pics.items()))

def unpack_pictures(data, p, partial=False):
    """{ID: Apple's picture} from a record file when it holds every picture of the set p, each Apple's
    (by sha256; a damaged or unknown record is skipped), else None (partial: the ones it has)."""
    out, at = {}, 0
    while at + 6 <= len(data):
        k, n = struct.unpack_from('<HI', data, at)
        pic = data[at + 6:at + 6 + n]
        at += 6 + n
        if len(pic) == n and hashlib.sha256(pic).hexdigest() == p['pictures'].get(k):
            out[k] = pic
    return out if partial or set(out) == set(p['pictures']) else None

def set_originals(buf, p, folders, model, n):
    """{ID: Apple's picture} of a set patch, each from the firmware while it still has Apple's, else from
    a saved record file (also one of an earlier, smaller set); None unless every one is found."""
    out = {k: v for k, v in (picture_set(buf, p) or {}).items() if hashlib.sha256(v).hexdigest() == p['pictures'][k]}
    for d in folders:
        try:
            with open(original_file(d, model, n), 'rb') as f:
                saved = unpack_pictures(f.read(), p, partial=True)
        except OSError:
            continue
        out = {**saved, **out}
    return out if set(out) == set(p['pictures']) else None

def is_original(p, data):
    """data is Apple's picture (or for a set: a record file with all of Apple's)."""
    if 'pictures' in p:
        return unpack_pictures(data, p) is not None
    return hashlib.sha256(data).hexdigest() == original_sha256(p)

def picture_set(buf, p):
    """{ID: picture} of a set patch as this firmware (without the extension) has them, or None."""
    try:
        devoff, length = struct.unpack_from('<II', buf, ENTRY + 12)
        start = devoff + image_gap(buf)
        osos = memoryview(buf)[start:start + length]
        return {k: bytes(osos[o:o + s]) for k, (o, s) in extension.picture_rows(osos, list(p['pictures'])).items()}
    except (struct.error, extension.ExtensionError):
        return None

def original_file(folder, model, n):
    return os.path.join(folder, f'{model}-{n}.bin')

def apple_picture(buf, p):
    """Apple's pixels of a picture patch from this firmware (the partition without the extension) when
    it still has them: as Apple's, or for the boot logo flipped (by Clickwheel or iPodWizard). Else None.
    For a set: the record file, when every picture is still Apple's."""
    if 'pictures' in p:
        pics = picture_set(buf, p)
        data = None if pics is None else pack_pictures(pics)
        return data if data is not None and is_original(p, data) else None
    if 'picture' in p:
        r = picture_region(buf, p)
        px = None if r is None else bytes(buf[r[0]:r[0] + r[1]])
    else:
        x = p['cipher']
        px = cipher_plain(buf, x)
        if px is not None and hashlib.sha256(px).hexdigest() != x['stock_sha256']:
            px = wizard_unflip(px, x) or flip_rows(px, x['row_bytes'], x['height'])
    return px if px is not None and hashlib.sha256(px).hexdigest() == original_sha256(p) else None

def saved_original(folders, model, n, p):
    """Apple's pixels of picture patch n from the first folder that holds a valid copy, else None."""
    for d in folders:
        try:
            with open(original_file(d, model, n), 'rb') as f:
                data = f.read()
        except OSError:
            continue
        if 'cipher' in p and hashlib.sha256(data).hexdigest() == p['cipher'].get('legacy_stock_sha256'):
            data = data[4:] + bytes(4)      # old layout: 4 bytes early (the last 2 pixels are black)
        if is_original(p, data):
            return pack_pictures(unpack_pictures(data, p)) if 'pictures' in p else data
    return None

def save_original(folder, model, n, p, data):
    """Keep Apple's pixels of picture patch n in folder, unless a valid copy is there already (a wrong
    or damaged file is replaced). Written to a temporary file, flushed, then renamed, so the folder
    never holds half a picture. Returns True when it wrote. Raises OSError."""
    if not is_original(p, data):
        raise ValueError(f'not Apple\'s original picture for {n}')
    if saved_original([folder], model, n, p) is not None:
        return False
    os.makedirs(folder, exist_ok=True)
    path = original_file(folder, model, n)
    tmp = path + '.tmp'
    try:
        with open(tmp, 'wb') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    try:                                    # the rename itself on the disk (not every file system can)
        fd = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass
    if saved_original([folder], model, n, p) is None:
        raise OSError(f'{path}: reads back differently')
    return True

def read_bmp(path, width, height):
    """A BMP file as RGB565 little-endian pixels, top row first (the iPod's format). Accepts 16-bit
    (RGB565 bitfields or RGB555), 24-bit and 32-bit uncompressed BMPs of exactly width x height."""
    try:
        with open(path, 'rb') as f:
            b = f.read()
    except OSError as e:
        fail(f'cannot read {path}: {e.strerror}')
    if b[:2] != b'BM' or len(b) < 54:
        fail(f'{os.path.basename(path)} is not a BMP file')
    off = struct.unpack_from('<I', b, 10)[0]
    w, h = struct.unpack_from('<ii', b, 18)
    bpp, comp = struct.unpack_from('<HI', b, 28)
    if (w, abs(h)) != (width, height):
        fail(f'{os.path.basename(path)} is {w}x{abs(h)}; it must be exactly {width}x{height}')
    masks = struct.unpack_from('<III', b, 54) if comp == 3 and len(b) >= 66 else None
    if not ((bpp in (24, 32) and comp in (0, 3)) or (bpp == 16 and comp in (0, 3))):
        fail(f'{os.path.basename(path)}: {bpp}-bit BMP (compression {comp}) is not supported; save it as 16- or 24-bit')
    rb = (w * bpp + 31) // 32 * 4
    if off + rb * abs(h) > len(b):
        fail(f'{os.path.basename(path)} is truncated')
    out = bytearray()
    rows = range(abs(h) - 1, -1, -1) if h > 0 else range(abs(h))     # positive height = bottom-up
    for r in rows:
        row = b[off + r * rb:off + r * rb + rb]
        for x in range(w):
            if bpp == 16:
                v = row[2 * x] | row[2 * x + 1] << 8
                if masks == (0xF800, 0x07E0, 0x001F):
                    px = v
                elif comp == 0 or masks == (0x7C00, 0x03E0, 0x001F):     # RGB555
                    px = (v & 0x7C00) << 1 | (v & 0x03E0) << 1 | (v & 0x03E0) >> 4 & 0x20 | v & 0x1F
                else:
                    fail(f'{os.path.basename(path)}: unsupported 16-bit colour masks')
            else:
                bb, gg, rr = row[x * (bpp // 8):x * (bpp // 8) + 3]
                px = (rr * 31 // 255) << 11 | (gg * 63 // 255) << 5 | bb * 31 // 255     # as iPodWizard does
            out += struct.pack('<H', px)
    return bytes(out)

def write_bmp(path, px, width, height, row_bytes):
    """Save RGB565 LE pixels (top row first) as a 24-bit BMP, atomically (for the app's preview)."""
    rb = (width * 3 + 3) // 4 * 4
    rows = []
    for r in range(height):
        row = bytearray()
        for x in range(width):
            v = px[r * row_bytes + 2 * x] | px[r * row_bytes + 2 * x + 1] << 8
            row += bytes(((v & 0x1F) * 255 // 31, (v >> 5 & 0x3F) * 255 // 63, (v >> 11) * 255 // 31))
        rows.append(bytes(row) + bytes(rb - len(row)))
    data = b''.join(reversed(rows))                     # BMP rows are bottom-up
    hdr = b'BM' + struct.pack('<IHHI', 54 + len(data), 0, 0, 54) + \
        struct.pack('<IiiHHIIiiII', 40, width, height, 1, 24, 0, len(data), 2835, 2835, 0, 0)
    with open(path + '.tmp', 'wb') as f:
        f.write(hdr + data)
    os.replace(path + '.tmp', path)

def result_picture(buf, p):
    """(pixels, width, height, row_bytes) of a picture patch as it is in buf, or None."""
    if 'picture' in p:
        r = picture_region(buf, p)
        f = p['picture']
        return None if r is None else (bytes(buf[r[0]:r[0] + r[1]]), f['width'], f['height'], f['row_bytes'])
    if 'cipher' in p:
        x = p['cipher']
        px = cipher_plain(buf, x)
        return None if px is None else (px, x['width'], x['height'], x['row_bytes'])
    return None

def picture_region(buf, p):
    """(offset, length) of a 'picture' patch's pixels, or None when the header isn't the expected one."""
    f = p['picture']
    n = f['height'] * f['row_bytes']
    if f.get('layout') == '5g':     # u32 format (0x565 = RGB565), u16 row bytes, u16 bpp, 0, 0, height, width, length
        hdr = struct.pack('<IHHIIIII', 0x565, f['row_bytes'], f['bpp'], 0, 0, f['height'], f['width'], n)
    else:                           # 4G / photo: height, width, u16 row bytes, u16 bpp, 0, length
        hdr = struct.pack('<IIHHII', f['height'], f['width'], f['row_bytes'], f['bpp'], 0, n)
    o = f['header']
    if bytes(buf[o:o + len(hdr)]) != hdr:
        return None
    return o + len(hdr), n

def fail(msg):
    if JSON:
        print(json.dumps({'ok': False, 'error': msg}))
        sys.exit(1)
    sys.exit(f'ERROR: {msg}\nNothing was written.')

def change_runs(old, new, diff):
    """The changed bytes as runs of adjacent offsets: [{'offset', 'old': hex, 'new': hex}], in order."""
    runs = []
    for i in diff:
        if runs and runs[-1][1] == i:
            runs[-1][1] = i + 1
        else:
            runs.append([i, i + 1])
    return [{'offset': lo, 'old': bytes(old[lo:hi]).hex(), 'new': bytes(new[lo:hi]).hex()} for lo, hi in runs]

def detect(buf):
    """The models whose firmware this partition dump is: size, image directory, osos length and checksum
    all have to match (nothing fails; an empty list means none)."""
    out = []
    for k, m in MODELS.items():
        try:
            if len(buf) != m['part_size'] or buf[0x100:0x104] != b']ih[':
                continue
            b = buf
            if m.get('extension') and extension.is_extended(buf):      # judged without the extension
                try:
                    b = extension.strip(buf)
                except extension.ExtensionError:
                    continue
            dir_off, _, ver = struct.unpack_from('<IHH', b, 0x104)
            if (dir_off, ver) != (0x4000, m.get('dir_version', 3)) or b[ENTRY + 4:ENTRY + 8] != b'soso':
                continue
            devoff, length = struct.unpack_from('<II', b, ENTRY + 12)
            start = devoff + image_gap(b)
            if length == m['osos_len'] and struct.unpack_from('<I', b, CHK_OFF)[0] == extension.byte_sum(b, start, length):
                out.append(k)
        except struct.error:
            continue
    return out

def say(*a):
    if not JSON:
        print(*a)

def osos_info(buf, m):
    if len(buf) != m['part_size']:
        other = [k for k, v in MODELS.items() if v['part_size'] == len(buf)]
        hint = f' (that is the size of a {"/".join(other)} dump: use --model {other[0]})' if other else ''
        fail(f'input is {len(buf)} bytes, expected {m["part_size"]} for {m["name"]}{hint}')
    if buf[0x100:0x104] != b']ih[':
        fail('no "]ih[" firmware header at 0x100; this is not an iPod firmware partition')
    dir_off, _, ver = struct.unpack_from('<IHH', buf, 0x104)
    if (dir_off, ver) != (0x4000, m.get('dir_version', 3)) or buf[ENTRY + 4:ENTRY + 8] != b'soso':
        fail(f'unexpected image directory (dir_off=0x{dir_off:x}, version={ver})')
    devoff, length = struct.unpack_from('<II', buf, ENTRY + 12)
    start = devoff + image_gap(buf)
    if length != m['osos_len']:
        other = [k for k, v in MODELS.items() if v['osos_len'] == length]
        hint = f' (it matches --model {other[0]})' if other else ''
        fail(f'osos length is 0x{length:x}, expected 0x{m["osos_len"]:x}; this is not {m["name"]}{hint}')
    stored = struct.unpack_from('<I', buf, CHK_OFF)[0]
    calc = extension.byte_sum(buf, start, length)
    if stored != calc:
        fail(f'osos checksum invalid (stored 0x{stored:08x}, calculated 0x{calc:08x}); corrupt dump?')
    return start, length, stored

def images(buf):
    """The firmware partition's image directory: [{type, offset (partition), length}]."""
    out = []
    for i in range(16):
        e = ENTRY + 40 * i
        typ = buf[e + 4:e + 8][::-1]
        if not typ.strip(b'\0') or not all(32 < c < 127 for c in typ):
            break
        devoff, length = struct.unpack_from('<II', buf, e + 12)
        out.append({'type': typ.decode(), 'offset': devoff + image_gap(buf), 'length': length})
    return out

RENAME_OK = re.compile(rb'[A-Za-z0-9 &\'!+.\-]{1,8}')


def rename_name(buf, p):
    """The name in a 'rename' patch's slots: the original (bytes), one valid new name, or None."""
    old = p['rename']['old']
    slots = {bytes(buf[o:o + len(old)]) for o, _, _ in p['edits']}
    if len(slots) != 1:
        return None
    cur = slots.pop()
    if cur == old:
        return old
    name = cur.rstrip(b'\0')
    return name if RENAME_OK.fullmatch(name) and b'\0' not in name else None


def rename_bytes(name, p):
    """A new name for a 'rename' patch as slot bytes, or an error message."""
    old = p['rename']['old']
    raw = name.encode('ascii', 'replace')
    most = p['rename'].get('max', len(old))
    if not RENAME_OK.fullmatch(raw) or len(raw) > most:
        return None, f'"{name}": use 1 to {most} letters, digits, spaces or & \' ! + . -'
    return raw.ljust(len(old), b'\0'), None


def nowplaying_rows(model=None):
    """The Now Playing menu's rows on this model (scripts/nowplaying.py ROWS; the 4G: ROWS_4G, Apple's own
    rows only)."""
    rows = [f[len(extension.NP_HIDE):] for f in extension.FEATURES if f.startswith(extension.NP_HIDE)]
    if model == '1g':                                   # (Apple's own rows only on the 1G, so far)
        rows = [r for r in rows if r in ('shuffle', 'repeat', 'sleep')]
    return rows

def permute_shown(buf, p):
    """How many of a 'permute' patch's rows the menu shows (its count, the u32 before the rows: 1 up to
    all of them), or None."""
    o = p['edits'][0][0]
    n = struct.unpack_from('<I', buf, o - 4)[0]
    return n if 1 <= n <= len(p['permute']['names']) else None

def permutation(buf, p):
    """The order of a 'permute' patch's rows (names), or None when they aren't Apple's rows."""
    o = p['edits'][0][0]
    old = p['permute']['apple']          # (not edits: a build replaces those with current -> new)
    n = p['permute']['row']
    rows = [old[i:i + n] for i in range(0, len(old), n)]
    cur = bytes(buf[o:o + len(old)])
    out = []
    for i in range(0, len(cur), n):
        if cur[i:i + n] not in rows:
            return None
        out.append(p['permute']['names'][rows.index(cur[i:i + n])])
    return out if len(set(out)) == len(out) else None

def state(buf, p):
    """'original', 'applied' or 'mismatch' for one patch."""
    if 'permute' in p:       # any order of Apple's own rows (each once)
        for a, pre, b, post in p['context']:
            if buf[a:a + len(pre)] != pre or buf[b:b + len(post)] != post:
                return 'mismatch'
        order = permutation(buf, p)
        shown = permute_shown(buf, p)
        if order is None or shown is None:
            return 'mismatch'
        # Regions that follow the order: Apple's rows in any order; in the order -> as wanted, in
        # Apple's -> 'outdated' (built before they followed), anything else 'mismatch'
        # (Apple's order is each menu's own Apple order: Settings > Main Menu has its own)
        if order == list(p['permute']['names']) and shown == len(order):
            return 'original' if all(bytes(buf[x['offset']:x['offset'] + len(x['apple'])]) == x['apple']
                                     for x in p['permute'].get('also', [])) else 'mismatch'
        follows = True
        for x in p['permute'].get('also', []):
            o, apple, names = x['offset'], x['apple'], x['names']
            cur = bytes(buf[o:o + len(apple)])
            if cur == rows_in_order(apple, names, order):
                continue
            if cur != apple:
                return 'mismatch'
            follows = False
        return 'applied' if follows else 'outdated'
    if 'rename' in p:        # a free name: the original, or any valid name in every slot
        n = rename_name(buf, p)
        return 'mismatch' if n is None else 'original' if n == p['rename']['old'] else 'applied'
    if 'cipher' in p:        # decrypted: Apple's, Apple's flipped, or another picture ('custom')
        return cipher_state(buf, p['cipher'])
    if 'picture' in p:       # any content is 'applied' (a custom picture); Apple's pixels are 'original'
        r = picture_region(buf, p)
        if r is None:
            return 'mismatch'
        o, n = r
        return 'original' if hashlib.sha256(bytes(buf[o:o + n])).hexdigest() == p['picture']['original_sha256'] else 'applied'
    if p['edits'] is None:
        return 'mismatch'
    for a, pre, b, post in p['context']:
        if buf[a:a + len(pre)] != pre or buf[b:b + len(post)] != post:
            return 'mismatch'
    olds = all(buf[o:o + len(old)] == old for o, old, new in p['edits'])
    news = all(buf[o:o + len(new)] == new for o, old, new in p['edits'])
    if olds or news:
        return 'original' if olds else 'applied'
    for earlier in p.get('earlier', []):      # an earlier version of the patch: Apply brings it up to date
        # each byte range as that version left it: its new bytes where it changed the range (the same
        # as today's, or other ones), Apple's bytes where it didn't
        then = {o: new for o, old, new in earlier}
        if all(buf[o:o + len(old)] == then.get(o, old) for o, old, new in p['edits']):
            return 'outdated'
    return 'mismatch'

def all_states(buf, patches):
    """Every patch's state. A patch that 'replaces' another (the same bytes, another behaviour) is judged
    without that one when it's on, and while it's on itself, the replaced one counts as off."""
    s = {n: state(buf, p) for n, p in patches.items()}
    for n, p in patches.items():
        for r in p.get('replaces', []):
            if r not in patches:
                continue
            if s[n] == 'mismatch' and s[r] == 'applied':
                tmp = bytearray(buf)
                for o, old, new in patches[r]['edits']:
                    tmp[o:o + len(old)] = old
                s[n] = state(bytes(tmp), p)
            if s[n] == 'applied' and s[r] == 'mismatch':
                s[r] = 'original'
    return s

def find(buf, start, length, text):
    """Read-only string search (ASCII, plus UTF-16LE/BE) inside osos, with context and NUL-padded slot size."""
    hits = 0
    for enc in ('ascii', 'utf-16-le', 'utf-16-be'):
        try:
            needle = text.encode(enc)
        except UnicodeEncodeError:
            continue
        p = buf.find(needle, start, start + length)
        while p != -1:
            hits += 1
            # room available for a replacement: up to the next non-NUL byte after the terminator
            end = p + len(needle)
            while end < start + length and buf[end] == 0:
                end += 1
            ctx = ''.join(chr(c) if 32 <= c < 127 else '·' for c in buf[max(start, p - 24):p + len(needle) + 24])
            print(f'0x{p:07x} [{enc}] slot {end - p - 1:3d} bytes | {ctx}')
            p = buf.find(needle, p + 1, start + length)
    print(f'{hits} match(es) for {text!r} (offsets are partition offsets; nothing was changed)')

def main():
    global JSON
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--model', choices=sorted(MODELS), help='firmware model (default 4g)')
    ap.add_argument('--5g', dest='g5', action='store_true', help='short for --model 5g')
    ap.add_argument('--55g', dest='g55', action='store_true', help='short for --model 55g')
    ap.add_argument('--nano', action='store_true', help='short for --model nano')
    ap.add_argument('--photo', action='store_true', help='short for --model photo')
    ap.add_argument('-i', '--input')
    ap.add_argument('-o', '--output')
    ap.add_argument('--labels', action='store_true', help='English "Genres" -> "Labels"')
    ap.add_argument('--composers', action='store_true', help='Genre/Label list opens Composers instead of Artists')
    ap.add_argument('--albums', action='store_true', help='iPod Video: Genre/Label list opens the label\'s albums')
    ap.add_argument('--producers', action='store_true', help='English "Composers" -> "Producers"')
    ap.add_argument('--audiobooks', nargs='?', const='Mixies', metavar='NAME',
                    help='iPod 1st generation: the English "Audiobooks" menus become NAME (default Mixies, at most 10 characters)')
    ap.add_argument('--mixes', nargs='?', const='Mixes', metavar='NAME',
                    help='iPod 4G and iPod Video: English "Podcasts" -> NAME (default "Mixes", at most 8 characters)')
    ap.add_argument('--volume', action='store_true', help='remove the built-in (European) volume limit')
    ap.add_argument('--clicker', action='store_true', help='iPod Video: Settings > Clicker also offers Speaker and Headphones')
    ap.add_argument('--musicorder', nargs='?', const='', metavar='ORDER',
                    help='iPod Video, 4G and 1G: the Music menu in this order, comma-separated, from ' + ','.join(MUSIC_ROWS) +
                         ' (the 4G has no compilations or radio; rows left out are hidden; default: all, Composers '
                         'where Artists is)')
    ap.add_argument('--npmenu', nargs='?', const='', metavar='ROWS',
                    help='iPod Video: hold Center on Now Playing for a menu (needs the extension: the images move); '
                         'ROWS: the rows to show, comma-separated, from album,artist,composer,label,shuffle,repeat,sleep,otg '
                         '(default: the ones on the iPod now, or all)')
    ap.add_argument('--title', nargs='?', const='Music', metavar='NAME',
                    help='the main menu title "iPod" becomes NAME (default Music; 1 to 7 letters, digits, spaces or & \' ! + . -)')
    ap.add_argument('--tracks', action='store_true', help='English "Songs" -> "Tracks" (menus, Shuffle Songs, All Songs)')
    ap.add_argument('--releases', action='store_true',
                    help='iPod Video and 4G: English "Albums" -> "Releases" (in the extension: the images move)')
    ap.add_argument('--catalog', action='store_true',
                    help='iPod Video: albums under a label sorted by catalog number (needs the list from mixes.py catalog)')
    ap.add_argument('--dnd', metavar='FILE.bmp',
                    help='iPod photo and iPod Video: your own "Do not disconnect" picture (100x100 BMP); "keep" keeps the one on the iPod')
    ap.add_argument('--originals', metavar='DIR',
                    help='where Apple\'s original pictures are saved before a custom one replaces them '
                         '(default: an "originals" folder next to the input)')
    ap.add_argument('--originals-also', metavar='DIR', action='append', default=[],
                    help='another folder with saved originals, only read (e.g. the iPod\'s .clickwheel/originals); repeatable')
    ap.add_argument('--logo-image', metavar='FILE.bmp',
                    help='iPod photo (78x100) and iPod Video (62x78): your own boot logo BMP instead of the flipped one; "keep" keeps the one on the iPod, "mirror" mirrors Apple\'s logo left-right')
    ap.add_argument('--logo', action='store_true', help='iPod photo and iPod Video: boot Apple logo upside down')
    ap.add_argument('--reflash', action='store_true',
                    help='iPod photo and iPod Video: mark aupd as not yet flashed, so the iPod copies it into its boot ROM at the next start')
    ap.add_argument('--exact', action='store_true',
                    help='unnamed patches are removed (original bytes restored); with no patch named: remove all')
    ap.add_argument('--check', action='store_true', help='only inspect the input and report')
    ap.add_argument('--plan', action='store_true', help='show exactly what would change, but write nothing')
    ap.add_argument('--json', action='store_true', help='machine-readable output (for the Clickwheel app)')
    ap.add_argument('--preview', metavar='DIR',
                    help='also save the pictures of the result (boot logo, DnD) as BMPs in DIR (for the app)')
    ap.add_argument('--find', metavar='TEXT', help='read-only: list every occurrence of TEXT in the osos image')
    ap.add_argument('--detect', action='store_true', help='read-only: which model is the input? (with --json for the app)')
    ap.add_argument('--experiment', action='append', default=[], metavar='NAME',
                    help='development only: also apply this experiment from scripts/experiments.py (repeatable)')
    ap.add_argument('--built-by', metavar='VERSION',
                    help='iPod Video: the Clickwheel version Settings > Clickwheel shows (e.g. "0.14.0 (412)"; the app '
                         'gives its own); without it, the one on the input stays')
    ap.add_argument('--dark-accent', metavar='NAME',
                    help='development only: the accent colour of experiment exp-dark (blue, red, darkred, purple, violet, magenta, green, orange)')
    a = ap.parse_args()
    JSON = a.json
    if a.detect:
        if not a.input or not os.path.exists(a.input):
            fail('--detect needs -i FILE')
        found = detect(open(a.input, 'rb').read())
        if JSON:
            print(json.dumps({'ok': True, 'models': found, 'names': [MODELS[k]['name'] for k in found]}))
        else:
            print('\n'.join(f'{k}: {MODELS[k]["name"]}' for k in found) or 'not a firmware partition Clickwheel knows')
        return
    picked = [k for k, on in (('5g', a.g5), ('55g', a.g55), ('nano', a.nano), ('photo', a.photo)) if on] + ([a.model] if a.model else [])
    if len(set(picked)) > 1:
        fail(f'conflicting models: {", ".join(sorted(set(picked)))}')
    model = picked[0] if picked else '4g'
    m = MODELS[model]
    patches = m['patches']
    a.input = a.input or os.path.join(root, 'firmware', m['input'])
    a.output = a.output or os.path.join(root, 'firmware', m['output'])

    if not os.path.exists(a.input):
        fail(f'{a.input} not found (make the backup first)')
    with open(a.input, 'rb') as f:
        orig_full = f.read()
    # The iPod Video's extension (scripts/extension.py): everything below works on the partition as it
    # is without it; the extension is built again at the end from the result.
    ext_have = set()
    ext_current = True
    orig = orig_full
    if m.get('extension') and len(orig_full) == m['part_size'] and extension.is_extended(orig_full):
        try:
            ext_have = extension.verify(orig_full)
            ext_current = extension.is_current(orig_full)    # (built by this version of Clickwheel?)
            orig = extension.strip(orig_full)
        except extension.ExtensionError as e:
            fail(f'the Clickwheel extension on this firmware: {e}')
    start, length, chk = osos_info(orig, m)
    patches = {n: dict(p, edits=[]) if 'picture' in p or 'cipher' in p else p for n, p in patches.items()}
    # Experiments (development only) are patches too, so builds check and verify them the same way; one that
    # doesn't match this firmware is left out, so it can never make an iPod "not patchable".
    from experiments import EXPERIMENTS
    import darkmode
    # exp-dark comes in accent colours: the one asked for, else the one on the iPod, else blue. The
    # iPod having another accent (or an earlier version) makes it 'outdated', so Apply changes it.
    dark_accent = darkmode.accent_on(orig, start)
    if a.dark_accent and a.dark_accent not in darkmode.ACCENTS:
        fail(f'--dark-accent: one of {", ".join(darkmode.ACCENTS)}; not {a.dark_accent}')
    experimental = {}
    for n, p in EXPERIMENTS.get(model, {}).items():
        p = dict(p, experimental=True)
        if n == 'exp-dark':
            accent = a.dark_accent or dark_accent or 'blue'
            p['edits'] = darkmode.edits(accent, start)
            p['earlier'] = ([darkmode.edits(x, start) for x in darkmode.ACCENTS if x != accent]
                            + [darkmode.edits(c, start) for c in darkmode.earlier_colours()]
                            + [darkmode.edits(x, start, v) for v in (3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15) for x in darkmode.ACCENTS]
                            + [darkmode.edits(c, start, v) for v in (3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15) for c in darkmode.earlier_colours()]
                            + [darkmode.edits(x, start, v, rs) for v, rs in darkmode.AS_WRITTEN.items()
                               for x in list(darkmode.ACCENTS) + darkmode.earlier_colours()]
                            + [darkmode.edits('blue', start, 2)])
        if state(orig, p) != 'mismatch':
            experimental[n] = p
    # Extension features are switches without byte edits of their own: their state is the extension's.
    ext_names = set()
    if m.get('extension'):
        try:
            extension.build_osos(bytes(orig[start:start + length]), {'exp-layout'})
            ext_ok = True
        except extension.ExtensionError:
            ext_ok = False              # e.g. another firmware build: then no extension features
        # what the extension offers on this model (the iPod Video: the Now Playing menu and the dark
        # mode's pictures; the 4G so far only the layout's own test)
        offered = set(m.get('extension_features', ('npmenu', 'exp-darkbg', 'releases')))
        if ext_ok or ext_have:
            # the layout's own test: retired on the iPod Video (offered only to take it off), the 4G's
            # first device test of its extension
            if 'exp-layout' in ext_have or 'exp-layout' in offered:
                experimental['exp-layout'] = {'desc': 'Test: the extension layout (osos longer, the images after it moved; '
                                                      'scripts and menus read from copies), no visible change',
                                              'experimental': True, 'extension': True, 'edits': [], 'context': []}
            if 'npmenu' in offered:
                patches = dict(patches, npmenu={
                    'desc': 'Now Playing menu (hold Center): Browse Album / Artist / Composer, Shuffle, Repeat, '
                            'Sleep Timer, On-The-Go (in the extension)', 'extension': True, 'edits': [], 'context': []})
            if 'exp-darkbg' in offered:
                experimental['exp-darkbg'] = {'desc': 'Test: dark mode pictures: dark title bar, progress and scroll bars, '
                                                      'icons in the accent or light (use with exp-dark); most in Apple\'s '
                                                      'place, Apple\'s kept on the iPod',
                                              'experimental': True, 'extension': True, 'edits': [], 'context': [],
                                              'pictures': darkmode.APPLE_SHA256}
            if 'catalog' in offered:        # (the 4G's: in the extension; the Video's is a byte patch)
                patches = dict(patches, catalog={
                    'desc': 'Albums and songs under a label sorted by the catalog number in the album name '
                            '(in the extension; the list itself: scripts/catalog_list.py)',
                    'extension': True, 'edits': [], 'context': []})
            if 'releases' in offered:       # (longer than Apple's slots: the strings live in the extension)
                patches = dict(patches, releases={
                    'desc': 'English "Albums" -> "Releases" (menus, Shuffle, "All Albums"; Browse Release in the Now '
                            'Playing menu; in the extension)',
                    'extension': True, 'edits': [], 'context': []})
            ext_names = {'exp-layout'} | (offered & {'npmenu', 'exp-darkbg', 'catalog', 'releases'})
    for n in a.experiment:
        if n not in experimental:
            fail(f'experiment "{n}" is not available for this firmware')
    patches = {**patches, **experimental}
    if a.logo_image and not ('logo' in patches and 'cipher' in patches['logo']):
        fail(f'--logo-image is not available for {m["name"]}')
    if a.logo_image and a.logo:
        fail('choose --logo (flip) or --logo-image (your own picture), not both')
    for n in ('labels', 'composers', 'albums', 'producers', 'mixes', 'audiobooks', 'catalog', 'title', 'logo', 'dnd', 'volume', 'clicker', 'npmenu', 'musicorder', 'releases', 'tracks'):
        if getattr(a, n) not in (None, False) and n not in patches:
            fail(f'--{n} is not available for {m["name"]}')
    if a.find:
        find(orig, start, length, a.find)
        return
    sha_in = hashlib.sha256(orig_full).hexdigest()
    stock = m.get('stock_osos_sha256')
    osos_stock = (hashlib.sha256(orig[start:start + length]).hexdigest() == stock) if stock else None
    say(f'model : {m["name"]}')
    say(f'input : {a.input}')
    say(f'sha256: {sha_in}')
    say(f'osos  : 0x{length:x} bytes, checksum 0x{chk:08x} (valid)')
    if osos_stock is not None:
        say(f'osos  : {"identical to" if osos_stock else "differs from"} Apple\'s stock image for this build')
    flag = m.get('aupd_flashed')
    if flag:
        say(f'aupd  : {"in the boot ROM (flag 1)" if orig[flag] == 1 else "waiting to be flashed at the next start (flag 0)"}')
    if ext_have:
        say(f'extension: {", ".join(sorted(ext_have))} (osos 0x{extension.layout(orig_full)["profile"].osos_len:x} bytes on the iPod; '
            f'everything here is judged without it)')
    states = all_states(orig, patches)
    # where Apple's original pictures are saved (the first: where new ones go)
    originals = [a.originals or os.path.join(os.path.dirname(os.path.abspath(a.input)), 'originals')] + a.originals_also
    for n in ext_names:          # an extension from another Clickwheel version: Apply brings it up to date
        states[n] = ('applied' if ext_current else 'outdated') if n in ext_have else 'original'
    if states.get('exp-darkbg') == 'applied':   # its pictures and scrub screen in Apple's place (an earlier
        pics = picture_set(orig, patches['exp-darkbg'])     # Clickwheel kept them in the extension): else outdated
        if pics is None or any(hashlib.sha256(v).hexdigest() == darkmode.APPLE_SHA256[k] for k, v in pics.items()
                               if darkmode.RECOLOUR.get(k) != 'apple') \
                or any(bytes(orig[start + o:start + o + len(new)]) != new for o, old, new in darkmode.SCRUB_EDITS):
            states['exp-darkbg'] = 'outdated'
        else:                                   # and what this version makes of Apple's (when they are saved)
            apple_pics = set_originals(orig, patches['exp-darkbg'], originals, model, 'exp-darkbg')
            if apple_pics and darkmode.pictures(apple_pics.get, darkmode.accent_on(orig, start) or 'blue',
                                                only=darkmode.INPLACE) != pics:
                states['exp-darkbg'] = 'outdated'
    for n, s in states.items():
        say(f'patch {n:10s}: {s}')
    report = {'ok': True, 'model': model, 'name': m['name'], 'input': a.input, 'sha256': sha_in,
              'osos': {'offset': start, 'length': length, 'checksum': chk, 'stock': osos_stock},
              'checksum_offset': CHK_OFF, 'part_size': len(orig), 'images': images(orig),
              'extension': sorted(ext_have), 'images_on_ipod': images(orig_full),
              'dark_accent': dark_accent, 'dark_accents': list(darkmode.ACCENTS),
              'npmenu_rows_available': nowplaying_rows(model) if 'npmenu' in patches else None,
              'npmenu_rows': [r for r in nowplaying_rows(model) if extension.NP_HIDE + r not in ext_have]
                             if 'npmenu' in ext_have else None,
              'patches': {n: {'state': states[n], 'desc': p['desc'],
                              **({'name': (rename_name(orig, p) or b'').rstrip(b'\0').decode('ascii', 'replace')} if 'rename' in p else {}),
                              **({'order': permutation(orig, p), 'shown': permute_shown(orig, p)} if 'permute' in p else {}),
                              **({'experimental': True} if p.get('experimental') else {}),
                              **({'original_available': set_originals(orig, p, originals, model, n) is not None}
                                 if 'pictures' in p else
                                 {'original_available': apple_picture(orig, p) is not None
                                  or saved_original(originals, model, n, p) is not None}
                                 if 'picture' in p or 'cipher' in p else {}),
                              'edits': [{'offset': o, 'old': old.hex(), 'new': new.hex()} for o, old, new in (p['edits'] or [])]}
                          for n, p in patches.items()}}
    bad = [n for n, s in states.items() if s == 'mismatch']
    if a.check:
        report['patchable'] = not bad
        if JSON:
            print(json.dumps(report))
            sys.exit(1 if bad else 0)
        if bad:
            sys.exit(f'\nNot patchable: {", ".join(bad)} location(s) contain unexpected bytes.')
        print('\nOK: patchable.')
        return

    wanted = [n for n in patches if (n in a.experiment if patches[n].get('experimental') else
                                     getattr(a, n) is not None and getattr(a, n) is not False)
              or (n == 'logo' and a.logo_image)]
    removed = [n for n in patches if a.exact and n not in wanted and states[n] != 'original']
    if not wanted and not a.exact and not a.reflash:
        fail('choose at least one patch: --labels, --composers, --producers (or --exact, --check / --find)')
    for n in wanted + removed:
        if states[n] == 'mismatch':
            fail(f'patch "{n}": the firmware does not contain the expected bytes')
    for n in wanted:
        for r in patches[n].get('replaces', []):
            if r in wanted:
                fail(f'--{n} and --{r} change the same bytes: choose one')
    for n in wanted + removed:
        p = patches[n]
        if 'permute' not in p:
            continue
        o, _, default = p['edits'][0]
        old = p['permute']['apple']
        names, row = p['permute']['names'], p['permute']['row']
        cur = bytes(orig[o:o + len(old)])
        also = p['permute'].get('also', [])
        if n in wanted:
            arg = getattr(a, n)
            order = [x.strip() for x in arg.split(',') if x.strip()] if arg else None
            if order is None:
                new = default
                order = [names[old.index(new[i:i + row]) // row] for i in range(0, len(new), row)]
            shown = len(order)
            if arg:                                    # the rows to show, in order; the others are hidden
                if not order or len(set(order)) != len(order) or not set(order) <= set(names):
                    fail(f'--{n}: give the rows to show once each, in your order, from {",".join(names)} '
                         f'(at least one; the others are hidden)')
                order += [x for x in names if x not in order]
                if order == list(names) and shown == len(names):
                    fail(f'--{n}: that is Apple\'s order; switch the change off instead')
                new = rows_in_order(old, names, order, row)
            p['edits'] = [(o, cur, new)] + [
                (x['offset'], bytes(orig[x['offset']:x['offset'] + len(x['apple'])]),
                 rows_in_order(x['apple'], x['names'], order, row)) for x in also] + [
                (o - 4, bytes(orig[o - 4:o]), struct.pack('<I', shown))]
        else:                                          # removals write Apple's order back, all shown
            p['edits'] = [(o, old, cur)] + [
                (x['offset'], x['apple'], bytes(orig[x['offset']:x['offset'] + len(x['apple'])])) for x in also] + [
                (o - 4, struct.pack('<I', len(names)), bytes(orig[o - 4:o]))]
    for n in wanted + removed:
        p = patches[n]
        if 'rename' not in p:
            continue
        old = p['rename']['old']
        cur = [bytes(orig[o:o + len(old)]) for o, _, _ in p['edits']]
        if n in wanted:
            new, err = rename_bytes(getattr(a, n), p)
            if err:
                fail(f'--{n} {err}')
            p['edits'] = [(o, c, new) for (o, _, _), c in zip(p['edits'], cur)]
        else:                                          # removals write `old` (here: the original name)
            p['edits'] = [(o, old, c) for (o, _, _), c in zip(p['edits'], cur)]
    save_originals = []
    def missing(n, what='put it back'):
        fail(f'patch "{n}": Apple\'s original picture is not saved (looked in {", ".join(originals)}); cannot {what}')
    for n in wanted + removed:
        p = patches[n]
        if 'picture' not in p:
            continue
        o, size = picture_region(orig, p)
        cur = bytes(orig[o:o + size])
        if n in wanted:
            arg = getattr(a, n)
            if arg == 'keep':
                if states[n] != 'applied':
                    fail(f'--{n} keep: the iPod has no custom picture to keep')
                new_px = cur
            else:
                f = p['picture']
                new_px = read_bmp(arg, f['width'], f['height'])
                if hashlib.sha256(new_px).hexdigest() == f['original_sha256']:
                    fail(f'{os.path.basename(arg)} is Apple\'s original picture; switch the change off instead')
            if states[n] == 'original':
                save_originals.append((n, cur))
            p['edits'] = [(o, cur, new_px)]
        else:
            saved = saved_original(originals, model, n, p)
            if saved is None:
                missing(n)
            p['edits'] = [(o, saved, cur)]
    for n in wanted + removed:
        p = patches[n]
        if 'cipher' not in p:
            continue
        x = p['cipher']
        size = x['height'] * x['row_bytes']
        key = cipher_key(orig, x)
        cur = cipher_plain(orig, x)
        stock_px = apple_picture(orig, p)              # (Apple's, or Apple's flipped, on the iPod)
        if stock_px is not None:
            save_originals.append((n, stock_px))
        else:
            stock_px = saved_original(originals, model, n, p)
        if n in removed or not a.logo_image:          # back to Apple's, or Apple's flipped
            if stock_px is None:
                missing(n)
            target = stock_px if n in removed else cur if states[n] == 'applied' else \
                flip_rows(stock_px, x['row_bytes'], x['height'])     # already flipped (e.g. by iPodWizard): leave it
        elif a.logo_image == 'keep':
            if states[n] != 'custom':
                fail('--logo-image keep: the iPod has no own boot logo to keep')
            target = cur
        elif a.logo_image == 'mirror':                 # easter egg: Apple's logo mirrored left-right
            if stock_px is None:
                missing(n, 'mirror it')
            target = mirror_rows(stock_px, x['row_bytes'], x['height'], x['width'])
        else:
            target = read_bmp(a.logo_image, x['width'], x['height'])
            h = hashlib.sha256(target).hexdigest()
            if h == x['stock_sha256'] or hashlib.sha256(flip_rows(target, x['row_bytes'], x['height'])).hexdigest() == x['stock_sha256']:
                fail(f'{os.path.basename(a.logo_image)} is Apple\'s logo; use --logo, or switch the change off')
        o = x['offset']
        c_old = bytes(orig[o:o + size])
        c_new = extension.xor_bytes(target, key)
        f = x['checksum']
        old_chk = struct.unpack_from('<I', orig, f)[0]
        new_chk_a = (old_chk + sum(target) - sum(cur)) & 0xFFFFFFFF
        edits = [(o, c_old, c_new), (f, struct.pack('<I', old_chk), struct.pack('<I', new_chk_a))]
        # removals are applied as (offset, restored bytes, current bytes), like the other patches
        p['edits'] = [(e, new, old) for e, old, new in edits] if n in removed else edits
    if not a.plan and os.path.exists(a.output):
        fail(f'{a.output} already exists; refusing to overwrite')

    buf = bytearray(orig)
    allowed = set(range(CHK_OFF, CHK_OFF + 4))
    imgs = {i['type']: i for i in images(orig)}

    def inside(n, o, size):
        # every edit stays in osos, or in the one other image a 'cipher' patch names (aupd)
        regions = [(start, start + length)]
        spec = patches[n].get('cipher') or {}
        name = spec.get('image')
        if name:
            if name not in imgs:
                fail(f'patch "{n}": no {name} image in this firmware')
            regions.append((imgs[name]['offset'], imgs[name]['offset'] + imgs[name]['length']))
            if 'checksum' in spec:                  # that image's checksum field in the directory
                regions.append((spec['checksum'], spec['checksum'] + 4))
        if not any(a <= o and o + size <= b for a, b in regions):
            fail(f'0x{o:x} is outside the images patch "{n}" may change')

    for n in removed:                       # first what goes, then what's wanted (a patch that replaces
        for o, old, new in patches[n]['edits']:      # another writes over the same bytes)
            inside(n, o, len(old))
            buf[o:o + len(old)] = old
            allowed |= set(range(o, o + len(old)))
    for n in wanted:
        for o, old, new in patches[n]['edits']:
            inside(n, o, len(new))
            buf[o:o + len(new)] = new
            allowed |= set(range(o, o + len(new)))
    # exp-darkbg: its recoloured pictures in Apple's place (darkmode.INPLACE), in the accent of the result
    # (exp-dark, now in buf); without it Apple's own again. Apple's come from the firmware while it has
    # them (and are saved first), else from the saved originals.
    warnings = []
    if 'exp-darkbg' in ext_names:
        p = patches['exp-darkbg']
        dark_on = 'exp-darkbg' in (ext_have - set(removed)) | (set(wanted) & ext_names)
        cur = picture_set(buf, p)
        if cur is None:
            fail('exp-darkbg: the pictures are not where this firmware keeps them')
        apple_pics = set_originals(buf, p, originals, model, 'exp-darkbg')
        if apple_pics and dark_on:          # (kept before any of them is replaced; a no-op once saved)
            save_originals.append(('exp-darkbg', pack_pictures(apple_pics)))
        if apple_pics == cur:
            apple_pics = cur                # (all still Apple's, in place)
        if dark_on and apple_pics:
            target = darkmode.pictures(lambda k: apple_pics[k], darkmode.accent_on(buf, start) or 'blue',
                                       only=darkmode.INPLACE)
        elif dark_on:                   # recoloured already, Apple's not saved anywhere: kept as they are
            target = None
            warnings.append('exp-darkbg: Apple\'s pictures are not saved, so the dark pictures stay as they are '
                            '(an accent change shows only in the parts in the extension)')
        elif apple_pics is cur:         # off, and Apple's in place: nothing to do
            target = None
        elif apple_pics:
            target = apple_pics
        else:
            missing('exp-darkbg')
        if target:
            rows = extension.picture_rows(memoryview(buf)[start:start + length], darkmode.INPLACE)
            for k, (o, size) in rows.items():
                if len(target[k]) != size or target[k][:28] != cur[k][:28]:
                    fail(f'exp-darkbg: picture {k} would change its size or header')
                buf[start + o:start + o + size] = target[k]
                allowed |= set(range(start + o, start + o + size))
        for o, old, new in darkmode.SCRUB_EDITS:    # the scrub screen: dark bar, diamond drawn as it is
            at = start + o
            if bytes(buf[at:at + len(old)]) not in (old, new):
                fail(f'exp-darkbg: unexpected scrub layout at 0x{at:x}')
            buf[at:at + len(old)] = new if dark_on else old
            allowed |= set(range(at, at + len(old)))
    # A changed aupd only takes effect after the iPod flashes it into its boot ROM: reset its flag.
    flag = m.get('aupd_flashed')
    aupd_img = imgs.get('aupd')
    aupd_changed = bool(aupd_img) and buf[aupd_img['offset']:aupd_img['offset'] + aupd_img['length']] != \
        orig[aupd_img['offset']:aupd_img['offset'] + aupd_img['length']]
    if a.reflash and not flag:
        fail(f'--reflash is not available for {m["name"]}')
    if flag and (aupd_changed or a.reflash):
        if orig[flag:flag + 4] not in (b'\0\0\0\0', b'\1\0\0\0'):
            fail(f'unexpected aupd flag 0x{orig[flag:flag + 4].hex()} at 0x{flag:x}')
        buf[flag:flag + 4] = b'\0\0\0\0'
        allowed |= set(range(flag, flag + 4))
    new_chk = extension.byte_sum(buf, start, length)
    struct.pack_into('<I', buf, CHK_OFF, new_chk)

    # Verify: same size, only the intended bytes changed, checksum consistent.
    diff = []                           # compare 64 KiB blocks first; only differing blocks byte by byte
    B = 1 << 16
    for blk in range(0, max(len(orig), len(buf)), B):
        if orig[blk:blk + B] != buf[blk:blk + B]:
            diff += [i for i in range(blk, min(blk + B, len(orig), len(buf))) if orig[i] != buf[i]]
    if len(buf) != m['part_size'] or not set(diff) <= allowed:
        fail('verification failed: unexpected bytes changed')
    if osos_info(bytes(buf), m)[2] != new_chk:
        fail('verification failed: checksum')
    # The extension, built again from the result (so its copies follow the byte patches), then checked:
    # without it the output must be exactly the result above, and it must be what extend() makes.
    ext_final = (ext_have - set(removed)) | (set(wanted) & ext_names)
    # The Now Playing menu's rows: chosen with --npmenu ROWS, else the ones on the iPod (all, if new)
    hides = {f for f in ext_have if f.startswith(extension.NP_HIDE)}
    ext_final -= hides
    if 'npmenu' in ext_final:
        if 'npmenu' in wanted and a.npmenu:
            rows = [r.strip() for r in a.npmenu.split(',') if r.strip()]
            bad = [r for r in rows if r not in nowplaying_rows(model)]
            if bad or not rows:
                fail(f'--npmenu: rows are {",".join(nowplaying_rows(model))} (at least one); not {",".join(bad) or "none"}')
            hides = {extension.NP_HIDE + r for r in nowplaying_rows(model) if r not in rows}
        ext_final |= hides
    out = bytes(buf)
    if ext_final:
        try:
            out = extension.extend(out, ext_final,
                                   a.built_by or extension._clickwheelscreen().version_on(orig_full))
            if extension.strip(out) != bytes(buf) or extension.verify(out) != ext_final:
                fail('verification failed: the extension does not strip back to the result')
        except extension.ExtensionError as e:
            fail(f'could not build the extension: {e}')
        if detect(out) != detect(bytes(buf)):
            fail('verification failed: the result with the extension is not recognised as this model')
    result = all_states(bytes(buf), patches)
    for n in ext_names:
        result[n] = 'applied' if n in ext_final else 'original'
    expect = {n: ('custom' if n == 'logo' and a.logo_image else 'applied') if n in wanted
              else 'original' if n in removed else states[n] for n in patches}
    for n in ext_names:          # (the extension is always built again, so a kept one is current now)
        expect[n] = 'applied' if n in ext_final else 'original'
    if result != expect:
        fail(f'verification failed: patch states after the build are {result}, expected {expect}')
    result_stock = (hashlib.sha256(buf[start:start + length]).hexdigest() == stock) if stock else None
    layout_change = bool(ext_final) != bool(ext_have)

    previews = {}
    if a.preview:                       # what the iPod will show: the decrypted pictures of the result
        os.makedirs(a.preview, exist_ok=True)
        for n, p in patches.items():
            r = result_picture(bytes(buf), p)
            if r:
                previews[n] = os.path.join(a.preview, f'{n}.bmp')
                write_bmp(previews[n], *r)
    sha = hashlib.sha256(out).hexdigest()
    # What will be written to the iPod: the sectors (512 bytes; 2048 on the 5.5G, as write_sectors
    # writes them) in which the input and the output differ. A layout change (extension switched on or
    # off) moves the images after osos: only counted then.
    sec = sector(out)
    written = [o for o in range(0, len(out), sec) if orig_full[o:o + sec] != out[o:o + sec]] \
        if not layout_change else []
    if layout_change:
        nblocks = sum(1 for o in range(0, len(out), 1 << 16) if orig_full[o:o + (1 << 16)] != out[o:o + (1 << 16)])
        say(f'layout: the extension is switched {"on" if ext_final else "off"}: the images after osos move '
            f'(about {nblocks * 64 // 1024} MiB to write)')
    report.update({'extension_result': sorted(ext_final), 'layout_change': layout_change, 'warnings': warnings,
                   'stored_checksum': struct.unpack_from('<I', out, CHK_OFF)[0]})
    report.update({'previews': previews,'aupd_reflash': bool(flag) and buf[flag:flag + 4] == b'\0\0\0\0' and orig[flag:flag + 4] != b'\0\0\0\0',
                   'applied': wanted, 'removed': removed, 'exact': a.exact, 'result_states': result,
                   'result_stock': result_stock, 'new_checksum': new_chk, 'plan': a.plan, 'output': None if a.plan else a.output,
                   'output_sha256': sha, 'sectors': written, 'sector_size': sec,
                   'changed_bytes': len(diff), 'changes': change_runs(orig, buf, diff)})
    if not a.plan:
        for n, data in save_originals:          # before a custom picture replaces Apple's for the first time
            try:
                save_original(originals[0], model, n, patches[n], data)
            except OSError as e:
                fail(f'cannot save Apple\'s original picture ({originals[0]}): {e.strerror or e}')
        with open(a.output, 'wb') as f:
            f.write(out)
        os.chmod(a.output, 0o444)
        with open(a.output + '.sha256', 'w') as f:
            f.write(f'{sha}  {os.path.basename(a.output)}\n')
    if JSON:
        print(json.dumps(report))
        return
    print(f'\n{"plan (nothing written)" if a.plan else "built"}: applied {", ".join(wanted) or "nothing"}'
          + (f'; removed {", ".join(removed)}' if removed else ''))
    if result_stock is not None:
        print(f'osos  : result is {"identical to" if result_stock else "different from"} Apple\'s stock image for this build')
    print(f'osos checksum 0x{chk:08x} -> 0x{new_chk:08x} (at 0x{CHK_OFF:x})')
    print(f'{len(diff)} bytes changed:')
    for i in diff[:64]:
        print(f'  0x{i:06x}: {orig[i]:02x} -> {buf[i]:02x}')
    if len(diff) > 64:
        print(f'  ... and {len(diff) - 64} more (between 0x{diff[64]:06x} and 0x{diff[-1]:06x}; --json lists them all)')
    if not a.plan:
        print(f'wrote {a.output}\nsha256 {sha}')

if __name__ == '__main__':
    main()
