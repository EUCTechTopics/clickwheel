# Roadmap

Two parts: **Release 1.0** (turning the working project into a download for non-technical Mac users)
and **Features** (new patches). Tick items off (`[x]`) with a date as they are done.

# Part A: Release 1.0, a downloadable app

**Goal:** someone who isn't technical and has no Windows PC (so no iPodWizard) downloads Clickwheel
from GitHub, or from a website hosted on GitHub Pages, opens it without warnings and tweaks their iPod.
No Terminal, no repo clone, no Python install.

## Status (2026-11-30)

- Patches work and are tested on a device on all five models (4G, photo/color, Video 5G, 5.5G,
  nano 1G). Still untested: the volume limit on
  the photo (needs a European unit). The *Do not disconnect* picture was tested on the photo and the Video (2026-12-06).
- The command-line workflow and the Clickwheel app both work, **but only on a Mac with the repo
  cloned and Apple's developer tools installed**.

What still blocks a public release:

1. The app finds its scripts through the repo path that `build_app.sh` writes into `Info.plist`
   (`ClickwheelRepoPath`). A downloaded app has no repo.
2. The app runs `/usr/bin/python3`. On a fresh Mac that is a placeholder that asks the user to
   install Apple's developer tools (Xcode Command Line Tools, about 1 GB).
3. The app only has a local (ad-hoc) signature, so macOS blocks it on other Macs.
4. There is no release pipeline (no Intel build, no DMG, no GitHub Releases, no CI) and there are
   no automated tests.
5. The docs are written for developers. The README intro, badges and compatibility table still list
   three models.

## Decisions (open)

