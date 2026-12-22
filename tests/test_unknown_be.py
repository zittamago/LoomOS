"""Unknown-app set BE: freeze tests (mixed-family)."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import unknown_be_tasks as U
EMPTY = {"gsettings": {}, "files": {}, "display": "", "reset_done": True}
WANT = {("org.gnome.calendar", "window-maximized"): "true",
        ("org.gnome.Contacts", "window-fullscreen"): "false",
        ("org.gnome.Epiphany.ui", "bottom-url-bar"): "true",
        ("org.gnome.Maps", "show-location-marker"): "false",
        ("org.freedesktop.ibus.engine.anthy.common", "half-width-symbol"): "true",
        ("org.freedesktop.IBus.Chewing", "plain-zhuyin"): "true",
        ("org.freedesktop.ibus.engine.anthy.common", "show-segment-mode"): "true",
        ("org.freedesktop.IBus.Chewing", "esc-clean-all-buf"): "true"}
class UnknownBETest(unittest.TestCase):
    def test_eight_tasks_eight_families(self):
        assert len(U.TASKS) == 8
        assert len({t.name for t in U.TASKS}) == 8
        assert len({t.app for t in U.TASKS}) == 6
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
        src = os.path.join(here, "..", "eval", "unknown_be_tasks.py")
        digest = hashlib.sha256(open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(here, "..", "eval",
            "unknown_be_tasks.sha256")).read().split()[0]
        assert digest == recorded
if __name__ == "__main__":
    unittest.main()
