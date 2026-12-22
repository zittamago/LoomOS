"""Unknown-app set AB: freeze tests."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import unknown_ab_tasks as U
EMPTY = {"gsettings": {}, "files": {}, "display": "", "reset_done": True}
class UnknownABTest(unittest.TestCase):
    def test_eight_tasks_eight_apps(self):
        assert len(U.TASKS) == 8
        assert len({t.name for t in U.TASKS}) == 8
        assert len({t.app for t in U.TASKS}) == 8
        assert all(t.toggle_labels for t in U.TASKS)
    def test_no_task_passes_on_empty(self):
        for t in U.TASKS:
            assert not t.check(EMPTY), t.name
    def test_checks_pass_on_backend(self):
        gs = {}
        for k in U.GSETTINGS_KEYS:
            gs[k] = "true"
        for k in [("org.gnome.software", "download-updates-notify"),
                  ("org.gnome.Snapshot", "play-shutter-sound"),
                  ("org.gnome.Ptyxis", "audible-bell")]:
            gs[k] = "false"
        gs[("org.gnome.Maps", "measurement-system")] = "'metric'"
        state = {"gsettings": gs, "files": {}, "display": "",
                 "reset_done": True}
        for t in U.TASKS:
            assert t.check(state), t.name
    def test_definitions_frozen(self):
        here = os.path.dirname(__file__)
        src = os.path.join(here, "..", "eval", "unknown_ab_tasks.py")
        digest = hashlib.sha256(open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(here, "..", "eval",
            "unknown_ab_tasks.sha256")).read().split()[0]
        assert digest == recorded
if __name__ == "__main__":
    unittest.main()
