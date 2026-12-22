"""Unknown-app set BD: freeze tests (mixed-family)."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import unknown_bd_tasks as U
EMPTY = {"gsettings": {}, "files": {}, "display": "", "reset_done": True}
WANT = {("org.gnome.Contacts", "window-fullscreen"): "true",
        ("org.gnome.Epiphany.sync", "sync-history-initial"): "false",
        ("org.gnome.Disks.benchmark", "do-write"): "true",
        ("org.freedesktop.ibus.general", "embed-preedit-text"): "false",
        ("org.freedesktop.ibus.engine.typing-booster", "wordpredictions"): "false",
        ("org.freedesktop.ibus.engine.anthy.common", "half-width-space"): "true",
        ("org.freedesktop.IBus.Chewing", "space-as-selection"): "true",
        ("com.github.libpinyin.ibus-libpinyin.libpinyin", "auto-commit"): "true"}
class UnknownBDTest(unittest.TestCase):
    def test_eight_tasks_eight_families(self):
        assert len(U.TASKS) == 8
        assert len({t.name for t in U.TASKS}) == 8
        assert len({t.app for t in U.TASKS}) == 8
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
        src = os.path.join(here, "..", "eval", "unknown_bd_tasks.py")
        digest = hashlib.sha256(open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(here, "..", "eval",
            "unknown_bd_tasks.sha256")).read().split()[0]
        assert digest == recorded
if __name__ == "__main__":
    unittest.main()
