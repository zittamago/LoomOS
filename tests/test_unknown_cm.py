"""Unknown-app set CM: freeze tests."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import unknown_cm_tasks as U
EMPTY = {"gsettings": {}, "files": {}, "display": "", "reset_done": True}
WANT = {
        ("org.gnome.desktop.remote-desktop.rdp", "negotiate-port"): "false",
        ("org.gnome.desktop.remote-desktop.rdp", "view-only"): "true",
        ("org.gnome.desktop.remote-desktop.rdp", "enable"): "true",
        ("org.gnome.desktop.remote-desktop.vnc", "enable"): "true",
        ("org.gnome.TextEditor", "show-grid"): "true",
        ("org.gnome.TextEditor", "enable-snippets"): "true",
        ("org.gnome.TextEditor", "highlight-matching-brackets"): "false",
        ("org.gnome.TextEditor", "use-system-font"): "false",
}
class UnknownCMTest(unittest.TestCase):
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
        src = os.path.join(here, "..", "eval", "unknown_cm_tasks.py")
        digest = hashlib.sha256(open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(here, "..", "eval",
            "unknown_cm_tasks.sha256")).read().split()[0]
        assert digest == recorded
if __name__ == "__main__":
    unittest.main()
