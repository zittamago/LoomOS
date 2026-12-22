"""Unknown-app set AW: freeze tests (App-seen/Task-unseen)."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import unknown_aw_tasks as U
EMPTY = {"gsettings": {}, "files": {}, "display": "", "reset_done": True}
class UnknownAWTest(unittest.TestCase):
    def test_eight_tasks(self):
        assert len(U.TASKS) == 8
        assert len({t.name for t in U.TASKS}) == 8
        assert len({t.app for t in U.TASKS}) == 2
        assert all(t.toggle_labels for t in U.TASKS)
    def test_no_task_passes_on_empty(self):
        for t in U.TASKS:
            assert not t.check(EMPTY), t.name
    def test_checks_pass_on_backend(self):
        gs = {k: "true" for k in U.GSETTINGS_KEYS}
        gs[("org.gnome.gnome-system-monitor.proctree",
            "col-15-visible")] = "false"
        gs[("org.gnome.Epiphany.sync",
            "sync-bookmarks-initial")] = "false"
        state = {"gsettings": gs, "files": {}, "display": "",
                 "reset_done": True}
        for t in U.TASKS:
            assert t.check(state), t.name
    def test_definitions_frozen(self):
        here = os.path.dirname(__file__)
        src = os.path.join(here, "..", "eval", "unknown_aw_tasks.py")
        digest = hashlib.sha256(open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(here, "..", "eval",
            "unknown_aw_tasks.sha256")).read().split()[0]
        assert digest == recorded
if __name__ == "__main__":
    unittest.main()
