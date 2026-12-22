"""Unknown-app set EC: freeze tests."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import unknown_ec_tasks as U
EMPTY = {"gsettings": {}, "files": {}, "display": "", "reset_done": True}
WANT = {('org.gnome.desktop.interface', 'font-name'): "'Adwaita Sans 12'", ('org.gnome.desktop.interface', 'monospace-font-name'): "'Adwaita Mono 12'", ('org.gnome.desktop.interface', 'document-font-name'): "'Adwaita Sans 13'", ('org.gnome.desktop.interface', 'gtk-theme'): "'Default'", ('org.gnome.desktop.interface', 'icon-theme'): "'hicolor'", ('org.gnome.desktop.interface', 'cursor-theme'): "'default'", ('org.gnome.desktop.background', 'picture-uri'): "'file:///usr/share/backgrounds/f45/default/f45-01-night.jxl'", ('org.gnome.desktop.screensaver', 'picture-uri'): "'file:///usr/share/backgrounds/f45/default/f45-01-night.jxl'"}
class UnknownECTest(unittest.TestCase):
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
        src = os.path.join(here, "..", "eval", "unknown_ec_tasks.py")
        digest = hashlib.sha256(open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(here, "..", "eval",
            "unknown_ec_tasks.sha256")).read().split()[0]
        assert digest == recorded
if __name__ == "__main__":
    unittest.main()
