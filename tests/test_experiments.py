"""The experiments (scripts/experiments.py) are well formed and never touch bytes a real patch uses."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
from experiments import EXPERIMENTS  # noqa: E402
import patch  # noqa: E402


def spans(p):
    out = [(o, o + len(old)) for o, old, new in p.get('edits') or []]
    for a, pre, b, post in p.get('context', []):
        out += [(a, a + len(pre)), (b, b + len(post))]
    return out


class Experiments(unittest.TestCase):
    def test_well_formed(self):
        for model, exps in EXPERIMENTS.items():
            self.assertIn(model, patch.MODELS)
            for n, p in exps.items():
                self.assertTrue(n.startswith('exp-'), n)
                self.assertTrue(p['desc'])
                self.assertTrue(p['edits'], n)
                for o, old, new in p['edits']:
                    self.assertEqual(len(old), len(new), f'{n} at {o:#x}')
                    self.assertNotEqual(old, new, f'{n} at {o:#x}')
                self.assertNotIn(n, patch.MODELS[model]['patches'])

    def test_no_overlap_with_patches(self):
        for model, exps in EXPERIMENTS.items():
            used = [s for p in patch.MODELS[model]['patches'].values() if p.get('edits') for s in spans(p)]
            for n, p in exps.items():
                for a, b in [(o, o + len(old)) for o, old, new in p['edits']]:
                    for c, d in used:
                        self.assertFalse(a < d and c < b, f'{n} {a:#x} overlaps a patch at {c:#x}')


if __name__ == '__main__':
    unittest.main()
