"""Shift+Tab reverse walk (set BT, post-BS seam).

BS: labeluserdb (deep appearance-page chk row c14) refused
3x -- the 40-Tab forward budget does not reach it from page
start.  The walk now adds a shift+Tab reverse phase after
the forward phase: retrace, wrap past the start to the end
of the focus ring, descend to deep rows from the other
side, and break on re-entering the forward-checked segment
so an absent target costs one ring traversal.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.live import _keyboard_walk  # noqa: E402


class _Ring:
    """Cyclic focus ring: Tab +1, shift+Tab -1 (mod n)."""

    def __init__(self, n, target_pos=None, start=0):
        self.n = n
        self.pos = start
        self.target_pos = target_pos
        self.keys = []

    def probe(self):
        if self.pos == self.target_pos:
            return ("対象行",)
        return (f"row-{self.pos}",)

    def send(self, key):
        self.keys.append(key)
        if key == "Tab":
            self.pos = (self.pos + 1) % self.n
        elif key == "shift+Tab":
            self.pos = (self.pos - 1) % self.n


class ReverseWalkTests(unittest.TestCase):
    def test_deep_row_reached_via_reverse_wrap(self):
        # Target at ring position 45: past the 40-Tab forward
        # budget from 0, reachable by retracing + wrapping.
        ring = _Ring(60, target_pos=45)
        ok = _keyboard_walk("対象行", ring.send, ring.probe,
                            press_key="Space")
        self.assertTrue(ok)
        self.assertEqual(ring.keys.count("Tab"), 40)
        self.assertGreater(ring.keys.count("shift+Tab"), 40)
        self.assertEqual(ring.keys[-1], "Space")
        self.assertNotIn("Enter", ring.keys)

    def test_absent_target_costs_one_ring_not_budget(self):
        ring = _Ring(30, target_pos=None)
        ok = _keyboard_walk("対象行", ring.send, ring.probe,
                            press_key="Space")
        self.assertFalse(ok)
        self.assertNotIn("Space", ring.keys)
        # Forward cycles out (30-ring seen 3x break is later
        # than the 40 budget, so 40 Tabs), reverse retraces,
        # wraps, and breaks on re-entering the forward
        # segment instead of burning the 160 budget.
        self.assertLess(ring.keys.count("shift+Tab"), 60)

    def test_forward_path_unchanged_no_reverse(self):
        ring = _Ring(60, target_pos=26)
        ok = _keyboard_walk("対象行", ring.send, ring.probe)
        self.assertTrue(ok)
        self.assertEqual(ring.keys.count("Tab"), 26)
        self.assertNotIn("shift+Tab", ring.keys)
        self.assertEqual(ring.keys[-1], "Enter")

    def test_arrowdown_still_reached_after_reverse(self):
        # List shape: Tab/shift+Tab cycle a 2-stop ring,
        # ArrowDown enters the list and lands on the target.
        state = {"pos": 0, "in_list": False}
        keys = []

        def probe():
            if state["in_list"]:
                return ("対象行",)
            return (f"stop-{state['pos']}",)

        def send(key):
            keys.append(key)
            if key == "Tab":
                state["pos"] = (state["pos"] + 1) % 2
            elif key == "shift+Tab":
                state["pos"] = (state["pos"] - 1) % 2
            elif key == "ArrowDown":
                state["in_list"] = True

        ok = _keyboard_walk("対象行", send, probe)
        self.assertTrue(ok)
        self.assertIn("ArrowDown", keys)
        self.assertEqual(keys[-1], "Enter")

    def test_reverse_never_blind_presses(self):
        # Focus probe never shows the target (empty tuples):
        # no press key may be sent.
        keys = []
        ok = _keyboard_walk("対象行", keys.append, lambda: (),
                            press_key="Space")
        self.assertFalse(ok)
        self.assertNotIn("Space", keys)


if __name__ == "__main__":
    unittest.main()
