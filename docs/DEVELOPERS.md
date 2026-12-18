# Clickwheel: technical guide

For developers. If you just want to change your iPod, download the app: see the
[README](../README.md) or the [website](https://euctechtopics.github.io/clickwheel/).

Clickwheel patches the Apple firmware of click-wheel iPods: the iPod 4th generation, the iPod photo /
color, the iPod Video (5th and 5.5th generation) and the iPod nano (1st generation). An iPod is
changed only through the Clickwheel app. The patcher behind it, `scripts/patch.py`, also works on
firmware files in Terminal, for inspecting and testing: see [Working with firmware files](#working-with-firmware-files).

## The patches

If you use the iPod's *Genre* tag for the **record label**, this makes the menus match:

| | Stock firmware | Patched |
|---|---|---|
| Menu name | Music → **Genres** | Music → **Labels** |
| After picking an entry | Genre → **Artists** → Albums → Songs | Label → **Composers** → Albums → Songs |
| Composers menu (optional) | Music → **Composers** | Music → **Producers** |

The Composers step pairs well with writing only the *main* artist into the **Composer** tag. That
keeps a label's list clean even when tracks credit several artists. If you use that tag for the
**producer** instead, `--producers` renames the menu to match, so the path reads
Label → Producers → Albums → Songs.

All patches are tiny in-place byte changes, and you can pick any combination:

| Flag | What it does | Size |
|---|---|---|
| `--labels` | *Genres* → *Labels* (English menus) | 5 strings |
| `--composers` | Picking a label shows Composers instead of Artists | 1 byte |
| `--albums` | iPod 4G, photo and Video: picking a label lists its albums straight away (instead of `--composers`, which changes the same bytes) | 4G/photo 1 byte, Video 41 bytes |
| `--producers` | *Composers* → *Producers* (English menus) | 5 strings |
| `--tracks` | *Songs* → *Tracks* (English menus, *Shuffle Songs*, *All Songs*, About's count, Shuffle's choice): in place, each "Songs" has 2 bytes of room; Settings › Main Menu's indented one is full, so its indent gets shorter (Video, photo, nano: a no-break space instead of the em space before the word joiner; 4G, 1G: an ordinary space instead of the no-break space; `patch._tracks`). The Video also renames its " Songs " column title. Not yet tested on a device | 9–10 strings |
| `--releases` | iPod Video and 4G: *Albums* → *Releases* (English menus, Shuffle's choice, *All Albums*; the Now Playing menu's *Browse Album*). Longer than Apple's 7-byte slots, so an extension feature (`releases`, bit 17): those `Str` entries (`extension._RELEASES`, each checked against Apple's text) point at new strings in the extension. Tested on a 4G; not yet on an iPod Video | 6 (4G) or 7 (Video) strings |
| `--logo` | iPod photo / color and iPod Video: the boot Apple logo upside down (it lives in the `aupd` image; tested on both) | 15,600 / 9,552 bytes |
| `--logo-image FILE.bmp` | iPod photo / color (78×100 BMP) and iPod Video (62×78 BMP), both tested on a device: your own boot logo instead of the flipped Apple. Apple's logo is saved first (on the iPod and the Mac: see [Apple's original pictures](#apples-original-pictures-on-the-ipod)), so switching it off puts it back, from any Mac. `--logo-image mirror` puts Apple's logo on mirrored left-right instead (in the app: Command-click the switch) | 15,600 / 9,672 bytes |
| `--dnd FILE.bmp` | iPod photo / color and iPod Video: your own *Do not disconnect* picture (100×100 BMP, 16- or 24-bit). The app's switch uses Clickwheel's own drawing, `scripts/pictures/dnd.bmp` (an iPod with its cable, made with AI for this project); Option-click picks your own. Apple's original is saved first (on the iPod and the Mac: see [Apple's original pictures](#apples-original-pictures-on-the-ipod)), so switching it off puts it back, from any Mac. Tested on a device (photo and Video) | 20,000 bytes |
| `--mixes [NAME]` | iPod 4G, photo and Video: the English *Podcasts* menus become NAME (default *Mixes*, at most 8 characters), for your mixes (see [Mixes](#mixes-the-music-database)) | 4 strings |
| `--catalog` | iPod Video (5G and 5.5G): under Labels, albums and their songs (All) in catalog-number order (from the album name, `[AL040]`), with the sorted list Clickwheel adds to the music database (`scripts/catalog_list.py`). Tested on a device | 8 + 108 bytes |
| `--title [NAME]` | All models: the main menu's title *iPod* becomes NAME (default *Music*, at most 7 characters; the app always asks). The string sits in the list *Main Menu, About, Legal, iPod* in an 8-byte slot, so one NUL stays as its end (`'max': 7` in the rename patch) | 1 string |
| `--volume` | All models: removes the built-in (European) volume limit; then raise Settings → Volume Limit. Tested on a device on the iPod Video and the 4G; the photo is untested (needs a European unit: US iPods have no cap). Loud music can damage your hearing | 2 bytes |
| `--musicorder [ORDER]` | iPod Video and 4G: the Music menu in your order. Its 10 rows (Menu `0x5F78`, 5G partition `0x4B394C`, 40 bytes each: label, command, visibility condition) are rearranged in place; any order of Apple's own rows counts as applied. `ORDER` lists the rows to show from `playlists,artists,albums,compilations,songs,podcasts,radio,genres,composers,audiobooks`; rows left out are hidden: they go after the shown ones and the menu's row count (the u32 before its rows, Apple's 10) says how many the iPod shows. Without `ORDER`, all ten with Composers where Artists is. The main menu's nine music rows (Menu `0x5E1E` rows 3–11, 5G partition `0x4B32D8`; shown or hidden by string id through scripts 3995/3993, not by position) follow the same order without Radio, which keeps Apple's place after Speakers. Settings › Main Menu (Menu `0x6018` rows 1–10, 5G partition `0x4B3E30`; each row toggles the setting of its own id) gets all ten in the same order. An iPod where these don't follow yet (an earlier Clickwheel) reads as outdated. The 4G: 8 rows (no Compilations or Radio; Menu `0x25EE`, partition `0x1B60A0`); the main menu's rows 1–8 (Menu `0x2512`, `0x1B5AA0`; shown or hidden by string id through scripts 1878/1876) and Settings › Main Menu's rows 1–8 (Menu `0x278F`, `0x1B64BC`) follow, all eight | up to 1160 bytes |
| `--npmenu [ROWS]` | iPod Video (5G and 5.5G): hold Center on Now Playing for Browse Album / Artist / Composer (Producer with `--producers`) / Genre (Label with `--labels`; opens what picking the label opens: Artists, Composers with `--composers`, its albums with `--albums`), Shuffle, Repeat, Sleep Timer and Add to / Remove from On-The-Go. `ROWS` (comma-separated from `album,artist,composer,label,shuffle,repeat,sleep,otg`; the app's Options…) chooses the rows; without it, the rows on the iPod stay (all, if new). Browsing titles the screen with the name itself. Lives in the extension (below): the first Apply moves the images after osos. Ported from [iPod Enhanced](https://github.com/sd-zhang/ipod-enhanced) (MIT), Browse Composer and Browse Label added. Tested on a device (5G and 5.5G) | extension (~127 KB) |
| `--clicker` | iPod Video (5G and 5.5G): Settings → Clicker cycles On, Off, **Speaker**, **Headphones**. Apple's code has all four, but the cycle stops after Off and the hidden two have their outputs swapped. Found by [iPod Enhanced](https://github.com/sd-zhang/ipod-enhanced) (MIT), checked on our copies. Tested on a device | 9 instructions |

The image checksum is recalculated in every case.

---

## Read this first

- Clickwheel writes to your iPod's **firmware partition**. It checks everything first, reads the
  iPod back after writing, and Apple's original can be put back at any time. You still use it
  **at your own risk**.
- This repo contains **no Apple firmware**. Firmware files come from *your* iPod (the app keeps a
  copy in `~/Library/Application Support/Clickwheel/<serial>/ipod.bin`). `firmware/` and `*.bin` are
  git-ignored: don't commit or share those files.

## Compatibility

| Model | Identified by | Firmware | `patch.py` flag | Tested on a device |
|---|---|---|---|---|
| iPod 4th generation | `BoardHwName: iPod Q21` (e.g. M9282) | Apple **3.1.1** | `--model 4g` (default) | Yes (also with iFlash) |
| iPod photo / color | `BoardHwName: iPod P98` (e.g. MA079) | Apple **1.2.1** (buildID 4.2.1) | `--photo` | Yes |
| iPod Video (5th gen) | 64 MiB `Apple_MDFW` partition | the build whose `osos` image is `0x735A00` bytes | `--5g` | Yes |
| iPod Video (5.5th gen) | 160 MiB `Apple_MDFW` partition (2048-byte sectors) | same `osos` and `aupd` as the 5G | `--55g` | Yes |
| iPod nano (1st gen) | 64 MiB partition and USB product ID 4618 (`0x120A`) | `osos` `0x54EF30` bytes | `--nano` | Yes |

On all models:

| | |
|---|---|
| Format | **Mac-formatted** iPod (has an `Apple_MDFW` firmware partition). Windows-formatted iPods aren't supported. |
| Menu language | **English**. Other languages are left as they are. |
| Patches | `--labels`, `--composers`, `--producers` and `--volume`, in any combination (plus pictures on the photo, the Video and the nano's boot logo) |

The patcher checks the firmware's **content**: structure, image size, checksum, and the exact
original bytes plus surrounding context at every patch location. On anything else (another
firmware version, another model, a corrupt copy) it stops without writing.

---

## The Clickwheel app

A native macOS app (SwiftUI, macOS 14+) for people who'd rather not use the command line. One
window per iPod, like Finder's device page: the changes as switches, an animated iPod that
shows the result, and an **Apply** button. Switching everything off puts Apple's original menus back.
Updates: Sparkle (`Updater.swift`, feed `appcast.xml` on the website; see `docs/RELEASING.md`), off in demo,
snapshot and stills mode.
The switches come in two groups (`PatchID.displayOrder` and `organising` in `Models.swift`): the
changes most people want first, then "For organising your music" (labels, producers, catalog order,
Mixes), a section that's closed until you open it or one of its changes is chosen or on the iPod.

```sh
app/build_app.sh                 # needs Xcode (universal build: Apple Silicon + Intel)
open app/build/Clickwheel.app
```

The app is self-contained: it carries its own copy of `scripts/` and a standalone Python 3
(`app/bundle_python.sh` downloads two pinned [python-build-standalone](https://github.com/astral-sh/python-build-standalone)
builds, checks their sha256 and merges them), so the Mac it runs on needs neither this repository
nor Apple's developer tools. After a change to `scripts/`, rebuild the app
(`CLICKWHEEL_NO_PYTHON=1 app/build_app.sh` is quicker and uses `/usr/bin/python3`).

- **Apply** asks for your Mac password once (macOS's own dialog, `/usr/libexec/authopen`), which
  gives Clickwheel a handle to the firmware partition and nothing else. The app never sees your
  password and nothing runs as root. One approval covers reading and writing and is reused for
  4.5 minutes (macOS keeps it for 5), so the read on connect and an Apply soon after ask once.
  (A privileged helper doesn't help: macOS refuses raw access to removable disks for root daemons,
  even with Full Disk Access; only `authopen` is exempt.) Then it:
  1. checks the iPod and unmounts it (`scripts/write_fd.py prepare`);
  2. reads the firmware partition twice and compares (`scripts/backup_fd.py dump`); once, when the
     first read is identical to the verified `ipod.bin` already on the Mac (its `.sha256` and its
     content both match: that copy was read twice, or written and read back, so the read is proven);
  3. builds your selection from that read with `patch.py --exact`;
  4. writes only the sectors that differ, inside the osos area, and reads them back
     (`scripts/write_fd.py write`, via `write_sectors.apply`). The iPod must still hold what was read.
- **No safety copy in the repository.** The app keeps the iPod's firmware, as last read or written
  and verified, in `~/Library/Application Support/Clickwheel/<serial>/ipod.bin`. Undo means switching
  everything off: `patch.py` holds the original bytes of every change, and for the iPod photo the
  result is checked against Apple's original software. If a write is interrupted, the image is kept
  as `pending.bin` and the next Apply finishes it.
- **Check** (Details ▸ Read from iPod) reads the iPod the same way and shows which changes are on it.
- **The read on connect** doesn't unmount the iPod, so the music database actions (Make Mixes, Prepare
  for Sync, the catalog order) go ahead while it runs (`Store.musicBlocked`: only a firmware stage other
  than the read blocks them). Apply waits for them: it unmounts the iPod.
- Why `authopen`: macOS blocks raw disk access (`dd: /dev/rdiskNs2: Operation not permitted`) for
  commands an app starts with `do shell script … with administrator privileges`, even with Full
  Disk Access. `authopen` is Apple's own tool for opening a device after a password prompt.
- The first time, macOS asks whether Clickwheel may read files on a removable volume. That's for
  `iPod_Control/Device/SysInfo` (model and firmware version).
- **Details & Log** (⌘I, or the ⓘ button) has the technical view: device facts, the firmware copy on
  this Mac, the byte-level diff, partition map and new checksum, and the log of every command (also
  in `~/Library/Logs/Clickwheel.log`).
- **Screenshots** (`site/images/`, used by the README and the website): put a copy of an iPod photo dump in a folder as `ipod.bin`, then
  run, from Terminal (which needs Screen Recording permission), once with `light` and once with `dark`:
  ```
  CLICKWHEEL_APPEARANCE=light CLICKWHEEL_DEMO=/path/to/folder CLICKWHEEL_DEMO_DND=/path/to/100x100.bmp \
    CLICKWHEEL_SNAPSHOT=/path/to/out CLICKWHEEL_SCREENCAPTURE=1 app/build/Clickwheel.app/Contents/MacOS/Clickwheel
  ```
  `off.png` (every switch off) becomes `app-<appearance>.png`, `all.png` (every switch on)
  `all-on-<appearance>.png` and `working.png` `installing-<appearance>.png`. Don't publish screenshots
  of the Startup preview: it shows Apple's logo from the iPod's software. The window is set to 940×730 points for the screenshots and
  put back to its own size before the app quits.
  Add `CLICKWHEEL_DEMO_NAMES=mixes=Mixes,title=Music` so the screenshots show neutral names instead of the
  ones on the dump's iPod (the "Do not disconnect" switch uses Clickwheel's own picture without `CLICKWHEEL_DEMO_DND`).
  Compress them before committing: `pngquant --quality 80-98 --speed 1 --strip --ext .png --force site/images/*.png`
  (`brew install pngquant`; about 70% smaller, no visible difference).
  Without `CLICKWHEEL_SCREENCAPTURE` the window is rendered offscreen: no screen access needed, but
  no window corners or shadow, and dark-mode switches lose their tint.

## Working with firmware files

`scripts/patch.py` builds and inspects firmware **files**; it never touches an iPod. Use it on a copy
of your iPod's firmware, for example the one the app keeps
(`~/Library/Application Support/Clickwheel/<serial>/ipod.bin`; copy it somewhere else first). Python 3
with the standard library is enough.

```sh
python3 scripts/patch.py --photo -i ipod.bin --check                          # which patches are on it ("original" / "applied")
python3 scripts/patch.py --photo -i ipod.bin --labels --composers -o out.bin  # build a patched copy, prints every changed byte
python3 scripts/patch.py --photo -i ipod.bin --labels --plan --json          # what would change, as JSON (the app uses this)
python3 scripts/patch.py --photo -i ipod.bin --exact --labels -o out.bin     # exactly this selection: other patches removed
python3 scripts/patch.py --photo -i ipod.bin --find "Composers"              # read-only string search (for new renames)
```

Use `--model 4g|photo|5g|55g|nano` (or the short `--photo`, `--5g`, `--55g`, `--nano`). A build never
overwrites an existing file. Without `--exact` it only adds patches; with `--exact` every patch you
don't name is put back to its original bytes (the app always builds with `--exact`). For the iPod
photo, the build also says whether the result is identical to Apple's stock `osos` image.

To put a build on an iPod, use the app: it reads the iPod, builds the selection from that read and
writes only the sectors that differ (`scripts/write_fd.py`, via `write_sectors.apply`).

---

## What the patches change

The tables below are for the **iPod 4th generation**; the 5G offsets follow in
[their own section](#ipod-video-5th-gen---5g). Offsets are into the 32 MiB `Apple_MDFW`
partition. The `osos` image (the main OS) starts at `0x4600`.

### `--labels`: rename *Genres* → *Labels*

`47 65 6E 72 65 73` ("Genres") → `4C 61 62 65 6C 73` ("Labels") at:

| Offset | Where it shows up |
|---|---|
| `0x1B7C3C` | Music menu item |
| `0x1B8248` | "All Genres" → "All Labels" |
| `0x1B95F2` | Main-menu settings checklist |
| `0x1B9788` | Main-menu item list |
| `0x1B9B4C` | Shuffle / settings list |

### `--composers`: *Labels* → **Composers**

| Offset | Old | New | Meaning |
|---|---|---|---|
| `0x1BF558` | `3B` | `23` | The genre handler calls *open Composers* (`0x823`) instead of *open Artists* (`0x83B`) |

### `--albums`: a label opens its albums

**iPod 4G and photo:** one byte, where `--composers` changes it: the label handler's last `NAME`
becomes the album opener (4G `#268` → `0x82A`, photo `#281` → `0x9D9`), called as their own composer
handlers call it after selecting a composer. These two filter a list by the *last* selection, so
the label's albums are listed (their Music ▸ Albums calls the opener without any reset).

**iPod nano:** not offered. Like the Video it filters by every selection and resets them first
(`library.0xFA()` in its Music ▸ Albums, `#217`); reset, select the label, the title command and the
opener take 73 bytes, and its label handler (`#244`) has 66.

**iPod Video:**

The label's "item picked" handler (script function #248, see REVERSE_ENGINEERING.md) is rewritten
in place, at the same length (66 bytes): it fetches the picked index as before, calls
`library.0x108()` (which resets the browse selections; the Music menu's Albums entry calls it first
too, so an earlier artist or composer choice can't filter the list), selects the label again
(`library.0x112(index)`), and opens the album list (`#219`, with the title command the label path
already used). The album list then shows the label's albums, in catalog order with `--catalog`.

It changes the same bytes as `--composers`, so the two exclude each other: `patch.py` has
`'replaces': ['composers']` for it, which makes `composers` read *original* while `albums` is on (and
`albums` be judged without `composers`), refuses both at once, and writes what's removed before
what's wanted. The app turns one switch off when the other goes on.

### `--producers`: rename *Composers* → *Producers*

`Composers` → `Producers` (same length) at:

| Offset | Where it shows up |
|---|---|
| `0x1B7C44` | Music menu item |
| `0x1B822C` | "All Composers" → "All Producers" |
| `0x1B95E6` | Main-menu settings checklist |
| `0x1B977C` | Main-menu item list |
| `0x1B9B70` | Shuffle / settings list |

### `--catalog`: a label's albums by catalog number (iPod Video, iPod 4G)

The firmware builds every browse list (albums, artists, …, with the current label/artist/composer
selection as a filter) in one function, osos `0xD080C`, from a playlist's sorted list for the field:
for albums `mov r1, #6` at `0xD088C` picks slot 6, the list Finder writes as sort number 4 (album,
disc, track). The patch replaces that instruction with a call to 8 new instructions in the image's
empty tail (osos `0x7358D0`, zeros after the `55AA55AA` end marker; the firmware's variables start at
`0x10800000`, so this space is never written at runtime):

```
ldrh  r1, [r5, #0x28]     ; the selected label's (genre's) name length: a label is selected?
cmp   r1, #0
ldrne r1, [sp, #0x254]    ; the playlist
ldrne r1, [r1, #0x38C]    ; its sorted list in slot 0x24 (+0x2FC + 0x24 * 4)
cmpne r1, #0
movne r1, #0x24           ; a label and the catalog list: slot 0x24
moveq r1, #6              ; otherwise the album list, as before
bx    lr
```

Song lists such as *Labels ▸ label ▸ All ▸ All* (and what plays from them) take their order from
another place, the category switch `0xA00D0` (browse category → slot; 3 = album → slot 6). Its first
instruction becomes a jump to a second piece (osos `0x7358F0`, 76 bytes) that, for category 3 with a
label selected and the list present, returns slot 0x24, and otherwise does what the switch did. It
saves every register but `r0` (a caller keeps a value in `r3` across the call) and gets the playlist
from `0x9BB98`. Both pieces were run in an emulator (Unicorn) on the built firmware for every case.

The first version of the patch had only the album lists; `patch.py` knows it (`'earlier'` in
`MODELS`), so an iPod with it reads `outdated` instead of not patchable, and Apply updates it.

Slot 0x24 is where the loader puts sort number 24 (osos `0x10A15C`), which Finder never writes.
`scripts/catalog_list.py` adds it to both master playlists (`mhod 52`, same header as Finder's):
every track in order of the catalog number in its album name (`[AL040]` → AL, 40), albums without
one after them by name, and Finder's order (disc, track) within an album. Where Finder writes letter jump tables
(`mhod 53`, right after each list: the iPod Video's databases, not the 4G's), the catalog list gets one too:
per letter its first place and count, the letter being the catalog code's first (`AL040` → A), the albums
without a number one group at the end (letter 0, as Finder's group without a name). Without it the Video
scrolled a label's albums very slowly (device, 2026-12-16); a list written before it reads as out of date. It's written like a Mixes
change (read-back check, a copy of Finder's database on the iPod), so Prepare for Sync removes it with
the rest; after a sync the app adds it again (`mixes.py scan` reports `catalog`). Without the list,
or with no label selected (Albums, Artists ▸ …, Labels ▸ All), nothing changes. How this was found:
`docs/REVERSE_ENGINEERING.md`, "Browse lists and sort order (iPod Video)".

**On the iPod 4G 3.1.1** it's the same scheme with the 4G's numbers, as an extension feature (`catalog`,
bit 16; the 4G's image ends at its marker, so there's no padding for the code): Finder writes the same
sorted lists for the 4G (sort numbers 3, 4, 5, 7, 18, 35, 36), its loader (`0xB7C04`, sort number → slot
`0x4D234`: 24 → `0x24`, as the Video's) keeps them at playlist `+0x264 + slot × 4` (slot `0x24`: `+0x2F4`).
The browse-list builder `0x4A1D0` (query in `r5`, playlist `0x6BDAC(query)` in `r8`) picks the album list
with `mov r11, #6` at `0x4A224`: it becomes `bl catalog4g_albums`; the category switch `0x79418`
(category at `query+0xA74`, 3 → slot 6) starts with `b catalog4g_songs`. Both are in
`scripts/nowplaying/actions_4g.c` (a label is selected when the genre filter `query+0x70` isn't empty) and
run in the 4G emulator (`tests/native/test_4g_native.py`, `Catalog4G`).

### `--volume`: no built-in volume limit

`0x7DFF0`: `01 00` → `00 01`. The volume-cap check (osos `0x799E8`) reads a flag that makes the
player's maximum volume 216 instead of 256; `and r0, r0, #1` becomes `and r0, r0, #0`, so it is
never capped. Two bytes swap places, so the checksum doesn't change. Only European iPods have the
flag set; on others the patch changes nothing you can hear. Tested on a device.

### The extension and `--npmenu` (iPod Video)

Some features need more room than osos has spare (0x140 bytes). `scripts/extension.py` makes osos a
fixed 256 KiB longer (`0x776000`) and moves everything after it down by the same amount, as one
block: rsrc, aupd, hibe, plus any data directly after hibe up to the first run of zeros as long as
the shift (the 5G has ~17 MB of older data there; one 5.5G has old FAT leftovers near the end of
the partition, which stay put). This is the layout iPod Enhanced uses; tested on a 5G and a 5.5G.

- At osos `0x736000` a header (`CWEX`, version, features, Apple's osos length, the end of the used
  part, the moved length, the words changed in Apple's osos with their old and new values, a
  sha256 of the payload). Clickwheel checks each old value against its own table (`APPLE_WORDS`).
- Words changed in place: the logical end `+0xE8` and the startup pointers `+0x308`/`+0xDEC` (the
  memory after the image starts later: the extension costs ~127 KB of it, like iPod Enhanced's
  build), Apple's end marker `0x7358C0` (a new `55AA55AA` marker ends the image), the resource
  root's count and directory offset for Menu, Str, TCmd and View, and with `--npmenu` the music
  screen's select methods `0x4FCD68` / `0x4FCD70` / `0x4FCD78` (artist, composer, album).
- The payload: `scripts/nowplaying/actions.bin` at `0x736400` (only with `--npmenu`), then new or
  replaced resources, the script table (rebuilt with the added functions, or an unchanged copy),
  and new directories for Menu, Str, TCmd and View (sorted, as Apple's). Apple's own payloads stay
  where they are; the copy of the script table is always made from Apple's table as it is, so
  `--composers` / `--albums` keep working.
- `patch.py` judges every patch on `extension.strip()` of the input and builds the extension again
  at the end, checking that it strips back to the result. With the extension on, other switches
  still write only osos sectors (and the directory's).
- `write_fd.py` accepts a layout change (the extension switched on or off) only when both images
  pass `extension.verify()` and, without the extension, differ only in osos/aupd. It writes the
  moved block in 1 MiB runs, the image directory's sector last (after an `fsync`), and reads
  everything back. Interrupted: Apply again finishes it (the iPod may not start until then; disk
  mode still works). `package.py` (Save for Another Mac) allows a layout change too (the 1G connects only to another Mac): its `write.sh` writes the image directory's sector last, as `write_fd.py`, and both scripts finish a run that stopped part way (the iPod may then differ from the target only in the sectors they write).
- `--npmenu`: `scripts/nowplaying.py` builds the menus, views, strings and scripts (5093–5100; 4244
  and 4239 get a prefix registering / removing hold Center), `actions.c` the native part. Browse
  Composer: track field `+0x3C` (getter `0x9F9D4`), query filter `+0x428`, mode 7, selector `0x110`
  (see REVERSE_ENGINEERING.md). The label follows the English Composers string (Producers).
- The title after a browse is the name itself: the browse finds the name's row in Apple's own list
  (the count function builds it: artist `0x9DEC4`, composer `0x9DF68`, album `0x9DE88`; the list
  holds name ids at query `+0xC48` / `+0xC54` / `+0xC60`; first the track's own id, else the same
  name through `0x9CABC` / `0x9CCC4` / `0x9C9FC`), stores row + 1 as the selected row (`+0x3F0` /
  `+0x3F4` / `+0x3F8`, as when it is picked there) and runs Apple's invalidation after the filter
  (`0xA3450`, `0xA36B4`, `0xA376C`, `0xA37A8`, as its setters do). The script then shows Apple's title
  property (group `0x6380`: `0x63AD` artist, `0x63AE` composer, `0x63AF` album); if the row isn't
  found (operation −8), the fixed titles (Artist Albums etc.).
- **Settings › Clickwheel** (`scripts/clickwheelscreen.py`), with every extension: a row after About
  opens a list of the changes on the iPod (one fixed text row each: first the version of Clickwheel
  that built it, `--built-by`, which the app gives as "0.14.0 (412)": version and build number; then
  the switches `patch.py` finds applied, the Now Playing menu, the dark mode with its accent). A build
  without `--built-by` keeps the version on the input, and `is_current()` rebuilds with the version on
  the iPod (`version_on()`), so a newer Clickwheel alone doesn't make the extension outdated. `extend()` works the rows out from
  the partition it extends (so `is_current()` stays exact; firmware `patch.py` can't build for gets
  no screen). The screen is a copy of Apple's Settings screen (View `0x6017`), opened as Apple opens
  Settings (scripts 4305/4306: title, push, background, `3981` with the view); the Settings row is
  About's (Menu `0x6016` row 0) without its visibility condition, the list's rows the same without
  the arrow (`0x7A010000`, as Apple's leaf rows) and with a command that does nothing (5110-5112,
  views `0x7120`-`0x7122`, strings from `0x7123`). Emulator tests: `tests/native/test_clickwheelscreen_native.py`.
- Rows left out with `--npmenu ROWS` are recorded in the header as `np-hide-<row>` bits (8–14; older
  headers have none: all rows).
- The hidden experiment `exp-layout` makes the same layout with only unchanged copies (the device
  test of the layout).
- **The iPod 4G 3.1.1** has the same scheme (`extension.PROFILES`, one profile per firmware layout,
  chosen by Apple's osos length): osos `0x356F14` bytes ends with its `55AA55AA` marker at `0x356F10`,
  the words are `+0xE8` and the startup words `+0x2E8` / `+0x4A8`, the resource root is at `0x1A507C`
  (7 tags), and the firmware's data starts at `0x10390000`, so the extended osos is `0x380000` bytes
  (header at `0x357000`, 168 KiB). osos isn't sector-aligned: Apple's word between its end and aupd's
  sector stays where it is. Only aupd follows it (moved by `0x29000`). Features: `exp-layout` (shown on
  the 4G in the app's Experiments list), Settings › Clickwheel (`clickwheelscreen.FIRMWARE['4g']`) and
  the Now Playing menu (`nowplaying.changes_4g`, the Video's scripts' 4G counterparts): Browse Album /
  Artist / Composer / Genre with native code (`scripts/nowplaying/actions_4g.c`, built into
  `actions_4g.bin` at the 4G's payload `0x357400`; the native table's select words `0x1E0060`–`6C` point
  at it; a browse is what picking the name from Apple's list does: reset, find the row, Apple's own
  select function, then Apple's picked script's title and next list), and Apple's own rows Shuffle,
  Repeat and Sleep Timer. Hold Center opens the menu on its top row (its list keeps no selected row:
  `0xFFFFFFFF` at the list view's `+20`, and the screen, kept between opens, gets row 0 from the opening script); each Browse row rebuilds the history with its own copy of the
  menu's screen (`BACK_4G`), which selects that row (operation −16 − row of the album method), so Menu goes
  back to the row it came from. Add to / Remove from On-The-Go as on the Video (three copies of the menu, chosen by operation −5): the On-The-Go playlist is query `+0x48`, Apple's add `0x47EA4` and remove `0x515E0` (docs/REVERSE_ENGINEERING.md, "Stage 2d"). Device-tested on a 4G. The 4G emulator (`tests/native/harness4g.py`) runs
  Apple's 4G code and the Browse code (`tests/native/test_4g_native.py`); it has no script VM yet, so the
  scripts are checked byte for byte against Apple's own (docs/REVERSE_ENGINEERING.md, "iPod 4G 3.1.1";
  tests `Extension4G` in tests/test_extension.py, tests/test_clickwheelscreen.py,
  tests/test_nowplaying_4g.py). Device-tested on a 4G: the menu with Browse works.
  Device-tested on a 4G (2026-12-11): it starts and works with the layout.

**Developer toolchain** (not needed for the app or the normal tests): `.venv-dev/` holds Python 3.13
(the archive `app/bundle_python.sh` downloads) with `ziglang` (for `ld.lld`), `pyelftools` and
`unicorn`. `tools/build_nowplaying.py` rebuilds `actions.bin` with Apple's clang
(`--check` compares with the committed file); `tests/native/` runs the menu in an ARM emulator on the
built firmware: Apple's script VM, history, widgets, query and album index (42 tests, ported from
iPod Enhanced, Browse Composer and Browse Label added):

```sh
.venv-dev/python/bin/python3 -m unittest discover -s tests/native -v
```

### Checksum

The `osos` checksum (32-bit sum of the image bytes) at **`0x421C`** is recalculated. Each
Labels string lowers it by `0x11` and each Producers string by `0x4`:

| Image | `osos` checksum |
|---|---|
| Stock 3.1.1 | `0x1259EF03` |
| `--labels` | `0x1259EEAE` |
| `--composers` | `0x1259EEEB` |
| `--labels --composers` | `0x1259EE96` |
| `--labels --composers --producers` | `0x1259EE82` |

### iPod Video (5th gen): `--5g`

All three patches, for the 5G build whose `osos` image is `0x735A00` bytes
(64 MiB partition, checksum `0x2C7C48F3` stock). Offsets are into the 64 MiB partition:

| Patch | Offset | Old | New |
|---|---|---|---|
| `--labels` | `0x4B5A04`, `0x4B6760`, `0x4B7FB6`, `0x4B8158`, `0x4B8818` | `Genres` | `Labels` |
| `--composers` | `0x4BEEFA` | `69` | `4C` (genre handler #248 calls *open Composers* `0x104C` instead of *open Artists* `0x1069`) |
| `--producers` | `0x4B5A0C`, `0x4B6744`, `0x4B7FA6`, `0x4B814C`, `0x4B884C` | `Composers` | `Producers` |
| `--volume` | `0xA4950` | `01 00` | `00 01` (the volume-cap check `and r0, r0, #1` becomes `#0`: never capped; checksum unchanged) |
| `--clicker` | `0x196968` (setter), `0x197E04` (first refresh), `0x19843C` (live refresh) | see below | 9 instructions |

`--clicker`: the choice is the byte Settings+`0x4a` (0 On, 1 Off, 2 Speaker, 3 Headphones). The click
routine (osos `0xA69DC`) reads flags at `0x1081D9C4`: bit 0 alone = the built-in speaker
(`0xCD430(85, 3000)`), bit 1 alone = mixed into the audio (headphones), both = both (speaker only while
a video plays). Stock firmware wraps after Off (`cmp r1, #1` at osos `0x192368`) and maps Speaker to
bit 1 and Headphones to bit 0. The patch: `cmp r1, #3`; Speaker `bic #2 / orr #1`, Headphones
`bic #1 / orr #2` (osos `0x192394`..`0x1923a8`); the two refreshes that pick the label from the flags
swap their 2 and 3 (osos `0x193804`, `0x19381c`, `0x193e3c`, `0x193e4c`). On, Off and the saved setting's
format stay as they are. Each edit block is checked with the instructions around it.

Checksum with `--labels --composers`: `0x2C7C4881`. With all three: `0x2C7C486D` (at `0x421C`). The 5G partition also holds a
hibernation image, so only the 512-byte sectors that differ (all inside `osos`, or `aupd` for the
boot logo) are written, and the rest is left alone.

**iPod Video 5.5th gen (`--55g`)**: a 160 MiB partition with 2048-byte sectors. Each image starts one
2048-byte sector after its directory offset (512 bytes on the others), so `osos` sits at `0x5000`
(5G: `0x4600`) and `aupd` at `0xC3C800` (5G: `0xC3A400`). Their contents are byte-identical to the
5G's: every osos offset above moves by `+0xA00`, the boot logo by `+0x2400` (`0xCFC208`). aupd's RC4
key is hidden the same way, except that the sum runs over the whole 2048-byte security sector. Writes
go in whole 2048-byte sectors. Tested on a device (all iPod Video tweaks).

### iPod photo / iPod color: `--photo`

All three patches, for firmware 1.2.1 (`osos` image `0x523514` bytes, checksum `0x1DE43EC5` stock).
Offsets are into the 32 MiB partition:

| Patch | Offset | Old | New |
|---|---|---|---|
| `--labels` | `0x27176C`, `0x271D88`, `0x2735E2`, `0x2737C4`, `0x273DA0` | `Genres` | `Labels` |
| `--composers` | `0x27A088` | `EC` | `D1` (genre handler #281 calls *open Composers* `0x9D1` instead of *open Artists* `0x9EC`) |
| `--producers` | `0x271774`, `0x271D6C`, `0x2735D2`, `0x2737B8`, `0x273DD4` | `Composers` | `Producers` |
| `--volume` | `0x87880` | `01 00` | `00 01` (the volume-cap check `and r0, r0, #1` becomes `#0`: never capped; checksum unchanged) |

Checksums: `--labels` `0x1DE43E70`, `--composers` `0x1DE43EAA`, `--labels --composers`
`0x1DE43E55`, all three `0x1DE43E41`. These offsets were found in Apple's own 1.2.1 updater image; all three
patches together were confirmed on a device (MA079). `--check` verifies every byte against *your*
backup first.

## Mixes: the music database

Besides the firmware, Mixes changes the iPod's **music database** (`iPod_Control/iTunes/iTunesDB` on the
data volume), with `scripts/mixes.py`: it turns the songs of playlists named `<prefix>…` (default
`mix_`) into podcast episodes of a series named after the playlist. The music files aren't touched.

```sh
python3 scripts/mixes.py scan /Volumes/iPod --prefix mix_ --json     # read-only: what convert would do
python3 scripts/mixes.py convert /Volumes/iPod --prefix mix_
python3 scripts/mixes.py restore /Volumes/iPod                      # Finder's version back (before a sync; undo)
python3 scripts/mixes.py rebuild /Volumes/iPod --prefix mix_        # the mix playlists back, without that copy
python3 scripts/mixes.py list /Volumes/iPod                         # read-only: series and episodes
```

What makes a song an episode (compared byte by byte with Finder's own podcasts, iTunesDB version 0x75,
which Finder writes for the iPod 4G and iPod Video alike):

| Where | What |
|---|---|
| `mhit +0xD0` | media type 5 (audio + podcast) |
| `mhit +0xA5..0xA7` | skip when shuffling, remember position, podcast |
| `mhit +0x197` | 1, as on Finder's podcasts (it doesn't hide them: the 4G and Video list podcasts under Songs too) |
| `mhit +0x124` | source library: derived from the music library's id (`mhbd +0x24`), as Finder's podcasts carry their own |
| master playlist `mhod 52` / `53` | the sorted lists (by title, album, …) and letter jump tables Songs and Albums are shown from, sorted by Finder at sync time: the mixes are moved to where their new title (`#n - …`, with the numbers at the end, as Finder sorts) and album (the series) belong, and the jump tables rebuilt. The 4G and photo have the lists, without jump tables |
| `mhit +0x8C` | release date, seconds since 1904 in UTC: a date mm/dd/yyyy in the comment (`mhod 8`), else the date added (`+0x68`); plus the episode number in seconds, so the highest number is the newest of a day |
| title (`mhod 1`) | `#<n> - <title>`, n = the mix's place by date within its series, the oldest 1 (`episode_numbers`: the release date below; the same date: the playlist's order; songs already in an earlier mix playlist don't count); a number Clickwheel added before is replaced |
| `mhsd 3` | the grouped *Podcasts* playlist (`mhyp +0x2A` = 1): a header item per series (`mhip +0x10` = 0x100) and the episodes (`mhip +0x20` = the header's id) |
| `mhsd 2` | the same, flat |

When there's no Podcasts playlist yet, `convert` creates it from Finder's own header: `+0x1C` and
`+0x44` hold its id (twice), `+0x3C` the source library (the music library, `mhbd +0x24`), and `+0x50`
onward are settings that must stay as they are (random bytes there made Finder report that the iPod
"could not be read"). Mixes are told apart from podcasts synced from the Podcasts app by that source
id (`mhit +0x124`); only mixes are ever changed. The mix playlists are removed from the iPod.

Safety: changes only a database that reads back byte for byte and has exactly the known layout
(version 0x75, record sizes); every change keeps a copy, and `<copy>.after` records what was written
over it. `restore` follows that chain back from the iPod's database to the copy Finder wrote and puts
it back, only while the iPod still holds exactly what Clickwheel wrote (after a sync it refuses).

The copies are kept **on the iPod**, in the hidden folder `.clickwheel/itunesdb-backups` on its data
volume (about 1 MB each), so any Mac can put Finder's version back, and nothing depends on this Mac's
Application Support folder. If a copy can't be saved, nothing is changed. `restore` removes the copies it
used, and every change removes the copies no restore can use any more (a sync in Finder wrote its own
database since), so the folder holds only the chain the iPod's database leads back through. `--backup DIR`
keeps them elsewhere (the tests do); `--also DIR` reads copies from another folder too: the app passes
`~/Library/Application Support/Clickwheel/<iPod>/itunesdb-backups`, where versions up to 0.10.1 kept
them, so iPods changed by those can still be put back.

**Syncing:** Finder replaces a converted mix (it deletes it and copies the song again, as a new file)
because it no longer matches the song in the Music library. So before a sync the app's **Prepare for
Sync** puts Finder's own database back (`restore`); Finder then only syncs what's new, and the next
`convert` (or automatic Make Mixes, which waits while the iPod holds the prepared database) makes the
Mixes again. Finder's automatic sync on connect has to be off.

**Without a copy:** for an iPod changed by an earlier version whose copy on the Mac is gone, `restore`
has nothing to put back. The app then shows **Restore Playlists** instead of Prepare for Sync (the scan's
`episodes` is more than 0 and `undo` is false), which runs `rebuild`: it reverses `convert` from the iPod's
database alone. Every mix (found by its source, as above) becomes a song again: media type 1, the flags
and `+0x92` / `+0x197` / `+0x8C` cleared, the source the music library's, the number out of the title and
the series out of the album. Each series becomes a playlist `<prefix><series>` in both sections, in the
order of the numbers, written as Finder writes a playlist: the header from `MIX_PLAYLIST_HDR` (`+0x18` /
`+0x58` dates, `+0x1C` / `+0x44` the id twice, `+0x3C` the music library), the title and the master
playlist's view settings (`mhod 100`, `102`), and an item per song (`mhip +0x2C` the song's persistent id,
`+0x3C` a random id, `mhod 100` holding the item's id). The mixes leave the Podcasts playlists (and the
Podcasts playlist itself when Clickwheel made it and it is empty), and the master playlist's title and
album lists are sorted again: a song without an album is sorted by title under letter 0 in the jump table,
as Finder does. A playlist that came back with a sync gets the missing songs. Checked on a copy of Finder's
own database (`convert`, then `rebuild`): the tracks, the playlists (the same songs in the same order, the
same header apart from ids and dates) and the sorted lists come out as Finder wrote them, except the
release date.

**The release date can't come back**, and Finder compares it: what `convert` overwrote (`+0x8C`, and the
album a mix had) is gone, and the files' own tags don't hold it (Music keeps it in its library). On a real
iPod, Finder kept the 6 mixes that never had a release date and deleted and copied again the 32 that did
(`rebuild` had cleared it). So Restore Playlists asks first and says that Finder will copy again the mixes
with a release date. Only a copy of Finder's own database (`restore`) is exact.

In the app, Mixes is hidden until it's turned on in Settings (`mixesEnabled`): the switch, the
preview's series and the buttons. As long as nobody has chosen in Settings, it turns on by itself when
the iPod's Podcasts menu is renamed or the iPod holds mixes Clickwheel made. Turned off, it stays off. Turning it off
with an iPod connected (after a confirmation) puts the mixes back in their playlists (`restore`, or `rebuild` without the copy) and
turns the rename switch off, so Apply names the menu Podcasts again; the switch stays listed until then.

## Experiments (development only)

Firmware changes that still need testing on a device (for example new code for a catalog-number album
order on the iPod Video) are **experiments**, in `scripts/experiments.py`. They have the same form as
the patches in `MODELS` (offsets, the exact original bytes, context), and `patch.py` checks, builds and
verifies them the same way, with two differences:

- an experiment that doesn't match the firmware is left out: it is never offered and never makes an iPod
  "not patchable";
- `--exact` builds put any experiment that isn't asked for back to Apple's bytes, so **every normal
  Apply removes experiments**.

```sh
python3 scripts/patch.py --5g -i FILE.bin --check                       # lists experiments and their state
python3 scripts/patch.py --5g -i FILE.bin --exact --labels --experiment exp-lab -o OUT.bin
```

In the app they appear only after `defaults write com.mathijsderuiter.clickwheel experiments -bool YES`
(restart Clickwheel): an orange *Experiments* section under the switches, written with Apply like any
change. Turn an experiment off and Apply to remove it; with the setting off, Apply removes them all.
`tests/test_experiments.py` checks that experiments are well formed and never overlap a patch.

`exp-lab` (iPod Video) is a harmless test of the route: the English *Extras* menu is called *Lab*.

`exp-dark` (5G and 5.5G) is a dark mode, tested on a 5.5G. The 5G runs the same firmware, and its build is byte for byte the 5.5G's (apart from two words of the extension header; `tests/test_darkmode.py` checks this when both copies are on the Mac). It started from the layout and font
colours of a community iPodWizard theme ("Dark Blue", made for firmware 1.2.1), carried over to 1.3
(`scripts/darkmode.py`; the tables are rebuilt with `tools/darkmode_port.py` from the theme and Apple's
1.2.1 and 1.3 ipsw files, which are not in the repository). No artwork of the theme is used. All edits
keep their size (in place in osos); `darkmode.VERSION` (now 8) numbers the versions, and earlier ones
are still recognised so Apply brings them up to date.

- Every layout element's gradient (Apple's blue) becomes the accent (`ACCENTS`: blue, red, dark red,
  purple, violet, magenta, green, orange; the app's picker passes `patch.py --dark-accent`; gray until 2026-12-08, still
  recognised: `RETIRED_ACCENTS`), text elements' flags become 0x0C and
  font colours become white.
- The menus' background is a full-screen *Draw* element with fill style 1 (the firmware's black) in
  layout 24506: a plain fill, quicker than the theme's 320×240 picture.
- Now Playing's album art elements (0x63C7, 0x63C8) get no fill and copy mode, so the box isn't white
  while the art loads (fill and art are otherwise multiplied with what is under them).
- The "Do not disconnect" picture element (0x643B, layout -353) draws in copy mode, so its (inverted)
  picture shows on black.

`exp-darkbg` is the extension feature (bit 4) that goes with it: pictures recoloured at build time from
Apple's own (`darkmode.RECOLOUR`): title bar, progress and scroll bars, battery, Hold, play state,
shuffle, repeat, volume, rating, the scrub diamond, the "Do not disconnect" pictures and a new sync
spinner. List pictures that come from the list (class 0x5200 elements: the songs' "now playing"
speaker, the videos' TV icon, the menu's ">"): Apple draws them multiplied on plain rows (invisible on
black) and as a white mask on the selected row; `exp-dark` (version 16, `darkmode.LIST_SPEAKER`) gives
plain rows the white mask too, in 84 layout records (also the fixed ">" elements, 0x5ECC) (not Search's colour icons, element 0x7637), so
the ">" shows on every row, as in Apple's own design.

- **In Apple's place** (`darkmode.INPLACE`, 55 pictures, about 113 KB): each recoloured picture is
  exactly as long as Apple's with the same header, so `patch.py` writes it over Apple's (since
  2026-12-08; before, all were copies in the extension, which left 1.8 KB of it free). Apple's are
  saved first, as one record file `<model>-exp-darkbg.bin` (u16 ID, u32 length, the picture; each
  checked against `darkmode.APPLE_SHA256`; Apple's set is put together from the firmware and saved
  files, also of an earlier, smaller set), on the iPod and the Mac: see
  [Apple's original pictures](#apples-original-pictures-on-the-ipod). An accent change rewrites them
  from those originals. The check reports `exp-darkbg` as `outdated` while any of them is still Apple's
  (an extension built by an earlier Clickwheel), so Apply moves them.
- **The scrub screen** (layout 24547): its control (class `0x3080`, paint `0x1CF8DC`) draws the diamond
  in `0x1CF208` with the blend mode its layout record gives (byte `+0x68`, copied by the constructor
  `0x1CFCDC` to the object's `+0x154`, set with `0x210290`). Apple's `1` multiplies the diamond with the
  track, so until 2026-12-08 the scrub screen kept Apple's light track. `darkmode.SCRUB_EDITS` (in
  place, with `exp-darkbg`): mode `0` (copy) and the fill on the track picture too, so the bar is one
  dark grey (`FLAT`, also the track's) under the diamond, which is the accent on exactly that grey.
- **In the extension** (`darkmode.EXTENSION_PICTURES`): "Do not disconnect" (25561), the place the
  `--dnd` picture also goes (the extension recolours whichever is on the iPod).
- The extension's picture directory is rebuilt only with this feature (Apple's lists 24360 twice).
  `write_fd.py` lets a same-layout write change the sectors of the in-place pictures too.
- With `npmenu` and `exp-darkbg`, about 104 KB of the extension is free.

## Apple's original pictures on the iPod

A custom *Do not disconnect* picture (`--dnd`) or boot logo (`--logo-image`) replaces Apple's in the
firmware, at the same place and the same size, so switching it off needs Apple's picture. Clickwheel
keeps it **on the iPod**, in the hidden folder `.clickwheel/originals/` on the music volume (next to
Mixes' database backups), and in the iPod's folder on the Mac (`originals/` next to `ipod.bin`).
Then any Mac can switch the picture off, also after a new Mac or a reinstalled macOS. The files are
`<model>-<patch>.bin` (Apple's pixels as `patch.py` reads them: RGB565, the boot logo decrypted; the
dark mode's in-place pictures as one record file, `<model>-exp-darkbg.bin`) and
count only when their sha256 is Apple's (`original_sha256` / `stock_sha256` in `MODELS`): the same
pictures on every iPod of a model, so a damaged or other file is never used.

- **At Apply** (before the music volume is unmounted) the app runs `scripts/originals.py sync`. It
  saves Apple's picture from the firmware copy when that still has it (the boot logo also when it's
  flipped), and copies valid files the iPod or the Mac lacks from the other (so pictures saved
  by an older Clickwheel on the Mac move to the iPod). Files are written to a temporary name, flushed
  and renamed, and read back.
- If this Apply puts a picture of your own on the iPod and Apple's can't be kept on the iPod first
  (the music volume isn't mounted, is full or read-only), Apply stops before anything is changed.
- `patch.py --check --originals-also <volume>/.clickwheel/originals` reports `original_available` per
  picture change; the app shows a note at the switch when an own picture is on the iPod and Apple's is
  saved nowhere (e.g. it was put on by another tool or on a Mac that is gone).
- A restore in Finder erases the firmware and the music volume together, so the saved pictures never
  outlive the firmware they belong to.

## Firmware files and other Macs

For an iPod that doesn't connect to this Mac (an older macOS, FireWire), the app works on a **firmware
file** instead: File ▸ Open Firmware File… runs `patch.py --detect` (size, image directory version,
osos length and checksum must match exactly one model), copies the file as `ipod.bin` into
`Application Support/Clickwheel/Files/<model>-<sha>/`, and shows it like a connected iPod of that model
(looking for connected iPods pauses). The switches are the patches `patch.py` reports for that firmware.
**Save for Another Mac…** builds the new firmware and runs `scripts/package.py`, which writes a folder:

| File | |
|---|---|
| `firmware-backup.bin`, `firmware-new.bin` | the two partition images |
| `write.sh`, `restore.sh` | bash + `dd`/`shasum`/`diskutil` only (macOS 10.x works): refuse unless the partition is `Apple_MDFW` of the model's size and its sha256 is exactly the image they start from; write only the differing sectors (the model's sector size); read everything back; a second run does nothing |
| `README.txt` | the steps |

Help ▸ Back Up an iPod on Another Mac… shows the read-only commands for that Mac (`dd` with
`"$HOME/…"`, since `of=~/…` isn't expanded). `CLICKWHEEL_OPEN_FILE=<file>` opens a file at launch (for
UI review).

**iPod 1st generation** (`--model 1g`, firmware 1.5): the same partition format with image directory
version 2, where each image starts right at its directory offset (osos at `0x4400`, not `0x4600`;
`image_gap()` in `patch.py`), and the osos checksum is the byte sum from there. Its menus are English,
French and Dutch; `--labels` and `--producers` change the 5 English strings each (device-tested through
a package, written on macOS 10.15 over FireWire). `--audiobooks [NAME]` renames the 4 English
"Audiobooks" strings (default Mixies, up to 10 characters; device-tested). Which tracks the
menu lists doesn't change: the 1G's track reader only reads the first `0x9C` bytes of `mhit` (no media
kind), and its codec comes from the file extension (`.aa` = Audible has its own type, `.m4b` is plain
AAC), so the menu most likely lists Audible files only.
The extension works on the 1G too (`extension.Profile('1g', …, gap=0)`): Settings › Clickwheel (its
row at the end of Settings), the Now Playing menu (`nowplaying.changes_1g`: Browse with native code
`scripts/nowplaying/actions_1g.c` at `0x316400`, emulator tests in `tests/native/test_1g_native.py`;
Shuffle, Repeat, Sleep Timer) and Albums → Releases; the in-place patches add the Music menu order, Label
→ Albums / Composers, Songs → Tracks and the title. The addresses are in REVERSE_ENGINEERING.md, "iPod 1G
1.5". Device-tested (2026-12-18), except Label → Composers and the title.

## How it works

On all three models, the UI is partly written as **bytecode for a small JavaScript-style VM**
inside the firmware. The 5G and the iPod photo use the same VM, with their tables at different offsets. Each browse category has its own small script handlers. When you pick a genre, the
handler records the selection and then calls a global "open Artists list" function. Patch 2
points that call at the "open Composers list" function instead. The composer list is built with
the same library query as the artist list, and picking a composer keeps the genre selected, so
you only see the label's composers.

The full notes (memory map, native method binding, category numbers, script function table)
are in [`REVERSE_ENGINEERING.md`](REVERSE_ENGINEERING.md).

---

## Recovery

| Situation | What to do |
|---|---|
| Undo everything | In Clickwheel, switch everything off and press Apply: Apple's original bytes go back |
| A write was interrupted | Keep the iPod connected and press Apply again: Clickwheel finishes the install (`pending.bin`) |
| iPod doesn't boot (Apple logo, folder icon, reboot loop) | **Disk mode:** hold *Menu + Select* to reset. As soon as the Apple logo appears, switch to holding *Select + Play* until "Do not disconnect" appears. Connect it and undo in Clickwheel. |
| Nothing else works | Restore in Finder. This reinstalls stock firmware but **erases the music**. iFlash-modded iPods sometimes need extra steps; check iFlash's documentation. |

A Finder **firmware update or restore** removes the patches. Apply them again in Clickwheel.

## Repository layout

```
.
├── app/                      # Clickwheel.app (SwiftUI); build with app/build_app.sh, release with app/release.sh
├── scripts/                  # what the app runs (bundled into the app)
│   ├── patch.py              # builds and inspects firmware files (the patches live in MODELS)
│   ├── patchdata/            # two small data files for the boot-logo tweaks (see License)
│   ├── backup_fd.py          # reads the iPod (handle from authopen on stdin) twice and compares (once: same as the verified copy)
│   ├── write_fd.py           # checks and unmounts the iPod; writes the differing sectors and reads them back
│   ├── write_sectors.py      # writes only the sectors that differ (512, or 2048 on the 5.5G)
│   ├── ipod_model.sh         # read-only: which model is this partition?
│   ├── usb_product.py        # read-only: the iPod's USB product ID (nano vs iPod Video)
│   ├── library.py            # read-only: the iPod's music per label, for the app's preview
│   ├── originals.py          # Apple's original pictures kept on the iPod (.clickwheel/originals) and the Mac
│   └── mixes.py              # Mixes: mix playlists → podcast episodes in the music database; undo, rebuild
├── tests/                    # unittest: synthetic firmware, sector writes, BMPs, round trips on real copies
├── site/                     # the website (GitHub Pages); site/images/ is shared with the README
├── docs/                     # this guide, REVERSE_ENGINEERING, ROADMAP, RELEASING
├── CLAUDE.md                 # notes for Claude Code when working on the code
└── firmware/                 # local firmware files for tests (git-ignored)
```

### Tests

```sh
python3 -m unittest discover -s tests            # about 5 minutes with dumps on this Mac, else about a minute
CLICKWHEEL_QUICK_TESTS=1 python3 -m unittest discover -s tests   # without the real dumps: about a minute
python3 tests/test_mixes.py                      # one file
```

The tests use only Python's standard library and contain no Apple firmware. They build synthetic
firmware images with just the bytes `patch.py` checks for, and test every model's checks, builds,
removals and refusals, plus `write_sectors.py` against a file standing in for the iPod. If there are
firmware dumps on the Mac (`firmware/*.bin`, or the app's copies in
`~/Library/Application Support/Clickwheel`), the tests also check that every tweak can be put on and
taken off again with the original bytes coming back. They only read the dumps. GitHub Actions runs the
synthetic tests on every push (Apple's `/usr/bin/python3` on a Mac, and Python 3.13 as bundled in the app).

## Roadmap: a light, modern iPodWizard for Mac

[iPodWizard](https://en.wikipedia.org/wiki/IPodWizard) let Windows users edit iPod firmware
resources. This project aims for a smaller, safer take on that idea for macOS: verified backups,
content-checked patches, and a native Mac app.

- [x] Verified read / write / undo for every supported model, tested on a device
- [x] Menu renames: Genres → Labels, Composers → Producers
- [x] Browse-order change: Label → Composers
- [x] `patch.py --find TEXT`: read-only string search showing how many bytes each slot allows
- [x] iPod photo / color (1.2.1) port, tested on a device
- [x] Native Mac app (Clickwheel.app) with diff view, partition map and live menu preview
- [x] Boot logo upside down on the iPod photo and the iPod Video; your own boot logo on the iPod photo
- [x] Your own "Do not disconnect" picture on the iPod photo and the iPod Video (tested on a device, 2026-12-06)
- [x] Your own boot logo on the iPod Video (tested on a device)
- [ ] **Custom renames:** `--rename OLD=NEW` for any English menu string that fits its slot,
      with the same content checks
- [ ] Patch catalogue as data (one file per model/firmware) instead of code
- [ ] Other languages
- [ ] More browse orders (e.g. Label → Albums)
- [ ] Read-only viewer for firmware resources (strings, then images and fonts)

Details, status and what's needed for each item: [`docs/ROADMAP.md`](ROADMAP.md).

Contributions are welcome. Every new patch needs exact original bytes plus enough context to
reject other firmware builds, and a test on a real device.

## Limitations

- English menus only. Other languages still say "Genres" (and "Composers").
- The Label → Composer path never existed in Apple's firmware. The main path (label → its
  composers → albums → songs) is confirmed on a device. "All" entries, screen titles and
  "what plays next" haven't been specifically tested yet.
- `--producers` only renames menu text; it uses the same mechanism as `--labels`, which is
  confirmed on a device.
- The 5G offsets were found on one 5G firmware build. Other 5G builds are rejected by `--check`.
- One firmware build per model: 3.1.1 on the 4G, 1.2.1 on the iPod photo and one 5G build. Porting to other versions
  means finding the offsets again. The notes explain the method.

## License

[MIT](../LICENSE) © 2026 Mathijs de Ruiter. This covers the scripts and documentation in this
repository only, not Apple's firmware, which you dump from your own device and must not
redistribute.

The repository contains no Apple code or images. Two small data files in `scripts/patchdata/` are
derived from the firmware and are useless without your own copy of it: `photo_logo.key`, the
decryption stream for the boot-logo area of the iPod photo's encrypted `aupd` image (needed for its
logo tweaks), and `5g_logo.xor`, a correction that turns iPodWizard's slightly-off flipped iPod Video
logo back into Apple's exact one (so an iPod flipped with iPodWizard can be switched back).

The Clickwheel app bundles a standalone Python and the open-source libraries it contains; their
licenses are in [THIRD_PARTY_NOTICES.txt](../THIRD_PARTY_NOTICES.txt) and in the app under
Help ▸ Acknowledgements.

## Acknowledgements

The image-directory layout (`]ih[` header, 40-byte entries) follows community documentation
from the iPodLinux and Rockbox projects. Disassembly was done with
[Capstone](https://www.capstone-engine.org/).
