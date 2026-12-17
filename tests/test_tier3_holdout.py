import hashlib
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import tier1_tasks as T1  # noqa: E402
import tier2_tasks as T2  # noqa: E402
import tier3_holdout as T3  # noqa: E402

EVAL_DIR = os.path.join(os.path.dirname(__file__), "..", "eval")


class TestTier3HoldoutFreeze(unittest.TestCase):
    def test_twelve_tasks_no_overlap_with_tier1_tier2(self):
        names = [t.name for t in T3.TASKS]
        self.assertEqual(len(names), 12)
        self.assertEqual(len(names), len(set(names)))
        seen = {t.name for t in T1.TASKS} | {t.name for t in T2.TASKS}
        self.assertFalse(set(names) & seen)

    def test_hash_freeze(self):
        # The freeze: any edit to the definitions breaks this
        # until REAL-APP-TIER3.md records a deliberate re-freeze.
        with open(os.path.join(EVAL_DIR, "tier3_holdout.py"),
                  "rb") as fh:
            digest = hashlib.sha256(fh.read()).hexdigest()
        with open(os.path.join(EVAL_DIR, "tier3_holdout.sha256"),
                  encoding="utf-8") as fh:
            frozen = fh.read().split()[0]
        self.assertEqual(digest, frozen)

    def test_no_unexpanded_paths_and_matchers(self):
        for t in T3.TASKS:
            for arg in t.launch:
                self.assertNotIn("$HOME", arg, t.name)
                self.assertNotIn("~", arg, t.name)
            self.assertTrue(t.app_patterns, t.name)
            self.assertTrue(t.title_patterns, t.name)
            self.assertTrue(t.reset or t.app == "calculator",
                            t.name)

    def test_checks_fail_on_empty_state(self):
        empty = {"gsettings": {}, "files": {}, "display": "",
                 "reset_done": True}
        for t in T3.TASKS:
            self.assertFalse(t.check(empty), t.name)

    def test_checks_pass_on_goal_state(self):
        goal = {
            "gsettings": {
                (T3.IFACE, "show-battery-percentage"): "true",
                (T3.IFACE, "clock-show-weekday"): "true",
                (T3.MOUSE, "natural-scroll"): "true",
            },
            "files": {
                "clean.txt": "keep one\nkeep two\n",
                "memo.txt": "memo body\nmain body\nappendix\n",
                "memo-copy.txt": "memo body\n",
                "stock.csv": "item,stock\napples,17\npears,5\n",
                "download:result.txt":
                    "country=JP\nquery=holdout\n"
                    "subscribe=true\nnote=tier3 note\n",
            },
            "display": "252",
            "reset_done": True,
        }
        for t in T3.TASKS:
            self.assertTrue(t.check(goal), t.name)


if __name__ == "__main__":
    unittest.main()
