"""Experimental firmware changes, for development only (Clickwheel shows them when Experiments is turned on
in its Settings; see "Experiments" in docs/DEVELOPERS.md).

Each experiment has the same form as a patch in patch.py's MODELS (partition offsets, the exact original
bytes and enough context to refuse any other firmware build), and patch.py treats it like one, except:
- an experiment that doesn't match the firmware is simply not offered (it never makes an iPod
  "not patchable");
- a build with --exact puts an experiment that isn't asked for back to Apple's bytes, so any normal Apply
  removes experiments again.
"""

EXPERIMENTS = {
    '5g': {
        'exp-lab': {
            # A harmless, visible change to test the experimental build route end to end: the English
            # "Extras" (main menu and two lists, 7-byte slots) becomes "Lab".
            'desc': 'Test: the English "Extras" menu is called "Lab"',
            'edits': [(o, b'Extras', b'Lab\x00\x00\x00') for o in (0x4B5AA0, 0x4B7F68, 0x4B8910)],
            'context': [],
        },
    },
}
