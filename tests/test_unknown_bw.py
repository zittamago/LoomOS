"""Unknown-app set BW: freeze tests."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import unknown_bw_tasks as U
EMPTY = {"gsettings": {}, "files": {}, "display": "", "reset_done": True}
WANT = {("org.gnome.desktop.a11y.magnifier",
         "scroll-at-edges"): "true",
        ("org.gnome.desktop.privacy",
         "show-full-name-in-top-bar"): "true",
        ("org.gnome.desktop.screen-time-limits",
         "history-enabled"): "true",
        ("org.gnome.desktop.remote-desktop.rdp",
         "view-only"): "true",
        ("org.gnome.shell.weather",
         "automatic-location"): "true",
        ("com.github.libpinyin.ibus-libpinyin.libbopomofo",
         "fuzzy-pinyin"): "true",
        ("org.freedesktop.Tracker3.Miner.Files",
         "index-removable-devices"): "true",
        ("org.gtk.Settings.FileChooser",
         "show-type-column"): "true"}
class UnknownBWTest(unittest.TestCase):
    def test_eight_tasks(self):
        assert len(U.TASKS) == 8
        assert len({t.name for t in U.TASKS}) == 8
        assert len({t.app for t in U.TASKS}) == 4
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
        src = os.path.join(here, "..", "eval", "unknown_bw_tasks.py")
        digest = hashlib.sha256(open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(here, "..", "eval",
            "unknown_bw_tasks.sha256")).read().split()[0]
        assert digest == recorded
if __name__ == "__main__":
    unittest.main()
