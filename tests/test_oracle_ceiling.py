import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
from oracle_ceiling import packets

def _write(events):
    fd, path = tempfile.mkstemp(suffix=".jsonl")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        for ev in events:
            f.write(json.dumps(ev) + "\n")
    return path

class TestOracleCeiling(unittest.TestCase):
    def test_extracts_policy_only(self):
        path = _write([
            {"type": "run_start", "task": "t1", "task_text": "Do X"},
            {"type": "step", "task": "t1", "step": 1, "rule": None,
             "actions": [{"verb": "act"}], "error": None,
             "snapshot": {"rev": 3, "lines": ["@rev 3", 'btn b1 "OK"']}},
            {"type": "step", "task": "t1", "step": 2, "rule": "menu",
             "actions": [{"verb": "act"}],
             "snapshot": {"rev": 4, "lines": []}},
            {"type": "step", "task": "t1", "step": 3, "rule": None,
             "actions": [{"verb": "act"}],
             "error": "grab_focus refused",
             "snapshot": {"rev": 5, "lines": []}},
            {"type": "step", "task": "t1", "step": 4, "rule": None,
             "actions": [{"verb": "done"}],
             "snapshot": {"rev": 6, "lines": []}},
        ])
        got = packets(path)
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["task_text"], "Do X")
        self.assertEqual(got[0]["lines"][1], 'btn b1 "OK"')

if __name__ == "__main__":
    unittest.main()
