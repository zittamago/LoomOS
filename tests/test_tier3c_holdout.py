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
import tier3c_holdout as T3C  # noqa: E402

EVAL_DIR = os.path.join(os.path.dirname(__file__), "..", "eval")


class TestTier3cHoldoutFreeze(unittest.TestCase):
    def test_twelve_tasks_no_overlap(self):
        names = [t.name for t in T3C.TASKS]
        self.assertEqual(len(names), 12)
        self.assertEqual(len(names), len(set(names)))
        seen = ({t.name for t in T1.TASKS}
                | {t.name for t in T2.TASKS}
                | {t.name for t in T3.TASKS}
                | {t.name for t in T3B.TASKS})
        self.assertFalse(set(names) & seen)

    def test_hash_freeze(self):
        with open(os.path.join(EVAL_DIR, "tier3c_holdout.py"),
                  "rb") as fh:
            digest = hashlib.sha256(fh.read()).hexdigest()
        with open(os.path.join(EVAL_DIR,
                               "tier3c_holdout.sha256"),
                  encoding="utf-8") as fh:
            frozen = fh.read().split()[0]
        self.assertEqual(digest, frozen)

    def test_checks_fail_on_empty_pass_on_goal(self):
        empty = {"gsettings": {}, "files": {}, "display": "",
                 "reset_done": True}
        for t in T3C.TASKS:
            self.assertFalse(t.check(empty), t.name)
        goal = {
            "gsettings": {
                (T3C.IFACE, "clock-show-seconds"): "true",
                (T3C.IFACE, "enable-hot-corners"): "false",
                (T3C.IFACE, "enable-animations"): "false",
            },
            "files": {
                "notes.txt": "first\nlast\n",
                "memo.txt": "memo body\n",
                "memo-copy.txt": "memo body\n",
                "journal.txt": "journal body\nappendix\n",
                "stock.csv": "item,stock\npears,31\nplums,3\n",
                "download:result.txt":
                    "size=large\ntopic=tier3c\n"
                    "updates=true\nmessage=third note\n",
            },
            "display": "90",
            "reset_done": True,
        }
        for t in T3C.TASKS:
            self.assertTrue(t.check(goal), t.name)


if __name__ == "__main__":
    unittest.main()


class TestTier3cHtmlValid(unittest.TestCase):
    def test_no_literal_newline_in_js(self):
        # First Tier3c run defect: Blob(['x='+v+'<LF>']) was a
        # JS syntax error, onclick never registered, browser
        # tasks could not download regardless of the agent.
        for html in (T3C._SIZE_HTML, T3C._TOPIC_HTML,
                     T3C._UPDATES_HTML, T3C._MESSAGE_HTML):
            self.assertNotIn("\n", html)
            self.assertIn(r"'\n'", html)
