"""Settings > Clickwheel (scripts/clickwheelscreen.py) on Clickwheel's built firmware, in the ARM emulator:
Apple's widget code builds the screen and the Settings list, and Apple's script VM runs the new scripts.
Developers only:  .venv-dev/python/bin/python3 -m unittest discover -s tests/native -v
(skipped without unicorn or without a 5G/5.5G firmware dump on this Mac). No device access.
"""
import os
import sys
import unittest

try:
    import harness as H
    from harness import APP, RENDERER, UI, TRUE, FALSE, word
    STOCK = H.apple_osos()
except ImportError:                     # no unicorn (e.g. /usr/bin/python3, CI)
    STOCK = None

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'scripts'))
import clickwheelscreen as C  # noqa: E402
import nowplaying as N  # noqa: E402

ROWS = ['Version 0.14.0 (412)', 'Genres > Labels', 'Label > Albums', 'Composers > Producers', 'Podcasts > Mixes',
        'No volume limit', 'Now Playing menu', 'Dark mode: Magenta']


@unittest.skipUnless(STOCK, 'needs unicorn (.venv-dev) and a 5G/5.5G firmware dump')
class ClickwheelScreenNative(unittest.TestCase):
    def build(self, features=('npmenu',), rows=ROWS):
        image, _ = H.extension.build_osos(STOCK, set(features), screen=rows)
        return image

    def captions(self, image, view):
        m = H.Widgets(image)
        o, size = H.resources(image)['View'][0x5e15]
        record = next(r for r in N.records(image[o:o + size]) if word(r, 12) == view)
        root = m.construct(record)
        menu = m.children(m.children(root)[1])[0]
        m.call(0x23cb0c, menu)
        out = []
        for index in range(m.read(menu + 0xb8)):
            pointer = m.call(0x1bf740, m.item(menu, index))
            out.append(bytes(m.cpu.mem_read(pointer, 64)).split(b'\0')[0].decode())
        self.assertEqual(m.debug, [])
        return out

    def vm(self, image):
        m = H.VMWidgets(image)
        for typ, raw, atom, vt in ((2, APP, 0x1392, 0x66fe10), (3, RENDERER, 0x1393, 0x66fa6c), (33, UI, 0x13a4, 0x670fbc)):
            m.write(raw, vt)
            m.bind(atom, typ, raw)
        for atom in range(0x1394, 0x1398):
            m.write(m.globals + 4 * (atom - 5010), FALSE)
        return m

    def selector_hook(self, m, typ, selector, fn):
        ptr, virtual = m.member(typ, selector)
        vt = {2: 0x66fe10, 3: 0x66fa6c, 33: 0x670fbc}[typ]
        m.hook(m.read(vt + ptr) if virtual else ptr, fn)

    def test_screen_shows_the_rows(self):
        for features in (('npmenu',), ('exp-layout',)):
            self.assertEqual(self.captions(self.build(features), C.VIEW), ROWS)

    def test_settings_has_clickwheel_after_about(self):
        # (the emulator can't build Apple's Settings list itself: its rows need providers it lacks)
        stock = H.resources(STOCK)
        about = N.records(STOCK[stock['Menu'][0x6016][0]:][:stock['Menu'][0x6016][1]])
        for features in (('npmenu',), ('exp-layout',)):
            image = self.build(features)
            o, size = H.resources(image)['Menu'][0x6016]
            rows = N.records(image[o:o + size])
            self.assertEqual(rows[:1] + rows[2:], about)           # Apple's rows, unchanged
            new = bytearray(rows[1])
            self.assertEqual(word(new, 12), C.OPEN * 4 + 2)
            self.assertEqual((word(new, 4), word(new, 24), word(new, 32)), (0x22, C.S_TITLE, C.S_TITLE))
            # otherwise About's row: its row widget, key script and arrow
            for at in (0, 8, 16, 20, 28, 36):
                self.assertEqual(word(new, at), word(about[0], at))
            o, size = H.resources(image)['Str '][C.S_TITLE]
            self.assertEqual(image[o:o + size], b'Clickwheel\0')

    def test_now_playing_menu_still_builds(self):
        image = self.build()
        self.assertEqual(self.captions(image, 0x710a)[:2], ['Browse Album', 'Browse Artist'])

    def test_one_row_and_many_rows(self):
        for rows in (['No changes'], [f'Row {i}' for i in range(C.MAX_ROWS)]):
            self.assertEqual(self.captions(self.build(rows=rows), C.VIEW), rows)

    def test_the_screen_shows_the_view(self):
        m = self.vm(self.build())
        calls = []
        for typ, selector in ((3, 0x9d), (3, 0xb6)):
            self.selector_hook(m, typ, selector,
                               lambda selector=selector: calls.append((selector, m.reg(1))) or 0)
        self.assertEqual(m.run(C.SCREEN, 0), TRUE)
        self.assertEqual(calls, [(0x9d, C.BACKGROUND), (0xb6, C.VIEW)])
        self.assertEqual(m.run(C.NOTHING, 0), TRUE)

    def test_open_is_apples_settings_opener_with_the_new_title_and_screen(self):
        # Apple's 4305 opens Settings: 4020(0x80, its title), APP.0x88(4306), 4073(). (The title call
        # needs more of the firmware than the emulator supplies: compared as code instead.)
        tcmd = H.resources(self.build())['TCmd'][0x2380]
        functions = N.script_functions(self.build()[tcmd[0]:tcmd[0] + tcmd[1]])
        code = functions[C.OPEN][10:]
        apple = functions[4305][10:]
        self.assertEqual(apple[:7], N.symbol(4020) + b'\x39' + N.integer(0x80))
        self.assertEqual(code[:7], apple[:7])
        rest = N.op(0x3A, 2) + b'\x02' + N.method(0x88, N.symbol(C.SCREEN)) + N.call(4073) + b'\x43\x05'
        self.assertEqual(code[7:10] + code[10:10 + len(rest)], N.integer(C.S_TITLE) + rest)
        self.assertEqual(apple[10:10 + len(rest) - 2].replace(N.symbol(4306), N.symbol(C.SCREEN)), rest[:-2])


if __name__ == '__main__':
    unittest.main()
