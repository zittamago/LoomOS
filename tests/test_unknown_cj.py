"""Unknown-app set CJ: freeze tests."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import unknown_cj_tasks as U
EMPTY = {"gsettings": {}, "files": {}, "display": "", "reset_done": True}
WANT = {
        ("org.gnome.TextEditor", "show-line-numbers"): "false",
        ("org.gnome.TextEditor", "enable-snippets"): "true",
        ("org.gnome.TextEditor", "highlight-current-line"): "true",
        ("org.gnome.TextEditor", "highlight-matching-brackets"): "false",
        ("org.gnome.TextEditor", "show-grid"): "true",
        ("org.gnome.TextEditor", "show-map"): "true",
        ("org.gnome.TextEditor", "spellcheck"): "false",
        ("org.gnome.TextEditor", "wrap-text"): "false",
}
class UnknownCJTest(unittest.TestCase):
    def test_eight_tasks(self):
        assert len(U.TASKS) == 8
        assert len({t.name for t in U.TASKS}) == 8
        assert all(t.toggle_labels for t in U.TASKS)
    def test_no_task_passes_on_empty(self):
        for t in U.TASKS:
            assert not t.check(EMPTY), t.name
    def test_checks_pass_on_backend(self):
        state = {"gsettings": dict(WANT), "files": {},
                 "display": "", "reset_done": True}
        for t in U.TASKS:
            assert t.check(state), t.name
    def test_definitions_frozen(self):
        here = os.path.dirname(__file__)
        src = os.path.join(here, "..", "eval", "unknown_cj_tasks.py")
        digest = hashlib.sha256(open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(here, "..", "eval",
            "unknown_cj_tasks.sha256")).read().split()[0]
        assert digest == recorded
if __name__ == "__main__":
    unittest.main()
