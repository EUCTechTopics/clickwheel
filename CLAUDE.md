# CLAUDE.md: notes for working on Clickwheel

Clickwheel is a macOS app (SwiftUI, `app/`) that makes small changes to the firmware of click-wheel
iPods: the 4th generation, the photo / color, the Video (5G and 5.5G) and the nano (1st gen). The app
runs the Python scripts in `scripts/` (bundled into the app). Users change their iPod **only through
the app**; there is no Terminal or agent workflow for patching a device. Technical details, the bytes
of every patch and the compatibility table are in `docs/DEVELOPERS.md`; how the patches were found in
`docs/REVERSE_ENGINEERING.md`; plans in `docs/ROADMAP.md`; releases in `docs/RELEASING.md`.

## Hard rules

- **Never write to an iPod yourself.** Don't run anything that writes to `/dev/*` (`dd`,
  `diskutil eraseDisk/partitionDisk`, `write_fd.py write`, …), nor to its data volume: `mixes.py
  convert/undo` change the music database (`iPod_Control/iTunes/iTunesDB`). Device writes happen only
  in the app, started by the user. Test `mixes.py` on copies (and `tests/test_mixes.py`).
- **Music database changes must match what Finder writes.** Compare new structures byte for byte with
  Finder's own (see "Mixes: the music database" in `docs/DEVELOPERS.md`) and have the user check that
  Finder still syncs afterwards: a wrong header field once made Finder unable to read the iPod.
- **Don't open the real app while an iPod is connected without saying so:** it reads the iPod on
  connect, which shows the user a password / Touch ID dialog. For UI checks use demo mode (below).
- **Never commit firmware.** `firmware/`, `*.bin` and the app's copies in
  `~/Library/Application Support/Clickwheel` hold Apple's code. Only `scripts/patchdata/` (two small
  derived files, explained in DEVELOPERS.md) is allowed.
- **Don't publish Apple's logo:** no screenshots of the Startup preview on the site or in the README.
- **Patches are content-checked.** Every patch in `MODELS` (`scripts/patch.py`) needs the exact
  original bytes plus enough context to reject other firmware builds. Only change what can be
  verified on copies, and ask the user to test on a device.
- Raw disk access works only through Apple's `/usr/libexec/authopen` (`AuthOpen.swift`): a privileged
  helper gets "Operation not permitted" on removable disks, even with Full Disk Access (tried).

## Commands

```sh
python3 -m unittest discover -s tests          # run after any change to scripts/ (about 5 minutes with
                                               # firmware copies on this Mac, else about a minute)
CLICKWHEEL_QUICK_TESTS=1 python3 -m unittest discover -s tests   # skips test_real_backups: about a minute
python3 tests/test_mixes.py                    # one file (not `-m unittest tests.test_mixes`)
app/build_app.sh                               # build app/build/Clickwheel.app (bundled Python)
CLICKWHEEL_NO_PYTHON=1 app/build_app.sh        # quicker development build (uses /usr/bin/python3)
python3 scripts/patch.py --photo -i FILE.bin --check   # inspect a firmware copy; builds never touch a device
```

- Scripts the app runs must not call `/usr/bin/python3` (needs Apple's developer tools): use
  `sys.executable`, or `CLICKWHEEL_PYTHON` in shell scripts. After a script change, rebuild the app.
- Demo mode (no device access): `CLICKWHEEL_DEMO=<folder with an ipod.bin copy>` on
  `app/build/Clickwheel.app/Contents/MacOS/Clickwheel`. Screenshots for `site/images/`: see
  "Screenshots" in `docs/DEVELOPERS.md` (compress with `pngquant`).
- The website is `site/` (plain HTML/CSS), published by `.github/workflows/pages.yml` on push to main.

## Adding or changing a patch

1. Find it on a copy (`patch.py --find "Text"` for strings; `docs/REVERSE_ENGINEERING.md` for code).
2. Add it to the model's `patches` in `MODELS`, with original bytes and context; add tests in `tests/`.
3. If users see it: a switch in the app (`Models.swift`, `PatchID`), and the README, the website and
   `docs/DEVELOPERS.md` ("What the patches change").
