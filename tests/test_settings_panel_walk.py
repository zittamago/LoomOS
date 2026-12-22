"""Settings sidebar keyboard walk (dynabook probe 2026-12-17).

Sidebar rows: role=button, n_actions=0, grab_focus raises
atspi_error, select_child selects without switching.  Tab from
panel content reaches sidebar panels in order (sound at Tab 11,
system at Tab 26 from network); Enter switches.  The walk must
therefore go past the old 16-Tab limit, and stop on cycle.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.live import _keyboard_walk  # noqa: E402


class KeyboardWalkTests(unittest.TestCase):
    def _run(self, sequence, target):
        keys = []
        state = {"i": 0}

        def probe():
            return (sequence[min(state["i"],
                                  len(sequence) - 1)],)

        def send(key):
            keys.append(key)
            if key in ("Tab", "ArrowDown"):
                state["i"] += 1

        ok = _keyboard_walk(target, send, probe)
        return ok, keys

    def test_deep_panel_beyond_old_tab_limit(self):
        seq = [f"panel-{i}" for i in range(26)] + ["システム"]
        ok, keys = self._run(seq, "システム")
        self.assertTrue(ok)
        self.assertEqual(keys.count("Tab"), 26)
        self.assertEqual(keys[-1], "Enter")

    def test_cycle_breaks_without_enter(self):
        seq = ["a", "b", "a", "b", "a", "b", "a", "b"]
        ok, keys = self._run(seq, "カレンダー")
        self.assertFalse(ok)
        self.assertNotIn("Enter", keys)
        # Tab phase cycles out early instead of burning 40.
        self.assertLess(keys.count("Tab"), 40)

    def test_already_focused_enters_immediately(self):
        ok, keys = self._run(["サウンド"], "サウンド")
        self.assertTrue(ok)
        self.assertEqual(keys, ["Enter"])


if __name__ == "__main__":
    unittest.main()
