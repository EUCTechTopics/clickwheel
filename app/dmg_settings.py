# Layout of Clickwheel's disk image window, for dmgbuild (used by app/release.sh).
# dmgbuild -s app/dmg_settings.py -D app=PATH.app -D background=BG.tiff -D icon=VOLUME.icns "Clickwheel X" OUT.dmg
import os.path

app = defines["app"]                     # noqa: F821 (provided by dmgbuild)
appname = os.path.basename(app)

format = "UDZO"
filesystem = "HFS+"
files = [app]
symlinks = {"Applications": "/Applications"}
icon = defines.get("icon")               # noqa: F821 (the disk's own icon: the app icon)
background = defines["background"]       # noqa: F821 (app/make_dmg_background.swift, 1x + 2x TIFF)

# 660×400 points of content, matching the background; the icons sit either side of its arc.
window_rect = ((200, 120), (660, 400))
icon_size = 115
text_size = 13
icon_locations = {
    appname: (165, 168),
    "Applications": (495, 168),
    # the hidden files, far below the window (in case Finder shows hidden files)
    ".background.tiff": (170, 1000),
    ".VolumeIcon.icns": (330, 1000),
    ".DS_Store": (490, 1000),
}
hide_extensions = [appname]              # "Clickwheel", not "Clickwheel.app"
default_view = "icon-view"
show_status_bar = False
show_tab_view = False
show_toolbar = False
show_pathbar = False
show_sidebar = False
