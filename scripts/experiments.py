"""Experimental firmware changes, for development only (Clickwheel shows them when Experiments is turned on
in its Settings; see "Experiments" in docs/DEVELOPERS.md).

Each experiment has the same form as a patch in patch.py's MODELS (partition offsets, the exact original
bytes and enough context to refuse any other firmware build), and patch.py treats it like one, except:
- an experiment that doesn't match the firmware is simply not offered (it never makes an iPod
  "not patchable");
- a build with --exact puts an experiment that isn't asked for back to Apple's bytes, so any normal Apply
  removes experiments again.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import darkmode  # noqa: E402

DARK = ('Test: dark mode: black background, white text, an accent colour for the selection; album art '
        'and the "Do not disconnect" picture drawn for a dark background (with exp-darkbg: the pictures too, '
        'most of them in Apple\'s place, Apple\'s kept on the iPod)')

EXPERIMENTS = {
    '5g': {
        'exp-lab': {
            # A harmless, visible change to test the experimental build route end to end: the English
            # "Extras" (main menu and two lists, 7-byte slots) becomes "Lab".
            'desc': 'Test: the English "Extras" menu is called "Lab"',
            'edits': [(o, b'Extras', b'Lab\x00\x00\x00') for o in (0x4B5AA0, 0x4B7F68, 0x4B8910)],
            'context': [],
        },
        'exp-dark': {'desc': DARK, 'edits': darkmode.edits('blue', 0x4600), 'context': [],
                     'earlier': [darkmode.edits('blue', 0x4600, 2)]},
    },
    '55g': {
        'exp-dark': {'desc': DARK, 'edits': darkmode.edits('blue', 0x5000), 'context': [],
                     'earlier': [darkmode.edits('blue', 0x5000, 2)]},
    },
}

