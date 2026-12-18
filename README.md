# Clickwheel

**Small changes to your click-wheel iPod, made on your Mac.** Rename menus, browse your music by
record label, remove the European volume limit, or turn the Apple logo upside down. No Windows,
no iPodWizard, no command line.

**[⬇ Download Clickwheel for Mac](https://github.com/EUCTechTopics/clickwheel/releases)**
(beta: take the newest version at the top)

**Public beta:** please tell us how it went, also when everything worked:
[report it here](https://github.com/EUCTechTopics/clickwheel/issues/new/choose) with Help ▸ Copy
Diagnostics pasted in. Clickwheel updates itself: it shows new versions and installs them with one click.

macOS 14 or later · Apple Silicon and Intel · signed and notarized by Apple · free and open source ·
**[Website](https://euctechtopics.github.io/clickwheel/)**

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="site/images/app-dark.png">
  <img src="site/images/app-light.png" alt="Clickwheel with an iPod photo: a switch for each change on the left, all off, and a preview of the iPod's Music menu on the right" width="720">
</picture>

---

## What you can change

Every change is a switch. Turn on what you like, press **Apply**, and you're done. Switch
everything off and press Apply to put Apple's original software back.

| Change | What it does |
|---|---|
| **Now Playing menu** *(beta)* | Hold the center button on Now Playing: **Browse Album**, **Browse Artist**, **Browse Composer** (Producer, with that rename), **Browse Genre** (Label, with that rename; it opens what picking the label opens), **Shuffle**, **Repeat**, **Sleep Timer**, **Add to On-The-Go**. Browsing shows the album, artist, composer or label's name as the title. **Options…** chooses which of these the menu shows. The first Apply takes about a minute: Clickwheel makes room on the iPod. With it, **Settings › Clickwheel** (right after About) lists every change Clickwheel made on that iPod, and the Clickwheel version that made them. *iPod Video and iPod 4th generation.* |
| **Reorder the Music menu** | Put Playlists, Artists, Albums, Songs, Genres, Composers and the others in your own order, for example Composers (or Producers) where Artists is. **Options…** lets you drag them, and untick the ones you don't use to hide them. The same order applies to the items you've added to the main menu and to the list of them in Settings › Main Menu. *iPod Video and iPod 4th generation.* |
| **Flip the Apple logo upside down** | The Apple logo you see while the iPod starts up is upside down. Or use your own picture. |
| **A new "Do not disconnect" picture** | Shown while the iPod is connected to your Mac: a drawing of an iPod with its cable instead of Apple's picture, or your own (Option-click the switch). |
| **Rename the main menu title** | The main menu says your own text (up to 7 characters) instead of **iPod**. |
| **Choose where the clicker sounds** | Settings → Clicker also offers **Speaker** (the click only from the iPod's own speaker, not in your headphones) and **Headphones**. Apple built these choices in but hid them. *iPod Video.* |
| **Remove the volume limit** | Lifts the maximum volume of European iPods. *Loud music can damage your hearing.* |
| ***For organising your music*** | *Browse by record label and producer, and DJ mixes under their own menu. In the app these are in their own section.* |
| **Rename Genres to Labels** | The Genres menu is called **Labels**. For people who use the Genre field for the record label. |
| **Open a label to see its albums** | Picking a label lists all its albums straight away, without a list of artists or composers first. Instead of the switch below. *iPod 4th generation, photo / color and Video.* |
| **Open a label to see its composers** | Picking a label (or genre) lists its **composers**, then albums, then songs, instead of artists. |
| **Rename Composers to Producers** | The Composers menu is called **Producers**. For people who keep the producer in the Composer field. |
| **Rename Albums to Releases** | The Albums menus are called **Releases** (also Shuffle's choice and All Releases), and Browse Album in the Now Playing menu becomes Browse Release. The first Apply takes about a minute: Clickwheel makes room on the iPod. *iPod 4th generation, iPod Video and iPod 1st generation (not yet tested on an iPod Video).* |
| **Rename Songs to Tracks** | The Songs menus are called **Tracks**, also Shuffle Tracks and All Tracks. *Every iPod Clickwheel supports (tested on a 1st generation so far).* |
| **List a label's albums by catalog number** | Under Labels, albums are listed by the catalog number in their name, like `Unity [AL040]`: the first release first. Albums and Artists stay A–Z. *iPod Video and iPod 4th generation (not yet tested on a 4th generation).* |
| **Mixes** (for DJ sets) | The Podcasts menu is called **Mixes** (or a name you choose), and your DJ mixes go there: playlists named `mix_…` in Music become series, with episode numbers and dates, and the iPod remembers where you stopped. *Off until you turn it on in Clickwheel ▸ Settings. iPod 4th generation, photo / color and Video.* |

The renames change the English menus only. Your music, playlists and settings aren't touched.
Mixes and the catalog order are the changes that touch the iPod's list of music: Mixes turns the
songs of your mix playlists into episodes, and the catalog order adds a list of your albums by
catalog number (Finder removes it when it syncs; Clickwheel adds it back, by itself after Apply, or
with Add Catalog Order). The music files stay as they are, and Prepare for Sync puts the list back
before you sync (Clickwheel keeps the original on the iPod itself, in a hidden folder).

## Does my iPod work?

| iPod | Software | What you can change |
|---|---|---|
| iPod 4th generation (click wheel, grey screen) | 3.1.1 | Menus, composers, volume limit, Mixes, the Now Playing menu, the Music menu order, Albums → Releases, the catalog order (not yet tested) |
| iPod photo / iPod color | 1.2.1 | Everything except the catalog order, the clicker choices and the Now Playing menu |
| iPod Video (5th and 5.5th generation) | 1.3 | Everything |
| iPod nano (1st generation) | latest | Menus, composers, volume limit, Apple logo |
| iPod (1st generation, scroll wheel) | 1.5 | Labels, Producers, Audiobooks → Mixies, the Music menu order, Label → Albums, Albums → Releases, Songs → Tracks, Settings › Clickwheel and the Now Playing menu (Browse, Shuffle, Repeat, Sleep Timer); not yet tested: Label → Composers, the main menu title. Through a firmware file (see below) |

The iPod needs:

- **the latest software Apple released for it.** On the iPod, look under Settings → About. If it's
  older, update it in Finder first.
- **to be set up for a Mac.** iPods that were set up on Windows aren't supported; Clickwheel tells
  you if yours is one of them.

Clickwheel checks your iPod's software byte for byte before it changes anything, and won't touch
an iPod or software version it doesn't know. iPods with an iFlash memory card work too (tested on
the 4th generation).

**Not tested on a real iPod yet** (beta reports welcome): the volume limit on a European iPod
photo.

## How to use it

1. **Download** Clickwheel, open the DMG and drag **Clickwheel** to **Applications**.
2. **Connect your iPod** and open Clickwheel. It shows your iPod, which changes are available and a
   preview of the iPod's menus.
3. **Choose your changes** with the switches.
4. Press **Apply**. macOS asks for your Mac password or Touch ID (Clickwheel needs it to reach the
   iPod's software), unless you gave it in the last few minutes. Keep the iPod connected until Clickwheel says it's done; this takes a few minutes.
5. Press **Eject**. The iPod restarts by itself with your changes.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="site/images/all-on-dark.png">
  <img src="site/images/all-on-light.png" alt="Clickwheel with every change switched on, the preview showing Labels and Producers, ready to Apply" width="720">
</picture>

**Your own pictures:** Option-click the Apple logo switch to pick your own picture instead (a BMP
file: 78×100 pixels on the iPod photo, 62×78 on the iPod Video and nano). The same goes for the
"Do not disconnect" switch: Option-click it for your own 100×100 BMP.

**After removing the volume limit:** on the iPod, go to Settings → Volume Limit and raise it.

**For DJ sets: your mixes under Mixes.** Turn on "Mixes" in Clickwheel ▸ Settings first; until
then the app doesn't show it.

1. In Music, make a playlist named `mix_` followed by the series, for example `mix_Summer Sets`,
   and put your mixes in it. (Another prefix, such as `set_`: Clickwheel ▸ Settings.)
2. Sync the iPod in Finder as usual, with that playlist.
3. Connect it to Clickwheel and press **Make Mixes** under the iPod on the right. The playlist's
   songs become the series "Summer Sets" under Mixes, and the playlist itself is hidden on the iPod.
   Like Finder's own podcasts, the mixes stay in Songs too, at the end (with titles starting with a number).
4. Turn on the **Rename Podcasts to Mixes** switch once (Option-click for your own name) and Apply.

Mixes are numbered by date ("#3 - …"; the oldest is #1, and the iPod lists the newest first). The date comes from the song's
comments in Music, written as the iPod shows dates (mm/dd/yyyy, for example `10/29/2026`), else
the date you added it to Music.
**Syncing:** before you sync in Finder, connect the iPod to Clickwheel and press **Prepare for
Sync**. It puts back the list of music Finder wrote, so Finder only syncs what's new (otherwise it
copies every mix again). Sync, then press Make Mixes, or turn on "Make Mixes automatically" in
Clickwheel ▸ Settings. Turn off "Automatically sync when this iPod is connected" in Finder, so it
waits for you. To stop using Mixes, turn it off in Settings with the iPod connected: the mixes go back into their
playlists, and Apply names the menu Podcasts again.

## An iPod that doesn't connect to this Mac

Some iPods only connect to another Mac: the 1st generation needs FireWire, for example, and Clickwheel
needs macOS 14. Then you change it in three steps:

1. **Read its firmware on that Mac**: Help ▸ Back Up an iPod on Another Mac… shows the commands (they
   only read).
2. **Open the file here** with File ▸ Open Firmware File…. Clickwheel recognises the model, shows the
   changes for it and the preview, and **Save for Another Mac…** makes a folder with the new firmware,
   your backup and two scripts.
3. **On that Mac**, `sudo ./write.sh disk3s2` (your firmware partition) puts it on the iPod: it only
   writes when the iPod has exactly the firmware you read, writes only what differs, and reads
   everything back. `restore.sh` puts your backup back.

## Is it safe?

Clickwheel only changes a few bytes of the iPod's software, and only in places it has checked
first. Before every change it reads your iPod and keeps a copy on your Mac. After writing, it reads
the iPod back to make sure everything arrived correctly. If something goes wrong halfway, the next
Apply finishes the job.

Still, you're changing your iPod's software, so you use Clickwheel at your own risk.

**If your iPod doesn't start** (in the app: Help ▸ If Something Goes Wrong):

1. Hold **Menu + Select** until the Apple logo appears. That restarts the iPod.
2. Right away, hold **Select + Play** until "Do not disconnect" or "Disk Mode" appears.
3. Connect it to your Mac, switch everything off in Clickwheel and press **Apply**.

As a last resort you can restore the iPod in Finder. That puts Apple's software back but **erases
the music** on it.

## Questions

**Will I lose my music?** No. Clickwheel only changes the iPod's software, not your music,
playlists or settings.

**Can I go back?** Yes. Switch everything off and press Apply. Restoring the iPod in Finder also
removes the changes (and erases the music).

**Can I switch a picture off on another Mac?** Yes. Before your own boot logo or "Do not disconnect"
picture replaces Apple's, Clickwheel keeps Apple's picture on the iPod itself (in a hidden folder),
so any Mac with Clickwheel can put it back.

**Does it go online?** Only for updates: when it opens (and once a day while it's open) it reads the
list of Clickwheel versions on its website, and sends nothing about you or your iPod. A new version
shows its release notes; **Install Update** downloads it, checks its signature, replaces the app and
reopens it (never while Clickwheel is writing to an iPod). Turn the check off, or let updates install
by themselves, in Clickwheel ▸ Settings.

**Why does it ask for my password?** macOS only lets apps reach the iPod's software with your
permission. Clickwheel never sees your password; macOS handles it.

**Do I need Windows or iPodWizard?** No. Clickwheel is a Mac app and does everything itself.

**Something went wrong or my iPod isn't recognised.** In the app, choose Help ▸ Copy Diagnostics
and [open an issue](https://github.com/EUCTechTopics/clickwheel/issues/new/choose) with it pasted
in. It doesn't contain your iPod's serial number.

## For developers

Clickwheel is open source. How it works, exactly which bytes each change touches, how to inspect
firmware files with the patcher, and how to build the app: **[technical guide](docs/DEVELOPERS.md)**. How the changes were found:
[reverse engineering notes](docs/REVERSE_ENGINEERING.md). What's planned:
[roadmap](docs/ROADMAP.md).

## License

[MIT](LICENSE) © 2026 Mathijs de Ruiter. Clickwheel contains no Apple software: it works on the copy
already on your iPod. The open-source software included in the app is listed in
[THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt) (in the app: Help ▸ Acknowledgements).

*Not affiliated with or endorsed by Apple. iPod is a trademark of Apple Inc.*
