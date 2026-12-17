import hashlib
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import tier1_tasks as T1  # noqa: E402
import tier2_tasks as T2  # noqa: E402
import tier3_holdout as T3  # noqa: E402
import tier3b_holdout as T3B  # noqa: E402

EVAL_DIR = os.path.join(os.path.dirname(__file__), "..", "eval")


class TestTier3bHoldoutFreeze(unittest.TestCase):
    def test_twelve_tasks_no_overlap(self):
        names = [t.name for t in T3B.TASKS]
        self.assertEqual(len(names), 12)
        self.assertEqual(len(names), len(set(names)))
        seen = ({t.name for t in T1.TASKS}
                | {t.name for t in T2.TASKS}
                | {t.name for t in T3.TASKS})
        self.assertFalse(set(names) & seen)

    def test_hash_freeze(self):
        with open(os.path.join(EVAL_DIR, "tier3b_holdout.py"),
                  "rb") as fh:
            digest = hashlib.sha256(fh.read()).hexdigest()
        with open(os.path.join(EVAL_DIR,
                               "tier3b_holdout.sha256"),
                  encoding="utf-8") as fh:
            frozen = fh.read().split()[0]
        self.assertEqual(digest, frozen)

    def test_checks_fail_on_empty_pass_on_goal(self):
        empty = {"gsettings": {}, "files": {}, "display": "",
                 "reset_done": True}
        for t in T3B.TASKS:
            self.assertFalse(t.check(empty), t.name)
        goal = {
            "gsettings": {
                (T3B.IFACE, "clock-show-date"): "true",
                (T3B.TOUCHPAD, "tap-to-click"): "true",
                (T3B.NOTIFY, "show-banners"): "false",
            },
            "files": {
                "tidy.txt": "alpha\nomega\n",
                "report.txt": "report body\n",
                "report-copy.txt": "report body\n",
                "diary.txt": "diary body\npostscript\n",
                "inventory.csv":
                    "item,stock\nbananas,23\noranges,9\n",
                "download:result.txt":
                    "language=fr\nkeyword=tier3b\n"
                    "newsletter=false\ncomment=second note\n",
            },
            "display": "8",
            "reset_done": True,
        }
        for t in T3B.TASKS:
            self.assertTrue(t.check(goal), t.name)


if __name__ == "__main__":
    unittest.main()
