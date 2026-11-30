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

# 640×400 points of content, matching the background; the icons sit either side of its arrow.
window_rect = ((200, 120), (640, 400))
icon_size = 128
text_size = 13
icon_locations = {appname: (170, 185), "Applications": (470, 185)}
hide_extensions = [appname]              # "Clickwheel", not "Clickwheel.app"
default_view = "icon-view"
show_status_bar = False
show_tab_view = False
show_toolbar = False
show_pathbar = False
show_sidebar = False
