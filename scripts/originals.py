"""Apple's original pictures, kept on the iPod itself (and on the Mac as a copy).

A custom "Do not disconnect" picture or boot logo replaces Apple's in the firmware, at the same place
and the same size; so do the dark mode's recoloured pictures (exp-darkbg, darkmode.INPLACE: one file
of records for all of them). Switching it off again needs Apple's picture, so Clickwheel keeps it in the hidden
folder .clickwheel/originals on the iPod's music volume, where any Mac finds it, and in the iPod's
folder on the Mac. Files are <model>-<patch>.bin (Apple's pixels as patch.py reads them) and count
only when their sha256 is Apple's (patch.original_sha256): a damaged or other file is never used.

  originals.py sync   --model M -i FIRMWARE --mac DIR [--ipod VOLUME]   copy what's missing, both ways
  originals.py status --model M -i FIRMWARE --mac DIR [--ipod VOLUME]   the same, without writing

VOLUME is the iPod's mounted music volume (e.g. /Volumes/iPod); its folder is .clickwheel/originals.

FIRMWARE is a copy of the iPod's firmware partition (the app's ipod.bin): when it still has Apple's
picture (for the boot logo also flipped), that is saved too, so Apple's picture is on the iPod before
a custom one first replaces it. The app runs sync at Apply, before the music volume is unmounted.
Prints a JSON report: per picture patch whether a valid copy is on the iPod, on the Mac and in the
firmware, what was copied, and any errors (e.g. a full or read-only volume).
"""
import argparse, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import darkmode     # noqa: E402
import extension    # noqa: E402
import patch        # noqa: E402

README = """Clickwheel keeps Apple's original pictures here (the "Do not disconnect" picture and the
boot logo), so that a custom picture can be switched off again from any Mac. Please don't delete
these files while your iPod shows a custom picture. They hold no personal data.
"""


def firmware(path, model):
    """The partition as patch.py judges it: without the iPod Video's extension."""
    with open(path, 'rb') as f:
        buf = f.read()
    m = patch.MODELS[model]
    if len(buf) != m['part_size']:
        raise ValueError(f'{path} is {len(buf)} bytes, not a {m["name"]} firmware partition')
    if m.get('extension') and extension.is_extended(buf):
        buf = extension.strip(buf)
    return buf


def run(model, fw_path, mac, ipod=None, write=True):
    buf = firmware(fw_path, model)
    patches = dict(patch.MODELS[model]['patches'])
    # the dark mode's pictures in Apple's place (exp-darkbg), where the extension has them (the iPod Video)
    if 'exp-darkbg' in patch.MODELS[model].get('extension_features', ('npmenu', 'exp-darkbg') if patch.MODELS[model].get('extension') else ()):
        patches['exp-darkbg'] = {'pictures': darkmode.APPLE_SHA256}
    folders = {'ipod': ipod, 'mac': mac}
    report = {'ok': True, 'patches': {}, 'copied': [], 'errors': []}
    for n in patch.picture_patches(patches):
        p = patches[n]
        have = {k: d is not None and patch.saved_original([d], model, n, p) is not None for k, d in folders.items()}
        in_fw = patch.apple_picture(buf, p)
        data = in_fw
        if 'pictures' in p:             # a set: each picture from the firmware or a saved (older) file
            pics = patch.set_originals(buf, p, [d for d in (ipod, mac) if d is not None], model, n)
            data = None if pics is None else patch.pack_pictures(pics)
        for k in ('ipod', 'mac'):
            if data is None and have[k]:
                data = patch.saved_original([folders[k]], model, n, p)
        if write and data is not None:
            for k in ('ipod', 'mac'):
                if folders[k] is None or have[k]:
                    continue
                try:
                    patch.save_original(folders[k], model, n, p, data)
                    have[k] = True
                    report['copied'].append(f'{n} -> {k}')
                except OSError as e:
                    report['errors'].append(f'{n}: cannot save on the {"iPod" if k == "ipod" else "Mac"} '
                                            f'({folders[k]}): {e.strerror or e}')
        report['patches'][n] = dict(have, firmware=in_fw is not None)
    if write and ipod is not None and any(r['ipod'] for r in report['patches'].values()):
        readme(ipod)
    report['ok'] = not report['errors']
    return report


def readme(folder):
    """A note for whoever finds the folder (best effort: the pictures matter, not this)."""
    path = os.path.join(folder, 'README.txt')
    try:
        if not os.path.exists(path):
            with open(path, 'w') as f:
                f.write(README)
    except OSError:
        pass


def ipod_folder(volume):
    """The originals folder on the iPod's music volume, which must be mounted (else a folder of that
    name would be made on the Mac's own disk)."""
    if not os.path.ismount(volume):
        raise ValueError(f'{volume} is not a mounted volume; nothing was saved on the iPod')
    return os.path.join(volume, '.clickwheel', 'originals')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('command', choices=('sync', 'status'))
    ap.add_argument('--model', required=True, choices=sorted(patch.MODELS))
    ap.add_argument('-i', '--input', required=True, help='a copy of the firmware partition')
    ap.add_argument('--mac', required=True, help='the folder on the Mac (next to the firmware copy: originals)')
    ap.add_argument('--ipod', metavar='VOLUME', help='the iPod\'s mounted music volume')
    a = ap.parse_args(argv)
    try:
        rep = run(a.model, a.input, a.mac, a.ipod and ipod_folder(a.ipod), write=a.command == 'sync')
    except (OSError, ValueError, extension.ExtensionError) as e:
        rep = {'ok': False, 'patches': {}, 'copied': [], 'errors': [str(e)]}
    print(json.dumps(rep))
    return 0 if rep['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