- [x] Is the repo public? Yes, `EUCTechTopics/clickwheel` is already public (2026-11-30).
- [x] Apple Developer account: yes, the user has one (Developer ID Application certificate on the
      user's Mac; notarization login stored as `clickwheel-notary`). (2026-11-30)
- [ ] Python inside the app (recommended for 1.0) or a Swift rewrite of the patch engine?
- [ ] Website address: `euctechtopics.github.io/clickwheel` or a custom domain?
- [ ] Lowest macOS version to support (now 14; 12 or 13 would reach more older Macs).

## Phase 1: Self-contained app (first, everything else depends on it)

- [x] Put `scripts/` (including `patchdata/`) inside the app (`Contents/Resources/scripts`); remove
      `ClickwheelRepoPath` and the "choose the repository folder" dialog. (The development override,
      Clickwheel ▸ Use Development Scripts…, was removed again: rebuild after a script change.) Builds from the bundled scripts are byte-identical to
      the repo's (nano, 5.5G). (2026-11-30)
- [x] Remove the Python requirement (option A chosen, 2026-11-30). Done: `app/bundle_python.sh`
      (Python 3.13.18, python-build-standalone 20261124, both archs pinned by sha256, merged with
      lipo, unused modules removed); the app uses `Contents/Resources/python/bin/python3`;
      `ipod_model.sh` takes `CLICKWHEEL_PYTHON` from `backup_fd.py`; Python runs with `-B` so it
      never writes into the signed app. App 56 MB, about 23 MB zipped. Builds with the bundled
      Python are byte-identical to the repo's on arm64 and x86_64 (nano, 5.5G). Opened with the user's iPod
      connected: recognised, preview fine (2026-11-30). Test write with the self-contained app: the user removed all tweaks
      (Apply), worked (2026-11-30).
      Note: running the x86_64 slice on an Apple Silicon Mac (`arch -x86_64`) goes through Rosetta,
      and macOS then warns that Clickwheel "will not open in macOS 28". Normal launches use the
      arm64 slice. Test the Intel slice on a real Intel Mac only.
  - **A (recommended for 1.0):** ship a standalone Python 3 inside the app (about 30–40 MB). The
    tested code stays unchanged. Check that the `authopen` handle on stdin still reaches the script.
  - **B (later, maybe v2):** rewrite the patch engine (`patch.py`, `write_sectors.py`,
    `backup_fd.py`, `write_fd.py`, `library.py`; about 1,400 lines) in Swift. Every build must be
    checked against the existing backups byte for byte.
- [x] Universal binary (arm64 + x86_64), minimum macOS still 14 (checked with `vtool`). Not yet
      run on an Intel Mac. (2026-11-30)
- [ ] Decide and test the minimum macOS version.
- [ ] Test the built app on a clean macOS user account (or VM) without the developer tools.

## Phase 2: Safe for strangers

- [x] Device test: *Do not disconnect* picture on the iPod photo and the iPod Video (Part B item 3; done 2026-12-06).
- [ ] Device test: volume limit on a European iPod photo. If there's no unit to test with, ship that
      switch marked "experimental".
- [x] Plain-words screens for the dead ends: a Windows-formatted iPod (found by its `iPod_Control`
      folder on a disk without `Apple_MDFW`), another firmware version (advice: Check for Update in
      Finder), unrecognised firmware, an unknown model, several iPods connected at once (Clickwheel
      then does nothing until one is left). Reviewed with screenshots (`CLICKWHEEL_DEMO_OTHER=windows|several`).
      Not yet seen with a real Windows-formatted iPod. (2026-11-30)
- [x] In-app recovery guide (disk mode, undo, Finder restore), shown before the first Apply on a Mac
      and under Help ▸ If Something Goes Wrong. The Mac no longer idle-sleeps while Clickwheel reads or
      writes. (2026-11-30)
- [x] Automated tests that contain no Apple firmware (`tests/`: synthetic images for every model's
      byte patches, refusals and checksums, `write_sectors` on a file, BMPs), plus round trips on the
      real dumps on this Mac (9 dumps, all five models, pass). GitHub Actions runs the synthetic tests
      on every push. (2026-11-30)
- [x] "Copy Diagnostics" (Help menu, Details window, the "can't change" screen): versions, model,
      firmware, `--check` result and the recent log, with the serial number, iPod name and home folder
      removed. (2026-11-30)
- [x] GitHub issue forms: "my iPod isn't recognised" and "something went wrong". (2026-11-30)

## Phase 3: Distribution via GitHub (done 2026-11-30)

- [x] Sign the app with a Developer ID (hardened runtime, every binary inside, including the
      bundled Python) and have Apple notarize and staple it: `app/release.sh`, steps in
      `docs/RELEASING.md`. 0.9.0 accepted by Apple, Gatekeeper: "Notarized Developer ID" (2026-11-30).
      Tested by the user on another Mac with an iPod 4G: works (2026-11-30).
- [x] `Clickwheel-x.y.dmg` with a link to Applications, signed, notarized and stapled (25 MB).
      Tested on another Mac with an iPod 4G (2026-11-30).
- [x] First release by hand: v0.9.0 published as a pre-release with `gh release create`
      (https://github.com/EUCTechTopics/clickwheel/releases/tag/v0.9.0), DMG + `.sha256`; the download
      matches the notarized DMG. README links to the latest release. (2026-11-30)
- [x] GitHub Actions (`.github/workflows/release.yml`): pushing a `v<version>` tag builds, signs,
      notarizes and attaches the DMG to a draft release, with build provenance. Secrets live only in
      the `release` environment (owner approval required, `v*` tags and `main`); "Run workflow" on main is a test run without a release. (2026-11-30)
- [x] Secrets added (certificate `.p12`, App Store Connect API key); test run on GitHub signed and
      notarized app and DMG, Gatekeeper "Notarized Developer ID" (2026-11-30, about 4 min).
- [x] First tagged release built by GitHub: v0.9.1 (2026-11-30), draft → published as a
      pre-release; checksum, Gatekeeper and build provenance verified on the download. Betas stay
      pre-releases until 1.0, so the README links to the Releases page (GitHub's
      `releases/latest` skips pre-releases); switch it back to `releases/latest` at 1.0.
- Update check: moved to the backlog (Part B, item 11), not needed for 1.0.
- [x] Legal housekeeping (2026-11-30): disclaimer in About Clickwheel (copyright line + Credits),
      the safety tip, README and release notes; no Apple logos (own icon); `scripts/patchdata/*`
      kept and explained in the README (useless without the user's firmware); LICENSE (MIT) kept;
      `THIRD_PARTY_NOTICES.txt` with the licenses of the bundled Python and its libraries, in the app
      under Help ▸ Acknowledgements. Bundle identifier now `com.mathijsderuiter.clickwheel` (0.9.0's
      settings are carried over). The site's disclaimer is part of Phase 4.

## Phase 4: Website (GitHub Pages)

- [x] A static site from `site/` (plain HTML and CSS, light and dark), published to GitHub Pages
      by `.github/workflows/pages.yml` (2026-11-30). The screenshots live in `site/images/` and are
      shared with the README.
- [x] Home page: what it does, screenshots, a Download button that links straight to the newest
      release's DMG (via the GitHub API; falls back to the Releases page) (2026-11-30).
- [x] "Does my iPod work?": supported models, software versions, model numbers on the back
      (2026-11-30).
- [x] Guide (step by step, with screenshots); Help with recovery and FAQ, including the hearing
      warning for the volume limit (2026-11-30).
- [x] README rewritten for users (what you can change, does my iPod work, how to use it, safety,
      questions); the technical content moved to `docs/DEVELOPERS.md` (2026-11-30). It links the site.

## Phase 5: Beta, then 1.0

- [x] Before the beta (2026-12-06): "Beta" / "Not tested yet" badges on switches not proven on that
      model, an extra note before an Apply that moves the images (Now Playing menu), the music order,
      the Now Playing rows and the extension in Copy Diagnostics, an "It worked" issue form, a beta
      line and the update check in the README and on the site.
- [ ] Closed beta: about 5–10 testers from iPod communities (r/ipod, iFlash and modding forums),
      covering every model and both Intel and Apple Silicon Macs.
- [ ] Fix what comes back; release 1.0; announce it.

Out of scope for 1.0: a Windows version (the audience is people without Windows) and
Windows-formatted iPods (a clear message instead).

# Part B: Features

Features still to build, most important first. Every item follows the same rules as the existing
patches: exact original bytes plus enough context to reject other firmware builds, a build that
only changes what it says, and a test on a real device before it is marked done.

## 1. Custom boot logo on the iPod Video (5th gen): done, tested on a device

aupd turned out to be RC4 with the key in its security block, so no iPodWizard dumps were needed
(see `docs/REVERSE_ENGINEERING.md`). `--5g --logo-image FILE.bmp` (62×78) and Option-click in the
app are built, checked on copies and tested on the user's iPod Video (2026-11-27).

## 2. Remove the volume limit on the iPod Video (5th gen): done, tested on a device

**Done 2026-11-27:** `--5g --volume` and the app switch, checked on copies (2 bytes change, the
checksum stays the same, off again gives the input byte for byte) and tested on the user's iPod
Video: the volume limit is gone.

**Goal:** `python3 scripts/patch.py --5g --volume` and a switch in the app: the iPod's built-in
maximum volume limit (the European one) is switched off, so Settings → Volume Limit can go to the
top. Source: a community HxD guide (search the disk for `08009fe5940090e5`, take the second hit,
swap the bytes `01 00` at its end to `00 01`).

**What the guide's edit is (static analysis of the user's dump, read-only, 2026-11-27)**
- The pattern occurs twice in osos (and twice in the hibernation image, a RAM copy). The guide's
  second hit is a 4-instruction function at osos `0xA0348` (partition `0xA4948`):
  ```
  ldr r0, =0x108710DC     ; 08 00 9F E5   a settings/region object
  ldr r0, [r0, #0x94]     ; 94 00 90 E5   its flags word
  and r0, r0, #1          ; 01 00 00 E2   -> returns bit 0: "volume is capped"
  bx  lr                  ; 1E FF 2F E1
  ```
  It has 2 callers. The first hit (osos `0x9F0F8`) reads the same word with `and r0, r0, #6`
  (another flag, 1 caller): the guide rightly skips it.
- The swap turns `01 00 00 E2` into `00 01 00 E2` = `and r0, r0, #0` (immediate 0 rotated): the
  function always returns 0. Nothing else changes.
- The HxD guide doesn't update the osos checksum; `patch.py` does, as for every patch.
- Same function on the iPod photo and the 4G: not found with this byte pattern; to research
  separately (they may have no such limit, or a differently compiled check).

**Plan**
1. Add patch `volume` to the 5G entry in `MODELS`: edit at partition `0xA4950`, `01 00` → `00 01`,
   with context = the whole function plus its literal (`08009fe5 940090e5` before,
   `00e2 1eff2fe1 dc108710` after), so other builds are rejected. Add `--volume`, `--check` state.
2. App: a sixth switch for the iPod Video ("Remove the volume limit"), with a short warning that
   high volume can damage hearing.
3. Docs: README table and "What the patches change", REVERSE_ENGINEERING.md.
4. Test on copies (on → off gives the input byte for byte), then on the device: write, restart
   with Menu + Select (so the hibernation image isn't resumed), Settings → Volume Limit to the top,
   and check, starting at low volume, that the maximum is louder than before. Then switch it off and
   check the limit is back.

Open question: whether bit 0 is set on this iPod at all (only European units have the cap). If the
user's iPod already goes to full volume, the patch is harmless but has no visible effect.

## Mixes: your DJ mixes as podcasts (done, 2026-12-01)

`--mixes [NAME]` renames the English Podcasts menus (iPod 4G and iPod Video; default "Mixes") and
`scripts/mixes.py` turns the songs of playlists named `<prefix>…` (Settings; default `mix_`) into
podcast episodes: series per playlist, `#place - title`, a date from the comment (mm/dd/yyyy), sorted with the numbers at the end of Songs (the iPod lists podcasts there too),
the playlists hidden, Undo. Tested on a device (4G and iPod Video), Finder still syncs. The iPod photo
and nano: not yet (their music database needs a look first). Drag-and-drop of single MP3s was tried
and dropped: a Finder sync removes them again.

## 3. Device tests for the custom "Do not disconnect" picture (done 2026-12-06: works on the photo and the Video)

`--dnd` is built and checked on copies (on, then off, gives the original dump byte for byte) for the
iPod photo and the iPod Video, but neither has been tried on an iPod yet. Test on both, then mark
them tested in `README.md`, `docs/DEVELOPERS.md` and the website.

## 4. Custom renames

`--rename OLD=NEW` for any English menu string that fits its slot (same length or shorter), with
the same content checks. `--find TEXT` already shows how many bytes each slot allows. In the app:
a list of renames you can edit.

## 5. Patch catalogue as data

One file per model/firmware (offsets, original bytes, context, pictures) instead of the `MODELS`
table in `scripts/patch.py`, so a new firmware build is a data change, not a code change.

## 6. More browse orders

For example Label → Albums, or Composer → Albums. The method is in `docs/REVERSE_ENGINEERING.md`
(script VM, handler functions, global name = base + function index).

## 7. Other languages

The renames only touch the English UI block. The other language blocks need their own offsets and
wording.

## 8. Read-only resource viewer

Browse a firmware's strings, then its pictures (the 4G/photo and 5G picture header formats are
known) and fonts, without changing anything. A base for choosing what to customise next.

## 9. Research: 4th gen boot logo and pictures

Flipping the 4G's grey 84×100 apple in osos did not change the boot logo (tested), so the 4G's
boot logo lives elsewhere, probably in the flash bootloader. Also check whether the 4G has a
"Do not disconnect" picture in osos that `--dnd` could replace (it would be greyscale, 2 bits per
pixel).

## 10. More models and firmware builds

Other iPod Video firmware builds and later models (the 5.5G and nano 1G are done). Each one is a separate port:
find the offsets on a copy (`docs/REVERSE_ENGINEERING.md`), add them to `MODELS` in `patch.py` with
enough context to reject other builds, test on copies, then on a device.

## 11. Update check (built 2026-12-06, for the public beta)

- [x] At launch the app asks GitHub's releases API (pre-releases included) and, when a newer version
      exists, shows "Version X is available" in the toolbar, linking to its release page
      (`UpdateCheck.swift`). Off in Settings ("Check for new versions"); never in demo mode.
      `CLICKWHEEL_UPDATE_AS=0.1.0` pretends to be an older version, to see the notice.

Original note:

A "new version available" notice in the app, checked against the GitHub Releases API (latest
release tag vs `CFBundleShortVersionString`), with a link to the download page. Sparkle (automatic
download and install) is optional. Moved out of Release 1.0 on 2026-11-30.

## 12. Features from iPod Enhanced (iPod Video 5G and 5.5G)

Source: [sd-zhang/ipod-enhanced](https://github.com/sd-zhang/ipod-enhanced) (MIT license, © 2026
sd-zhang; local copy looked at 2026-12-05). Its 5.5G target is built on Apple's 1.3 firmware
(`iPod_25.1.3.ipsw`, member `Firmware-25.6.3`). **Our 5.5G backup has exactly that osos**
(SHA-256 `784ae3d5…db6bb251`, osos at partition `0x5000`), so its addresses apply to our
firmware unchanged. The 5G and 5.5G run the same osos (see the 5.5G port), so the same edits
should work on the 5G: confirm with the 5G backup before building.

If we reuse their code or offsets: credit the project and add its MIT notice to
`THIRD_PARTY_NOTICES.txt`. Every edit still goes through `MODELS` with original bytes and context,
and is tested on our copies and then on the user's iPods (5G and 5.5G).

Two kinds of change, which matter for how hard each item is:
- **Byte edits** (a few instructions changed in place): fit our current patch model as-is.
- **Extension code** (new C/assembly code appended after osos's logical end, startup endpoints at
  osos `+0xe8`, `+0x308`, `+0xdec` moved, new menu resources and script-VM functions): our patcher
  can't do this yet. It needs a shared "extension" build (all such features linked together into
  one code blob, shipped prebuilt in the app, so no compiler on the user's Mac), and a way to turn
  single features on and off inside that blob. Watch out for the hibe image (stale resume after a
  write: restart with Menu + Select).

In the order we plan to build them:

### 12a. Clicker: Speaker / Headphones: done, tested on a device
- [x] Settings → Clicker cycles **On → Off → Speaker → Headphones**, so the click can go only
      through the built-in speaker and not the headphones. Apple left all four choices in the
      firmware but limits the cycle to two, and the two hidden ones have their outputs swapped.
      Byte edit: 9 instructions (osos `0x192368`, `0x192394`, `0x192398`, `0x1923a4`, `0x1923a8`,
      `0x193804`, `0x19381c`, `0x193e3c`, `0x193e4c`). No new code, labels are Apple's own
      (translated). Device test: all four modes, with and without music playing, and after a
      restart.
      **Built 2026-12-05:** `--clicker` (5G and 5.5G) and the app switch "Choose where the clicker
      sounds"; the 9 instructions checked by disassembling our own copy (the click routine at osos
      `0xA69DC`: bit 0 = speaker, bit 1 = headphones, so Apple's hidden choices were swapped). Builds
      on the 5.5G backup and both 5G copies; off again gives the input byte for byte. Tested on a
      device by the user: works (2026-12-05).

### 12b. Easier Quick Scroll activation (optional switch)
- [ ] The letter overlay when you spin fast through a long list starts with about 20% less wheel
      movement. Byte edit: 1 instruction (osos `0x23a534`, `cmp r1,#16` → `cmp r1,#13`). An
      option in the app, off by default; the user tries it on the device first.

### 12c. Hold Menu → main menu (probably already there)
- [ ] Apple's 5G guide documents holding Menu to jump to the main menu, and iPod Enhanced says the
      5.5G already has it in stock firmware 1.3 (they only added it to the 4G). Check on both
      iPods first; only if it's missing is there anything to build.

### 12d. Now Playing menu: hold Center (wanted)
- [ ] Hold Center on Now Playing opens a menu: **Browse Album, Browse Artist, Browse Composer**
      (shown as **Browse Producer** when the Composers rename is on), **Shuffle** (Off / Songs /
      Albums), **Repeat** (Off / One / All), **Sleep Timer**, **Add to On-The-Go** (and *Remove
      from On-The-Go* while playing from that playlist). A short press still works as before.
- Extension code: two method pointers (osos `0x4fcd68`, `0x4fcd78`), prefixes on scripts 4244 and
  4239, new script functions 5093–5099, new menu/view resources and strings, and `actions.c`
  (about 110 lines).
- Browse Composer is ours: iPod Enhanced has only Album and Artist. Needs the composer of the
  playing track and the native Composers → Albums screen (open Composers is script #211, see the
  5G port notes), plus a caption that follows the rename.
- Their 5.5G build with this menu boots, but playback hasn't been reported yet: expect device
  testing to take a few rounds.
- **Stage 1, the layout (built 2026-12-05; 5G device-tested 2026-12-05: starts, label albums in catalog order, renames, clicker, playback, Menu + Select restart all work; switched off again, still works. 5.5G device-tested 2026-12-05 too: starts, all tweaks, playback, sleep/wake, Menu + Select restart. That 5.5G has old FAT leftovers after hibe: the moved block now ends at the first run of zeros as long as the shift, its length is in the header):** `scripts/extension.py`.
  osos is a fixed 256 KiB longer (`0x776000`), and everything after it moves down as one block
  (5.5G 38 MiB, 5G 55 MiB including the unlisted data after hibe). A header at osos `0x736000`
  records the 12 words changed in place (15 with the menu), each checked against Apple's value. patch.py works on
  `strip()` of the input and builds the extension again at the end. The writer accepts a layout
  change only when both images check out and nothing else changes along; it writes the directory
  last, in 1 MiB runs, with real progress. Hidden experiment `exp-layout` (no visible change; the
  script table and the Menu/Str/View directories are read from copies). Tests: synthetic
  `tests/test_extension.py` (round trips, refusals, layout writes, an interrupted write) and the
  real-dump round trips with every switch. The extension uses about 110 KB of the free memory after
  the image (as in iPod Enhanced's build).
- **Stage 2, the menu (built 2026-12-05; device-tested on the 5G 2026-12-05: every action, Browse Producer, with all other tweaks; switching the catalog order off and on with the menu on wrote 4 sectors. The 5.5G: device-tested 2026-12-06):** `--npmenu` and the app
  switch "Hold Center on Now Playing for a menu". `scripts/nowplaying.py` + `nowplaying/actions.c`
  (ported; its output is byte-identical to iPod Enhanced's except the added Browse Composer row,
  script 5100 and two strings). Browse Composer: track field `+0x3C`, query filter `+0x428`, mode 7,
  selector `0x110`, found in the track filter `0x1142A8` (REVERSE_ENGINEERING.md); the label says
  Producer with the Producers rename. Tests: 33 emulator tests on the built firmware
  (`tests/native/`, Browse Composer in every browse test; two deliberate faults were caught), the
  real-dump round trips with the menu and every switch, the code's rebuild check. The extension now
  uses ~127 KB.

- [x] App: after a successful Apply the iPod's music volume stayed unmounted, so the catalog list
      was checked only at the next connect (seen 2026-12-05: the label view was unsorted because
      Finder had removed the list). Now an Apply with the catalog order on mounts the volume again,
      adds the list if it's missing, and only then shows the success screen with Eject (tested on the
      5G, 2026-12-05).
- [x] The app kept one folder per model when an iPod reports no serial number (`iPod-55g`), so two
      5.5Gs shared it and overwrote each other's firmware copy. Now `iPod-<model>-<FireWire GUID>` (the
      USB serial number, or SysInfo's FirewireGuid); Apple's original pictures are copied in from the
      shared folder, nothing is moved or deleted (2026-12-05; seen working with a 5.5G). The USB lookup
      also took the Apple hub / USB-C adapter in front of the iPod for the iPod (product 4111 instead
      of 4617; a nano behind a hub would have read as a 5G): it now takes the deepest Apple USB device
      that isn't a hub, in the app and in `scripts/usb_product.py` (`tests/test_usb_product.py`).

### 12f. Now Playing menu: names as titles and Options… (built 2026-12-05; device-tested on the 5G and the 5.5G 2026-12-06)
- An extension built by an older Clickwheel no longer fails the check (the 5G showed every switch off
  after the menu code changed): intact (header, payload checksum, words) means 'outdated', and
  Apply rebuilds it; only a damaged one is refused.
- [x] Browse Album / Artist / Composer title the screen with the name itself (Apple's own title
      properties, with the name's row in Apple's list), else the fixed title.
- [x] Options… in the app (`--npmenu ROWS`): choose which rows the menu shows (at least one).
      Changing them only rewrites the extension (no images move).
- Tests: 38 emulator tests (the title each browse asks for, with and without the row; the row is the
  name in Apple's list; a menu without Browse Artist and On-The-Go), real-dump round trips with
  chosen rows.

### 12h. Browse Label in the Now Playing menu (built 2026-12-05, device-tested on the 5G and the 5.5G 2026-12-06)
- [x] **Browse Label** (Browse Genre without the Labels rename) in the hold-Center menu. It opens what
      picking the playing song's label opens, following the label switches: Artists, Composers or
      the label's albums (in catalog order with that switch). The title is the label's name. A new
      row in Options…; an iPod with the menu from an earlier version reads as outdated and gets
      the row with the next Apply (no images move).
- Code: the genre select method (record `0x4FCD80`) points at `actions_genre`; script 5101; strings
  `0x7111`/`0x7112`; hide bit 15. Tests: 42 emulator tests, including Browse Label against Apple's
  own label pick for each of the three switches.

### 12g. Reorder the Music menu (built 2026-12-05, device-tested on the 5G and the 5.5G 2026-12-06)
- [x] `--musicorder [ORDER]` and the app switch "Reorder the Music menu" with Options… (drag the
      rows). The Music menu is Menu resource `0x5F78`: 10 rows of 40 bytes, each with its own label,
      command and visibility condition, so any order works in place (no extension). Default: Composers
      where Artists is. The app's preview follows the order.
- [x] The main menu follows the order (built 2026-12-06): the music items turned on in Settings ›
      Main Menu (Menu `0x5E1E`, rows 3–11) are rearranged the same way; Radio keeps its place after
      Speakers. Each row is shown by its string id (scripts 3995 → 3993: the setting for that id, then
      the renderer finds the row by id), so the settings stay with their items. An iPod ordered by the
      previous build reads as outdated; Apply adds the main menu. Device-tested 2026-12-06.
- [x] Settings › Main Menu follows too (built and device-tested 2026-12-06): Menu `0x6018` rows 1–10, all ten music
      items (Radio included; Apple's own order there has Audiobooks before Genres). Each row toggles
      the setting of its own id (command 4320 reads the selected row), so rows move whole.

### 12e. Disc headings and numbered Quick Scroll (to decide)
- [ ] In an album with several discs (songs tagged *disc 1 of 2*, *2 of 2*), the song list gets
      small **Disc 1**, **Disc 2** headings with thin lines between the discs (not selectable).
      Spinning the wheel fast in such an album jumps from disc to disc and the popup shows the
      disc number instead of a letter. Single-disc albums are unchanged.
- Extension code: `disc_separators.c`, `disc_render.c`, `disc_fast_scroll.c` with hooks (about
  700 lines), the largest of these features. Build after 12d, once the extension build exists.
