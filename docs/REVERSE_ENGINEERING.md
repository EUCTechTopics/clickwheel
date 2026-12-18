# Reverse-engineering notes: iPod 4G firmware 3.1.1

How the two patches were found, and the structures you need to extend them. Offsets are into the
`osos` image unless marked *partition*. Partition offset = `osos` offset + `0x4600`.

## Firmware partition layout

| What | Where |
|---|---|
| Header magic `]ih[` | partition `0x100` |
| Directory offset / format version | partition `0x104` (u32 = `0x4000`), `0x10A` (u16 = 3) |
| Directory (format 3 adds `+0x200` to every offset) | partition `0x4200` |
| Entry layout (40 bytes, LE) | dev[4] type[4] id devOffset len addr entryOffset checksum version loadAddr |
| `osos` (main OS) | devOffset `0x4400` → partition `0x4600`, length `0x356F14`, checksum at partition `0x421C` |
| `aupd` (updater) | partition `0x35B800`. Its stored checksum isn't a plain byte sum (same on stock); it isn't checked at boot |

The image checksum is the 32-bit sum of all bytes of the image.

## Memory map

- Code is linked for address 0, so code pointers equal `osos` offsets. The image is loaded at `0x10000000`.
- The initialised data section is addressed in RAM as **`osos` offset + `0x10062200`**.
  Example: the opcode spec table lives at `osos+0x331C44` and is referenced as `0x10393E44`.

## Strings

UI strings are stored per language as NUL-terminated, 4-byte-aligned ASCII. The English block
starts at `osos+0x1B3400`. Code doesn't point at them directly; they're resolved through resource
records. That's why same-length in-place swaps (patch 1) are the safe way to rename things.

Each category name appears five times in the English block: the Music menu, "All …", the
main-menu settings checklist, the main-menu item list, and the shuffle/settings list. "Genres" and
"Composers" (patch 3, `--producers`) follow the same pattern on both the 4G and the 5G. Use
`patch.py --find "Text"` to list occurrences and slot sizes (the NUL padding after a string). A
shorter replacement must be NUL-terminated within that slot, and a longer one doesn't fit.

## Music library (native code)

Internal category numbers (from the keyword array built at `0x6D43C`):

| 0 | 1 | 2 | 3 | 4 | 5 | 6 |
|---|---|---|---|---|---|---|
| playlist | genre | artist | composer | album | song | now playing |

| Function | Address |
|---|---|
| select(category, index) dispatcher | `0xC60E4` |
| select playlist / genre / artist / composer / album / song | `0xC66B8` / `0xC5FFC` / `0xC560C` / `0xC593C` / `0xC5430` / `0xC6AB8` |
| build list: genre / artist / composer / album / song | `0xE1808` / `0xE0498` / `0xE0C28` / `0xE033C` / `0xE2D40` |
| count per category (generic query `0x4A1D0`) | artist `0x7157C`, composer `0x71680` |

Library object fields: per-category selected index at `+0x1824` and up (genre `+0x1834`,
composer `+0x182C`). The "last selection" byte at `+0x18A5` holds `2 × category + (specific ? 1 : 0)`.
Selecting a composer doesn't clear the genre selection, which is why patch 2 keeps the label
filter.

## Script engine

Much of the UI logic is bytecode for a small JavaScript-style VM (SpiderMonkey-derived opcodes):

| What | Where |
|---|---|
| Interpreter main switch (128 opcodes) | `0x8FA90` |
| Opcode spec table (4 bytes per opcode: length in low nibble of byte 0, format in u16 at +2) | `0x331C44` |
| Script function offset table (619 entries, u32) | `0x1B5954` |
| Bytecode base | `0x1B6300`; every function starts with a u16 LE code length |

Useful opcodes: `0x3B` NAME (u16 BE operand), `0x35` GETPROP, `0x39` PUSHOBJ, `0x3A` CALL (argc),
`0x3C` NUMBER, `0x3E`–`0x43` 0/1/null/this/false/true, `0x58` UINT16 immediate, `0x54` push argument,
`0x06`/`0x07`/`0x08` goto/ifeq/ifne (signed 16-bit relative), `0x02` POPV, `0x05` RETURN.

**Global script functions are named `0x737 + function index`.** For example, `NAME 0x83B` is function #260.

### Native method binding

- Method descriptors: `0x1E03D4`, 376 × `{u16 property, u8 argc, u8 flags, u32 signature}`.
- Native functions: `0x1DFDF0`, 376 × u32. The call bridge is at `0x951C8`.
  Ordinary methods index the table at `*0x1E03D0` (`0x1DFE48`, i.e. +22 entries) with
  `descriptor − class.base`.
- For the music library class, the net mapping is **native index = descriptor index + 15**.
  This was validated by matching argument counts. Script property numbers:

| Property | Native | Property | Native |
|---|---|---|---|
| `0xE7` | select playlist | `0xFB` | set root category |
| `0xE8` | select artist | `0xFC` | build artist list |
| `0xE9` | select composer | `0xFD` | build composer list |
| `0xEA` | select album | `0xFE` | build album list |
| `0xEB` | select genre | `0xFF` | build genre list |
| `0xEE` | play | `0x100` | build song list |
| `0xEF` | select song | | |

### Browse handlers (script functions)

| Category | Open list | Select item → opens next |
|---|---|---|
| composer | #236 (global `0x823`) | #239 → `0x82A` (albums) |
| album | #243 (`0x82A`) | #246 → `0x81A` (songs) |
| artist | #260 (`0x83B`) | #262 → `0x82A` (albums) |
| genre | #266 (`0x841`) | **#268 → `0x83B` (artists)** |

