"""The Now Playing menu's committed code (scripts/nowplaying/actions.bin) and its builder.
The menu itself is tested on real dumps (test_real_backups.py) and in the emulator (tests/native/)."""
import hashlib, json, os, shutil, subprocess, sys, unittest

from helpers import ROOT  # noqa: F401  (puts scripts/ on sys.path)
import extension
import nowplaying

DEV_PYTHON = os.path.join(ROOT, '.venv-dev', 'python', 'bin', 'python3')


class NowPlayingCode(unittest.TestCase):
    def test_committed_code_matches_its_metadata(self):
        blob, meta = nowplaying.code()
        self.assertEqual(meta['address'], extension.PAYLOAD)
        self.assertEqual(sorted(meta['symbols']), ['actions_album', 'actions_artist', 'actions_composer', 'actions_genre'])
        for name, at in meta['symbols'].items():
            self.assertTrue(extension.PAYLOAD <= at < extension.PAYLOAD + len(blob), name)
            self.assertEqual(at % 4, 0, name)
        # every method the extension changes is Apple's original in APPLE_WORDS
        for o, (apple, name) in nowplaying.METHODS.items():
            self.assertEqual(extension.APPLE_WORDS[o], apple)

    @unittest.skipUnless(os.path.exists(DEV_PYTHON) and shutil.which('clang'), 'needs the dev toolchain (.venv-dev)')
    def test_committed_code_is_a_fresh_build(self):
        r = subprocess.run([DEV_PYTHON, os.path.join(ROOT, 'tools', 'build_nowplaying.py'), '--check'],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_loads_in_the_apps_isolated_python(self):
        """The app runs scripts with python -I (no script folder on sys.path) and loads extension.py by
        its path, as write_fd.py does: the Now Playing code must still be found."""
        code = ('import importlib.util, sys; '
                f'spec = importlib.util.spec_from_file_location("extension", {os.path.join(ROOT, "scripts", "extension.py")!r}); '
                'm = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); '
                'n = m._nowplaying(); print(n.code()[1]["size"])')
        r = subprocess.run([sys.executable, '-I', '-B', '-c', code], capture_output=True, text=True, cwd='/')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(int(r.stdout), nowplaying.code()[1]['size'])

    def test_script_records(self):
        r = nowplaying.make_record(5100, b'\x43\x05\x01', parameters=1)
        self.assertEqual(r[:10], bytes.fromhex('ec13 0100 0000 0600 0400'.replace(' ', '')))
        self.assertEqual(r[10:], b'\x43\x05\x01\x00\x00\x00')
        with self.assertRaises(ValueError):
            nowplaying.make_record(0xFFFF, b'')


if __name__ == '__main__':
    unittest.main()