The genre "item picked" handler (#268) is:

```
NAME 0x9AD; GETPROP 0xEB; PUSHOBJ; ARG 0; CALL 1      ; library.selectGenre(index)
NAME 0x76B; PUSHOBJ; UINT16 0x3300; UINT16 0x331E; CALL 2
NAME 0x83B; PUSHOBJ; ARG 0; CALL 1                    ; openArtists(index)
```

**Patch 2** changes the operand of the last `NAME` from `0x083B` to `0x0823` (open Composers). That's
one byte at bytecode `0x4C58` = `osos+0x1BAF58` = partition `0x1BF558`. The Music menu's own Artists
(#259) and Composers (#237) entries call the openers separately and aren't affected.

## Tooling

The analysis used [Capstone](https://www.capstone-engine.org/) (ARM mode) for disassembly, plus a
small bytecode disassembler driven by the opcode spec table. To extend the patches, the useful
moves were:
1. map native functions by tracing a known feature (e.g. the Notes `ipod:music?` link parser),
2. map script properties to natives through the descriptor table,
3. read the per-category handler blocks in the bytecode.

## iPod Video (5G) port

The 5G firmware in the user's backup uses the same image format and the same script VM (identical
opcode spec table at `osos+0x6BC140`). Offsets below are `osos` offsets (partition = `+0x4600`).

| What | 5G |
|---|---|
| `osos` length / stock checksum | `0x735A00` / `0x2C7C48F3` |
| Other images | `rsrc`, `aupd`, `hibe` (hibernation image at partition `0xD40C00`, contains data) |
| English strings | around `0x4B1000` |
| Script function table | `0x4B47D8`, 1065 × u32 (count field `0x428` just before it) |
| Bytecode base | table end + 8 = `0x4B5884` (the 8 bytes are u32 `0x10F79`, u32 `0x30000`) |
| Global name of function *i* | `0xF79 + i` |
| Library object / UI command base | name `0x13A4` / `0x6380` |

The name offset was found by scoring every candidate offset on how well call argument counts
match the callee's argument use; the same method returns `0x737` on the 4G, and `0xF79` also
appears in the 8 bytes after the table.

| Category | Open list | builds with | Item picked → opens |
|---|---|---|---|
| artist | #240 (`0x1069`) | `0x125` | #242 → `0x1054` (albums) |
| composer | #211 (`0x104C`) | `0x126` | #214 → `0x1054` (albums) |
| genre | #246 (`0x106F`) | `0x12B` | **#248 → `0x1069` (artists)** |

#240 and #211 are identical except for the list they build. The 5G composer patch changes the
operand of #248's last `NAME` from `0x1069` to `0x104C`: one byte at `osos+0x4BA8FA`
(partition `0x4BEEFA`), `69` → `4C`.

## Now Playing: the composer of the playing track (iPod Video, 2026-12-05)

For Browse Composer in the Now Playing menu (`--npmenu`; artist and album come from iPod Enhanced).
The music screen (class 33) has one select method per browse category, next to each other in its
member-pointer records:

| Selector | Record | Method | Selection | Query setter | Filter | Mode (all / one) |
|---|---|---|---|---|---|---|
| `0x10F` artist | `0x4FCD68` | `0x1E969C` | `+0x3F0` | `0xB2620` | `+0x228` | 4 / 5 |
| `0x110` composer | `0x4FCD70` | `0x1EA5EC` | `+0x3F4` | `0xB26CC` | `+0x428` | 6 / 7 |
| `0x111` album | `0x4FCD78` | `0x1E8E04` | `+0x3F8` | `0xB25A8` | `+0x628` | 8 / 9 |
| `0x112` genre | (`0x4FCD80`) | `0x1E8E80` | `+0x3FC` | `0xB2810` | `+0x28` | 2 / 3 |

Which track field is the composer: the track filter `0x1142A8` compares each of the query's four
name filters with its own field getter (through `0x91C7C`): `+0x28` with field `+0x40` (genre),
`+0x228` with `+0x2C` (artist), `+0x428` with **`+0x3C`** (composer), `+0x628` with `+0x34` (album).
The copy-out getter for `+0x3C` is `0x9F9D4` (the counterpart of `0x9F8F0` artist and `0x9F8A4`
album). Composer and artist names share the database's string pool (`+0xE0`; albums `+0x138`).
Apple's own composer path is script 4175: selector `0x110` with the row, then script 4180
`(0x6380, 0x63AE)`, the albums opener that skips to the songs when there is one album; Browse
Composer opens the Albums screen (4184) directly, like iPod Enhanced's Browse Artist. Checked in the
emulator (`tests/native/`): the filter, mode and album list for a composer, then the songs.

Browse Label (genre) uses the fourth record, `0x4FCD80` (`0x1E8E80`). The genre field is `+0x40`
(getter `0x9FB8C`, string pool `+0x190`), the list count `0x9DF94` (array `+0xC3C`, count `+0xC44`;
name at a row `0x9CE04`). Apple's setter `0xB2810` copies the row's name into `+0x28`, stores the
index at `+0x0C` and drops the artist (`0xA34B8`), composer (`0xA3504`) and album/song lists. When
the label's row is found, Browse Label calls that setter itself; otherwise it sets the filter and
makes the same calls. It then runs what script 4209 (a label picked) does after its selection, so
it follows the label switches: Artists (4201), Composers (4172, `--composers`) or the label's
albums (4180 with the title arguments, `--albums`; its `0x108` reset before the selection is done by
the browse's source reset). In the emulator, Browse Label leaves the same filters, indexes, row, mode
and matching tracks as Apple's own pick from the Labels list, for all three.

## Browse lists and sort order (iPod Video)

Found for the catalog patch (`--catalog`), 2026-12. Offsets are `osos` offsets; the code runs at
`0x10000000`, while tables of code pointers use addresses from 0 (the image is also mapped there).

**Sorted lists.** The playlist reader (`0xD6DE8`) reads each `mhod 52` with `0xF426C`: the sort
number goes through `0x10A15C` to a *slot* (types 0–37 are known; Finder writes 3, 4, 5, 7, 18, 29,
30, 31, 35, 36; e.g. 4 → slot 6, 24 → slot 0x24), the list must have one entry per track, and it's
kept at playlist `+0x2FC + slot × 4`. Per slot a playlist also has `+0x174` and `+0x3C0` (derived
lists, built on demand, also by the firmware's own sorter `0x1120BC`/`0x10FEB0` when Finder's list is
missing), and `+0x494` (the `mhod 53` jump table). `0x9FE40(slot)` gives the field mask a slot sorts by
(slot 6 = album `0x2`, 5 = title `0x1`, 7 = artist `0x4`, 9 = genre `0x40`); those masks drive
re-sorting after a track changes (`0xFC794`).

**Browse lists.** `0xD080C(db, …, field)` builds the item list for a menu: it picks the slot for the
field (album `2`/`0x80000000` → `mov r1, #6` at `0xD088C`; artist → 7, genre → 9, composer → `0x18`,
title → 5), walks the playlist in that order (`0x9C8E4`), keeps the tracks that match the current
selection (`0x1142A8`) and caches the result per field (albums at db `+0xC60`, cleared by `0xA3450`
when a selection changes). The selection is kept as names in the database object: label/genre at
`+0x28` (u16 length, then the name; set by `0xB2810`, length 0 = All), artist `+0x228`, composer
`+0x428`, then `+0x628`, `+0x828`, `+0xA28`.

**Song lists** (e.g. a label's *All* albums: its songs) take their slot from the category switch
`0xA00D0` (db `+0xC34`, set by setRoot / `0xB4038`): category 3 → slot 6, and so does what plays from
them (the play queue, `0x1960B0`). Its callers expect `r1`–`r3` unchanged (one keeps `r3`).

**Script → native code.** Method descriptors at `0x4FD8B0` (695 × `{u16 property, u8 argc, u8 flags,
u32 signature}`), class records at `0x4FEE68` (34 bytes; the music library is class 33: properties
`0x107`–`0x196`, descriptor base 155 at `+0x1C`, `+0x1E` = 7). The call bridge `0x1208A0` takes static
functions from `0x4FD7D8` and methods from a table in RAM (`0x10821690`, 8-byte `{function, this
adjustment}` pairs, index = `+0x1C` − `+0x1E` + method number = 148 + property − `0x107` for the
library) that `0x25AEA0` fills at startup (not 1:1 from `0x4FC9E0`: emulate it). Library methods:
`0x110`/`0x111`/`0x112` select composer/album/genre (`0x1EA5EC`, `0x1E8E04`, `0x1E8E80` → `0xB2810`),
`0x124` setRoot (`0x1E7628`: browse category 0–6 via `0xB4038`, reversed flag via `0xB4030`), `0x128`
item count (`0x1E7728` → `0x9DE88` → `0xD080C` with field 2). The category is read only by
`0xA00D0`, which the play queue uses, not the menus.

**Tests on the device that ruled things out** (patched code that changes nothing visible is not on
the menus' path): the five callers of `0x156BF0`, the category switch `0xA00D0`, the direct slot-6 read
in `0x94440`. Re-sorting Finder's list 4 alone changed every album menu, which pointed at the slot.

**Code space.** The image's tail after the `55AA55AA` end marker (`0x7358C4`–`0x735A00`) is padding
that nothing refers to; RAM variables start at `0x10800000`, so code placed there stays intact
(device-tested with experiments before `--catalog`).

**Label → albums** (`--albums`): #248 rewritten in place (same 66 bytes, same `if` distance):
`library.0x108()` (reset the selections; #221, the Music menu's Albums, calls it before the album
opener #219), `library.0x112(index)`, `#219(0x6380, 0x63B0)`. Functions in the script blob have an
8-byte header before their length (name, argument count, variable count, stack depth); the function
table points at the length. The blob isn't referenced directly by the code, so functions are
rewritten in place rather than moved.

## iPod nano (1st gen) port

The user's nano (USB product `0x120A`, 4 GB) has a 64 MiB partition with 512-byte sectors, laid out
like the 5G's: `osos` at `0x4600` (`0x54EF30` bytes, version `0xC009`, checksum `0x1F75B246`), `rsrc`
(16 MiB), `aupd` at `0x1553A00`, `hibe` at `0x15D8E00`. Same script VM (opcode spec table at
`osos+0x522570`, identical to the 5G's).

| What | nano |
|---|---|
| English strings (partition) | "Genres" `0x3209D4`, `0x3219A8`, `0x324406`, `0x3245C8`, `0x324A34`; "Composers" `0x3209DC`, `0x32198C`, `0x3243F6`, `0x3245BC`, `0x324A68` (French and Dutch blocks before them) |
| Script function table | `osos+0x32089C`, 809 × u32, trailer u32 `0x10E93`, u32 `0x30000` at `osos+0x321540` |
| Global name of function *i* | `0xE93 + i` |
| Library object | name `0x11C1`; select props artist `0x101`, composer `0x102`, album `0x103`, genre `0x104`; set root `0x116` |

| Category | Open list (builds) | List descriptor → `setRoot(n)` | Item picked (UI cmd) → opens |
|---|---|---|---|
| artist | #236 `0xF7F` (`0x117`) | #237 → 1 | #238 (`0x63A4`) → `0xF6A` albums |
| composer | #207 `0xF62` (`0x118`) | #209 → 2 | #210 (`0x63A5`) → `0xF6A` albums |
| album | #215 `0xF6A` | | #220 (`0x63A6`) → `0xF5A` songs |
| genre | | | **#244 (`0x63A7`) → `0xF7F` artists** |

The composer patch changes #244's last `NAME` from `0x0F7F` to `0x0F62`: partition `0x32A7B8`, `7F` → `62`.
The volume-cap getter is byte-identical to the 5G's (object `0x10731DAC`) at `osos+0x24C28`; its caller
at `osos+0x317CC` does `cmp r0, #0; moveq r0, #256; movne r0, #216`. Patch `01 00` → `00 01` at
partition `0x29230`. The boot logo: aupd decrypts with the RC4 method (key from its 512-byte security
block, byte sum = checksum `0x0483 5EDD`); its 28-byte `LoGo` header and 62×78 pixels (partition
`0x1593724`) are the 5G's stock logo, byte for byte. Pictures in the nano's osos use format `0x2565`
(not the 5G's `0x565`); its only 100×100 picture is a check mark, so the "Do not disconnect" picture
was not identified. All nano patches were tested on the user's device (2026-11-27).

## iPod photo / iPod color port (firmware 1.2.1)

Ported without a device dump: Apple's updater `iPod_11.1.2.1.ipsw` (identical to `iPod_5.1.2.1`,
manifest `FamilyID 5`, `BuildID 0x04218000`) contains `Firmware-11.4.2.1`, which is laid out exactly
like the partition: `]ih[` header, directory at `0x4200`, `osos` at partition `0x4600`. On the device,
`patch.py --photo --check` compares the user's `osos` with the stock image's SHA-256
(`9321189b…c6fadc`) and, more importantly, checks every patch location byte for byte.

| What | iPod photo 1.2.1 |
|---|---|
| `osos` length / stock checksum | `0x523514` / `0x1DE43EC5` |
| Other images | `aupd` at partition `0x527E00` (no `rsrc`, no `hibe`) |
| English strings | around `osos+0x26D000` (French and Dutch blocks before it also contain "Genres") |
| Opcode spec table | `osos+0x501AE0` (identical to the 4G's) |
| Script function table | `osos+0x26FBF8`, 712 × u32, followed by u32 `0x108DB`, u32 `0x30000` |
| Bytecode base | table end + 8 = `0x270720` |
| Global name of function *i* | `0x8DB + i` (the low bits of the `0x108DB` trailer, as on the 4G `0x10737` and 5G `0x10F79`) |
| Library object | name `0xBB1`; select props are the 4G's `+5` (artist `0xED`, composer `0xEE`, album `0xEF`, genre `0xF0`) |

How the table was found: the 4G and 5G both end their function table with `u32 0x10000 + name base`,
`u32 0x30000`. Searching for that pair finds one long ascending offset table in the Photo image.
The same scan, with the 4G's known table, reproduces every 4G value in this document.

Browse handlers (the "item picked" handlers are found with one pattern, which also finds the
4G `#268` and 5G `#248` handlers at their documented offsets):

| Category | Open list (builds) | List descriptor → `setRoot(n)` | Item picked (UI cmd) → opens |
|---|---|---|---|
| artist | #273 `0x9EC` (`0x101`) | #274 → 1 | #275 (`0x3318`) → `0x9D9` albums |
| composer | #246 `0x9D1` (`0x102`) | #248 → 2 | #249 (`0x3319`) → `0x9D9` albums |
| album | #254 `0x9D9` (`0x103`) | #258 → 3 | #259 (`0x331A`) → `0x9C8` songs |
| genre | #279 `0x9F2` (`0x105`) | #280 → 0 | **#281 (`0x331B`) → `0x9EC` artists** |

The list descriptors pass the script category to the library's set-root method (prop `0x100` here,
`0xFB` on the 4G): genre 0, artist 1, composer 2, album 3. That, and the chain
opener → descriptor → picked handler (same as the 4G's #236 → #238 → #239), identifies #246 as
"open Composers". The composer patch changes the operand of #281's last `NAME` from `0x09EC` to
`0x09D1`: one byte at `osos+0x275A88` (partition `0x27A088`), `EC` → `D1`.

String offsets (partition): "Genres" `0x27176C`, `0x271D88`, `0x2735E2`, `0x2737C4`, `0x273DA0`;
"Composers" `0x271774`, `0x271D6C`, `0x2735D2`, `0x2737B8`, `0x273DD4`. A full build changes 7
sectors (`0x4200` for the checksum, the rest inside `osos`).

## Pictures in the firmware

Pictures are stored uncompressed inside `osos`, each with a small header followed by the pixels.

- **iPod 4G and iPod photo** (20-byte header): `u32 height`, `u32 width`, `u16 row bytes`
  (`(width*bpp+31)/32*4`), `u16 bits per pixel`, `u32 0`, `u32 data length` (= height × row bytes).
  1- and 2-bit pictures put the leftmost pixel in the highest bits; value 3 is black. The photo's
  pictures are mostly 16-bit RGB565, little-endian. The 4G firmware 3.1.1 has 94 pictures, the photo
  1.2.1 has 171.
- **iPod Video** (28-byte header): `u32 format` (`0x565` RGB565, `0x1444` ARGB4444, `0x4`, `0x2`),
  `u16 row bytes`, `u16 bits per pixel`, `u32 0`, `u32 0`, `u32 height`, `u32 width`, `u32 data length`.
  403 pictures. The `rsrc` image is a FAT16 volume (`IPODRESOURC`) with only fonts and VideoCore
  files.
- **Apple logos found:** 4G: grey 84×100 2-bit at osos `0x1A88C0` (partition `0x1ACEC0`; stock pixels have
  the leaf in the first rows). **Tested on a device: flipping it does not change the boot logo**, so the
  4G boot logo isn't this picture), plus black 44×52, 36×36 and 30×36 ones. Photo and Video: only a small blue "aqua" apple
  (51×62). Neither has a large boot-logo picture anywhere in the firmware partition, so their boot
  logo is probably drawn by the bootloader in flash.
- Flipping a picture upside down = reversing its rows: same size and same osos checksum (the bytes
  are only rearranged).
- **iPod photo boot logo (`--logo`)**: iPodWizard lists it as picture index 179, ID 9, 78×100, 16-bit,
  type 2. It is **not** in `osos`: it sits in the `aupd` image (the flash/bootloader updater,
  partition `0x527E00`, `0x10EED4` bytes), which is encrypted (8.0 bits/byte, incompressible).
  Comparing a dump before and after an iPodWizard flip changed only bytes `0x5DDB22`–`0x5E1778`
  (10,560 bytes, 31 sectors), nothing else, not even the aupd checksum field (`0x0BC4E5D1`, which is
  not a plain byte sum of the stored data). The XOR of the two versions is row-symmetric for 156-byte
  rows (78 × 2) and 100 rows starting at `0x5DDAB4` (a few bytes earlier also fit, because the edges are
  equal), so the encryption is a position-based XOR stream. A third dump, with a custom picture put on
  with iPodWizard from a known 24-bit BMP, gave the key: iPodWizard converts 24-bit colour as
  `value * 31 // 255` (red, blue) and `value * 63 // 255` (green); with that, key = ciphertext ^ picture
  at `0x5DDAB4`, consistent with all three dumps, and the decrypted stock picture is the glossy Apple.
  The key is `scripts/patchdata/photo_logo.key`. The aupd checksum field (`0x4244`) is the byte sum of
  the decrypted aupd: the custom picture moved it by exactly the change in the pixel byte sum
  (−1,155,065), and a row flip leaves it unchanged. `patch.py` only uses the key when the rest of aupd
  (logo bytes zeroed) has the known sha256. `patch.py` accepts the region only when its sha256 is exactly the stock or
  the flipped version. `write_fd.py` lets a write reach into `aupd` only when a sector there differs
  and refuses any other area.
- **The aupd "flashed" flag**: writing a changed `aupd` alone does nothing (tested: the partition was
  byte-identical to the iPodWizard dump and the logo stayed upright). The aupd directory entry's u32 at
  +8 (partition `0x4230` on the photo) is 0 in every Apple updater file (`Firmware-5.4.2.1`,
  `Firmware-10.3.1.1`, `Firmware-20.6.3`) and 1 on every iPod dump: the iPod flashes `aupd` into its
  boot ROM when it finds 0, then sets 1. `patch.py` resets it whenever a build changes `aupd`, and
  `--reflash` resets it on its own. Tested on a device: with the flag at 0 the iPod flashed
  aupd at the next start and showed the flipped logo.
- **Custom pictures in osos (`--dnd`)**: iPodWizard's picture index is the 0-based order of the
  picture headers in osos (index 97 on the photo = the 100×100 *Do not disconnect* sign at partition
  `0x247A08`, top row first, RGB565 LE). osos pictures are not encrypted, so a custom picture is a plain
  pixel replacement plus the osos checksum. BMPs are bottom-up unless their height is negative.
  iPod Video: the same 100×100 picture (same sha256 as the photo's) has a 28-byte header at partition
  `0x496918` (pixels `0x496934`). iPodWizard calls it index 372, but a raw scan of 5G header-shaped
  records finds it as the 375th (two extra matches before it), so the offset is pinned, not the index.
- **iPod Video boot logo (`--5g --logo`)**: iPodWizard picture index 417 (the osos has ~400
  pictures; iPodWizard lists the decrypted aupd pictures after them). aupd: partition `0xC3A400`,
  `0x106400` bytes, encrypted; rsrc lies between osos and aupd, hibe after it (`0xD40C00`). A dump
  before and after an iPodWizard flip differs only in `0xCF9E5C`–`0xCFC3AB` (9,552 bytes, rows of 124
  bytes) and in aupd's directory entry: the checksum (`0x426C`: `0x0B19DB1C` → `0x0B1A3B5C`) and the
  u32 at `0x4274` (`0xFFFFFFFF` → `0x10000000`, apparently written by the iPod after flashing; the
  patch leaves it alone). The aupd "flashed" flag
  is at `0x4258`. `write_fd.py` lets a write reach to the end of aupd (rsrc is only read back) and
  refuses anything at or beyond hibe. Tested on a device through Clickwheel in both directions.
- **iPod Video volume limit (`--5g --volume`)**: from a community HxD guide (search
  `08009fe5940090e5`, second hit, `01 00` → `00 01`). The hit is a getter at osos `0xA0348`:
  `ldr r0, =0x108710DC; ldr r0, [r0, #0x94]; and r0, r0, #1; bx lr`, called from 2 places; bit 0 of
  that flags word means "volume is capped". `00 01 00 E2` is `and r0, r0, #0` (immediate 0, rotation
  1), so it always returns 0. The first hit (osos `0x9F0F8`) is a sibling getter `and r0, r0, #6` for
  other flags. Its caller sets the player's maximum volume: `moveq r0, #256` / `movne r0, #216`.
  The 4G and photo have the same code, compiled for ARMv4 (`mov pc, lr` instead of `bx lr`, and 256
  encoded as `#64, ror 30`), so the guide's byte pattern doesn't find it: getter
  `ldr r0, [pc]; ldr r0, [r0, #0x138]; and r0, r0, #1; mov pc, lr` at osos `0x799E8` (4G, object
  `0x1039DA34`) and `0x83278` (photo, object `0x1053C3B4`, with an `and #6` sibling at `0x80940`), each
  with one caller that does the 256/216 choice (4G osos `0xB542C`, photo `0xD05C8`).
- **aupd encryption = RC4 (`aupd_rc4_key`)**: every image starts with a 512-byte security block (the
  sector at the directory's devOffset, before the data); for aupd it hides a 4-byte RC4 key behind 8
  marker words at word offsets `0x5, 0x25, 0x6F, 0x69, 0x15, 0x4D, 0x40, 0x34` (BadBlox's method,
  archived ipodlinux.org wiki page "Flash Decryption"). The RC4 stream starts at the first data byte.
  Checked: on the photo the derived key (`0xA305E474`) reproduces `photo_logo.key` exactly; on the
  Video (`0xDB3B26C9`) the decrypted aupd starts with ARM vectors and its byte sum is the stored
  checksum. Video logo: aupd offset `0xBF9EC` holds a 28-byte header (`oGoL` = "LoGo" byte-reversed,
  0, u16 height 78, u16 width 62, u16 row bytes 124, u16 52, 0, u32 length 9,672, u32 0), pixels follow at
  `0xBFA08` (partition `0xCF9E08`), RGB565 LE, top row first: a white apple on black. Until 2026-11-27
  `patch.py` started 4 bytes early (24-byte header): pictures were shifted 2 pixels left and each row's
  first 2 pixels landed at the end of the row above. The upside-down apple hid it (its edge columns are
  black); the mirror showed a stray dot right of the apple, and iPodWizard's export of it matched our
  data shifted by exactly 2 pixels. An old `originals/5g-logo.bin` (old layout) is still accepted. The earlier
  "not row-symmetric" result came from a wrong start offset (the top rows are black, so the diff
  started later) plus iPodWizard's 24-bit round trip, which moves 1,861 pixels by 1 colour step.
  `patch.py` accepts the key only when the header decrypts exactly and the decrypted byte sum equals
  the checksum field.

## iPod 4G 3.1.1: the Video's extension and Now Playing menu hooks (Stage 0, 2026-12-11)

Read-only research on a 4G copy (`JQ5110GYQ8U/ipod.bin`), toward the Now Playing menu and Settings ›
Clickwheel on the 4G. Every hook the Video's `nowplaying.py` / `clickwheelscreen.py` use has a 4G
counterpart (offsets in osos; the 4G's osos starts at partition `0x4600`, length `0x356F14`).

| What | iPod Video 1.3 | iPod 4G 3.1.1 |
|---|---|---|
| Image end (`+0xE8`) | `0x7358C4` (after a `55AA55AA` marker) | `0x356F14` (the osos length; no marker) |
| Startup words: `0x04000000` + image end | `+0x308`, `+0xDEC` = `0x047358C0` | `+0x2E8`, `+0x4A8` = `0x04356F10` |
| Firmware data, never reach it | `0x10800004` (word after `+0x308`) | `0x10390004` (`+0x2EC`; the startup code compares the image end with it): about 228 KB above Apple's image |
| Images after osos | rsrc, aupd, hibe | aupd only (`0x35B600`, `0x109448` bytes); 32 MB partition, 4.6 MB used, last 14 MB empty |
| Resource root | `0x331DA0`: 3, base, 8 tags | `0x1A507C`: 3, base (`+0x34E4`), 7 tags (no Bits) |
| Resources | BMap 403, Menu 40, Str 991, TCmd 1 (272 KB), View 619 | BMap 94, Menu 25, Str 550, TCmd 1 (46.8 KB), View 327 |
| Script functions | 1064 (152–5009) | 616 (154–2460), same bytecode (`nowplaying.script_functions` reads it) |
| App / renderer / music objects | `0x1392` / `0x1393` / `0x13A4` | `0x099D` / `0x099E` / `0x09AD` |
| App methods | `0x7C` register key, `0x7D` remove, `0x88` push, `0x93` is top | Video − `0x12`: `0x6A`, `0x6B`, `0x76`, `0x81` |
| Renderer methods | `0x9D` background | Video − `0x13`: `0x8A` |
| Keys | hold Center: mode 2, key `0x6F`; wheel `0x57`/`0x58` | the same codes |
| Title / show view | 4020 (`0xFB4`), 3981 (`0xF8D`) | `0x76B`, `0x74A` |
| Background picture | `0x5FBA` | `0x261D` |
| Now Playing activation | 4244 (`0x1094`) | 2015 (`0x7DF`), same structure (`0x7C6`, `0x761(0x7DD)`, background, `0x74A(0x2626)`) |
| Now Playing family (wheel → handler) | 4239, 4248, 4252, 4255, 4256 → 4253 | 2011, 2019, 2026, 2030 → `0x7E9` |
| Settings menu | `Menu 0x6016` (18 rows) | `Menu 0x278D` (15 rows; About row 0, Legal 13) |
| Row layout (40 bytes) | cmd `+12`, cond+label `+24`, arrow `+28` (`0x00085ECC`), label `+32` | cmd `+12`, cond+label `+20`, arrow `+24`/`+28` (`0x25AE`, `8`), label `+32` |
| About | 4023: title, push 4024, 4005(3973) | 1902: `0x76B(0x80, …)`, `APP.0x76(1903)`, `0x75D(0x744)` |
| Toggle row command (Shuffle, Repeat, Clicker) | 4320 | 2155 |
| Settings screen | opener 4305, screen 4306 (`0x9D(0x5FBA)`, `3981(0x6017)`) | screen 2139 (`0x8A(0x261D)`, `0x74A(0x278E)`) |
| Settings view / list / root view | `0x6017` / `0xFFFFFE85` / `0x5E15` | `0x278E` / `0xFFFFFF09` / `0x250D` |

Still to find (Stage 1): the Settings opener script, the Sleep Timer row (string `0xFFFFFF56`), the
picked-label script, and whether the 4G loader checks anything else about osos's length. The Browse rows
and On-The-Go need native code like `actions.c`, researched anew for the 4G (ARMv4, other addresses).

### Stage 2a: what Browse needs on the 4G (2026-12-11, read-only)

The Video's Browse (`scripts/nowplaying/actions.c`) hooks the music screen's four select methods and,
for a negative "operation" from the menu's scripts, browses to the playing song's name. On the 4G:

| What | iPod Video 1.3 | iPod 4G 3.1.1 |
|---|---|---|
| Select methods (scripts) | `MUSIC.0x10F`–`0x112` (artist, composer, album, genre) | `MUSIC.0xE8`–`0xEB` (Video − `0x27`; descriptors 141–144 at `0x1E03D4`, argc 1) |
| Hook points | member records `0x4FCD68`/`70`/`78`/`80` (8 bytes) | native table words `0x1E0060`/`64`/`68`/`6C` (4 bytes; native = descriptor + 15) |
| Apple's select functions `(ui, row)` | `0x1E969C`, `0x1EA5EC`, `0x1E8E04`, `0x1E8E80` | `0xC560C`, `0xC593C`, `0xC5430`, `0xC5FFC` |
| Query | `ui+0x1C` | `ui+0x1C` |
| Selected row in the music screen | `ui+0x3F0`/`3F4`/`3F8`/`3FC` | `ui+0x1828`/`182C`/`1830`/`1834` |
| Mode byte (artist 5, composer 7, album 9, genre 3) | `ui+0x48D` | `ui+0x18A5` (the same numbers; "All" 4 / 6 / 5 or 8 / 2) |
| Reset the browse selections | `0xB29B0(query, 0)` and others | `MUSIC.0xE2` = `0xC6198(ui)`: `0xC6724(query, 0)`, `ui+0x1824` = −1, mode 0 |
| Count (builds the list), its field | `0x9DEC4` … | artist `0x7157C` → `q+0xA90`; composer `0x71680` → `q+0xA98`; album `0x714F8` → `q+0xAA0`; genre `0x7170C` → `q+0xA88` |
| Name of row *i* `(query, i, buffer)` | `0x9CABC`, `0x9CCC4`, `0x9C9FC`, `0x9CE04` | `0x6E60C`, `0x6E774`, `0x6E5D0`, `0x6E81C` |
| Setter `(query, i)` (row → filter, invalidations) | (the Video's code sets the filter itself) | `0xC5594`, `0xC58C4`, `0xC53C0`, `0xC5F78` |
| Filter (UTF-16, length first) | `q+0x228`/`428`/`628`/`28` | `q+0x270`/`470`/`670`/`70` (Video + `0x48`) |
| Query row fields | | `q+0x60`/`64`/`68`/`5C` |
| Invalidations after a filter | `0xA3450` (not album), `0xA36B4`, `0xA376C`, `0xA37A8`; genre also `0xA34B8`, `0xA3504` | `0x91120` (not album), `0x9125C`, `0x9129C`, `0x912C4`; genre also `0x91158`, `0x91190` (the setters call them) |
| Track name getters `(track, buffer)` | artist `0x9F8F0` (`+0x2C`), composer `0x9F9D4` (`+0x3C`), album `0x9F8A4` (`+0x34`), genre `0x9FB8C` (`+0x40`); lookup `0x9F0C4` | artist `0x785F0` (`+0x28`), composer `0x786D4` (`+0x38`), album `0x785A4` (`+0x30`), genre `0x78840` (`+0x3C`); lookup `0x76C90` (every field Video − 4) |

So on the 4G Browse can be simpler than the Video's: reset (`0xC6198`), find the playing song's name in
Apple's list (count, then name of row *i*), and call Apple's own select function with that row, as a
pick from the list does. 

**The playing song** (from the music screen's "%d of %d", string `0x3328`, formatted in its property
function at `0x74ED0`): the count is `0x7179C(query)` = the playing list `query+0x44`, its header `+0x24`,
the halfword at `+0x2E`; the position is `0x6BAB4(query)` + 1: the player `[[query]+4]+0x2A8`, which must hold
the playing list in its first word, then `0x7205C(player, order, 0)` with the order from `0x6BD90`
(the list's byte `+0xE4` bit 0: shuffle 2, else 1; as the Video's `queue+0xEC`). The playing track is
most likely `player+0x20`: Apple's database code passes it to its track-record copy (`0xE1C20`, which
calls all four name getters) at `0xA8F1C`.

Stage 2b: the "player" is the **playing entry**, as the Video's item: `0x7205C(entry, order, 0)` finds
the position with a binary search (`0x652F4`) of the list's order table (`list+0x300` per order, 8-byte
pairs) for the entry's own address; `entry[0]` is the playing list (as the Video's `item[0]` is the
queue), `entry+0x20` the track (as the Video's `item+0x20`). So the playing track is
`[[[query]+4]+0x2A8]+0x20`. Then On-The-Go.

### The menu's selected row on the 4G (2026-12-15)

A list view's record holds at `+20`/`+24` a group and property that keep its selected row: Apple's
Settings list `(0x2B00, 0)`, the Language list `(0x2B00, 0x2863)`, sub-lists such as Clock `0xFFFFFFFF`
(none: the top row). With Settings' value the menu opened on the row last used (on a device: always
"Browse Label"), so the menu's list now has none. A Browse rebuilds the history behind it, so going back
builds the menu again; that copy selects the Browse's row itself:

| What | iPod 4G 3.1.1 |
|---|---|
| Group → object (map at `0x1041A218`, filled by `0xBAC78(obj, group)`) | `0x64A48(group)`; the class records (`0x1E1130`, 34 bytes, 43 classes) hold each class's group: app `0x2380`, renderer `0x2500`, music `0x3300`, settings `0x2780` |
| Method slot | `0x1DFE48` + 4 × (`+0x1C` − `+0x1E` + selector − first selector) of the class record (music `0xE8` → `0x1E0060`, as found before) |
| The renderer | `0x6C280()` (`0x64A48(0x2500)`, class-checked); table `0x23D7C`; `+0x20` the view shown, `+0x24` the list in focus |
| Show a view (`RENDERER.0x99` → `0xDD19C`) | builds the view, then gives focus to its first list (`vt+0x178`), at once |
| Class check | `0x5D4E4(obj, class)` (the object's `vt+0x10`); a list is class `0x1800` (the class id is the view record's `+8`) |
| List (table `0x291A8`) | menu id `+0x1C` (halfword), menu `+0xE8`, row widget `+0x90`; `vt+0x140` = `0xC60AC(list, row)`: the row widget's setter, then the list's `vt+0x14C` |
| Row widget (table `0x22EAC`) | selected row `+0x8C` (`vt+0x11C` = `0x96FBC` reads it); `vt+0x110` = `0xC6070`: clamps to the list's rows (`[list+0x9C]`, `[list+0xA0]`), stores, sets `+0x90` |
| The selected row's fields (`RENDERER.0xA7`/`0xA8` → `vt+0x140`/`+0x144`, `0x704D0`/`0x704B0`) | `0x6BDD4(renderer)`: the focused list's row `0x6CEBC(menu, 0x96FC4(list))` |

### The Music menu order on the 4G (2026-12-15)

The Video's `--musicorder` on the 4G: the same three menus, rearranged in place.

| What | iPod Video 1.3 | iPod 4G 3.1.1 |
|---|---|---|
| Music menu | `Menu 0x5F78`, 10 rows | `Menu 0x25EE` (osos `0x1B1A9C`), 8 rows: Playlists, Artists, Albums, Songs, Podcasts, Genres, Composers, Audiobooks |
| Main menu's music rows | `Menu 0x5E1E` rows 3–11 (no Radio) | `Menu 0x2512` (osos `0x1B1474`, 23 rows) rows 1–8, the same eight |
| Shown or hidden by string id | scripts 3995 / 3993 | 1878 (`SETTINGS.0x153(id)`, then 1877) / 1876 (`RENDERER.0xA1(id, menu 0x2512, show)`) |
| Settings › Main Menu | `Menu 0x6018` rows 1–10 | `Menu 0x278F` (osos `0x1B1E90`, 21 rows) rows 1–8: setting (string id, group `0x2780`) |

### Stage 2d: On-The-Go on the 4G (started 2026-12-11, read-only)

Browse is done and device-tested (Stage 2c). For Add to / Remove from On-The-Go the Video's code calls
Apple's own functions (`0x93504` adds a copy of the playing entry to the On-The-Go playlist, `0x95958` +
`0xAD504` remove it; the playlist is `base+0xCE0`, `base = 0x9BC6C(query)`; `base+0xCA0` gets its
"changed" flag). On the 4G so far:

| What | iPod Video 1.3 | iPod 4G 3.1.1 |
|---|---|---|
| Hold Select (lists) | 4220: `MUSIC.0x16F`, keys, a 1 s timer `APP.0x75(1000, 4219)` | 2127: `MUSIC.0x129`, keys, `APP.0x64(1000, 2126)` |
| The timer's script | 4219: `MUSIC.0x167(true)`, `MUSIC.0x168(false)`, 4052 (keys) | 2126: `MUSIC.0x121(true)` (native `0xCD6D0`: only sets `ui+0x189F`), `MUSIC.0x122(false)` (`0xDE5E8`), 1925 (keys) |

So the add itself happens later, from that flag, in Apple's playlist code: the 4G's counterpart of `0x93504`
(and of the On-The-Go playlist's place) is still to be found, e.g. from the code that reads `ui+0x189F`.

Found (2026-12-15) from the Video's functions' shapes (same code, an older build) and Apple's own 4G "add the
selected row to On-The-Go", `0xB1C0C(query, row)`:

| What | iPod Video 1.3 | iPod 4G 3.1.1 |
|---|---|---|
| The On-The-Go playlist | `base+0xCE0` (`base = 0x9BC6C(query)`) | `query+0x48` (the playing list `+0x44`) |
| Add a copy of an entry `(entry, playlist, 0, 0)` | `0x93504` | `0x47EA4` |
| Remove an entry (tells the player, 'ilpd') | `0x95958` | `0x515E0` |
| The playlist changed ('dlpc') | `0xAD504` | `0xAA490` |
| Is a playlist (tag 'plst' at `+4`) | `0xAD56C` | `0xAA4F4` |
| Entry at index `(list, order, podcast, i)` | `0x9C838` | `0x6E400` |
| Entries (at most 1000) | `[otg+0x28]+0x32` | `[otg+0x24]+0x2E` |
| Saved: a flag | `[base+0xCA0]+0xB76` | `[[query]]+0xB46` (as `0xB1C0C` sets it) |
| Now Playing updated after it | `0x1EA6F8(ui)` | `0xE0DE4(ui)` (as `0xB1BE0` calls it) |
| The selected row flashes | `RENDERER.0xCC(row)` | `RENDERER.0xAF(RENDERER.0xAA())` (scripts 2078 ff.) |

Apple's 4G add takes no lock (the Video's code wraps its changes in `0x17CA6C`/`0x17CA8C`); the 4G's follows
Apple's.

## iPod 1G 1.5: the 4G's scheme, older (2026-12-17)

Firmware 1.5 of the 1st generation has the same resource system and script engine as the 4G (an older
build), so the 4G's work ports: osos offsets below (partition = osos + `0x4400`; the 1G's images start right
at their directory offsets, image directory version 2).

| What | iPod 4G 3.1.1 | iPod 1G 1.5 |
|---|---|---|
| osos | `0x356F14` bytes, marker at `0x356F10` | `0x315AA8` bytes, loaded at `0x28000000`, marker at `0x315AA4` |
| Image end word | `+0xE8` | none (`+0xE8` is code) |
| Startup words `0x04000000` + marker | `+0x2E8`, `+0x4A8` | `+0x450`, `+0x1014` (the startup compares the marker, `0x24C`, and its memory setup `0x122C` reads the image end) |
| Firmware data starts | `0x390004` | `0x347380` (fixed, the memory setup's literal at `0x1388`): the extended osos is `0x338000` |
| Resource root | `0x1A507C`, 7 tags | `0x2B814C`, the same 7 tags (BMap 53, LDTm 1, Menu 14, Str 386, TCmd 1, Type 77, View 186) |
| Scripts | 616 (154–2460), the table's top (first halfword) 2536 | 340 (134–1524), top 1575: the names 1525–1574 are global objects (the app is `0x5F5` = 1525), so new scripts start at 1575 (`merge_scripts` refuses lower ids; device: ids 1525–1527 left the screen dark) |
| App / renderer objects | `0x099D` / `0x099E` | `0x05F5` / `0x05F6` |
| App methods | register `0x6A`, remove `0x6B`, push `0x76` | the 4G's − `0xC`: `0x5E`, `0x5F`, `0x6A` |
| Renderer background / picture | `0x8A` / `0x261D` | `0x7D` / `0x25C7` |
| Title / show view / after push | `0x76B` / `0x74A` / `0x79E` | `0x4CC` / `0x4B2` / `0x4EE` |
| Settings | menu `0x278D`, view `0x278E`, list `0xFFFFFF09` | menu `0x278E`, view `0x259F` (opener 1389, screen 1390), list `0xFFFFFF33` (`+0x5C`), root view `0x250D` |
| About row / plain row | (1902, `0xFF97`) / `+28` = `0x5001` | (1231, `0xFFCA`) / `+28` = `0x3B81` |
| Shuffle / Repeat / Sleep Timer | Settings rows (2155), Clock's Sleep (2160) | Settings rows 2, 3 (1404), Settings' Sleep Timer (1406, `0x27C9`) |
| Now Playing screen / cleanup | 2015 / 2019 | 1313 / 1316 (no control-reset script) |
| Center / Menu keys | Center `0x6F` (its release swallowed by 1888) | Center `0x6F`; Menu `0x6E` (1215 swallows Menu's release; hold Menu = backlight, 1375) |
| Menus | main `0x2512`, Music `0x25EE`, Main Menu `0x278F` | main `0x2512`, Music `0x25A6` (7 rows), Main Menu `0x2791` |
| Label picked → next list | #268 (2115) → `0x83B`; composers `0x823`, albums `0x82A` | 1370 → `0x553`; composers `0x546`, albums `0x54C` |
| Music screen / select methods | `0x09AD`, `0xE8`–`0xEB`, method table `0x1DFE48` | `0x05FD`, `0xD0`–`0xD3` (artist, composer, album, genre), words `0x2164D4`–`0x2164E0` (Apple's `0x5BD10`, `0x5BD84`, `0x5BDF8`, `0x5BE74`); class records 36 bytes, `f[4]=0xE`; method table `0x2162EC` |
| Item picked (title group `0x3300`) | artist 2109, composer 2086, album 2093, genre 2115 | artist 1365 (`0x330F`), composer 1353 (`0x3310`), album 1359 (`0x3311`), genre 1370 (`0x3312`) |
| Playing song / name fields | `actions_4g.c` | list `[query+0x48]`, entry `[[base+4]+0x2AC]` (its `[0]` the list), track at entry `+0x20`; names: artist `0x6F494`, composer `0x6F444`, album `0x6F480`, genre `0x6F46C`; reset `0x5BB2C` (`actions_1g.c`) |
| Home / Now Playing (rebuild) | 1855 / 2012 | 1195 / 1310 |
| Without the slide | 1869 runs a script with `0x99F` true: show view 1866 then returns without drawing | no such flag: show view 1202 animates only when global `0x5F7` is true; Apple's scripts set it false around pushes (1194, 1306, 1471 saves and restores it) |

Built from it and device-tested (2026-12-17): the extension layout, Settings › Clickwheel (its row at the
end of Settings: the 1G keeps saved settings by their row's place there, so a row after About scrambled them),
the Now Playing menu with Apple's own rows (Shuffle, Repeat, Sleep Timer; hold Center = mode 2 of key `0x6F`, as
the 4G; `0x6E` is Menu, its hold Apple's backlight toggle 1375; the 1G scrubs on Center's press, so that press
now arms the release: 1308's handler becomes ARM 1581, the release ENTER 1582 starts Apple's 1324), the Music menu
order, Label → Albums, Songs → Tracks; not yet tested: Label → Composers, the main menu title, Albums → Releases (the 4G's six `Str` entries:
`0x25AB`, `0x27A8`, `0x3309`, `0xFFFFFFA8`, `0xFFFFFFD2`, `0xFFFFFFEE`). Browse (device-tested 2026-12-18): `actions_1g.c` is the 4G's native code with the 1G's addresses (above),
linked at `0x316400`; its scripts 1583–1586 run Apple's item-picked step after it (title, next list), and
PARENTS 1587 rebuilds Home, Now Playing and the menu first, with `0x5F7` false so those screens don't slide
(the 1G still draws them; the 4G's 1869 doesn't). The menu opens on its top row (device-tested 2026-12-18): the opening calls operation
−16 of the album select, whose native code (the 4G's `select_menu_row`) gives the focused list row 0. The 1G's
parts: the renderer is `0x12D030(0x14CCC(0x2500), 0x2500)` (lookup, class check; its table `0x128640`), its
focused list at `+0x24` (setter `0x23B28`, slot `0x16C`), the list class `0x1800` (table `0x12C0C8`), rows'
widget `+0x90`, slot `0x140` = `0x9FFB4` (widget slot `0x110`, then the list's update, slot `0x148`). The 1G's
menu loader (`0x4D590`) passes no menu id, so unlike the 4G the list's menu isn't checked. Coming back from a
Browse list, the menu starts on its top row (the 4G's per-row Back screens aren't ported). On-The-Go needs the 1G's playlist functions.
