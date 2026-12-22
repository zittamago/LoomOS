"""Unknown-app set DT: freeze tests."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import unknown_dt_tasks as U
EMPTY = {"gsettings": {}, "files": {}, "display": "", "reset_done": True}
WANT = {('org.gnome.TextEditor', 'indent-style'): "'tab'", ('org.gnome.TextEditor', 'tab-width'): 'uint32 4', ('org.gnome.TextEditor', 'line-height'): '1.2', ('org.gnome.nautilus.preferences', 'default-folder-viewer'): "'list-view'", ('org.gnome.nautilus.preferences', 'default-sort-order'): "'name'", ('org.gnome.desktop.interface', 'cursor-size'): '24', ('org.gnome.desktop.calendar', 'week-start-day'): "'sunday'", ('org.gnome.desktop.a11y.magnifier', 'mag-factor'): '2.0'}
class UnknownDTTest(unittest.TestCase):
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
        src = os.path.join(here, "..", "eval", "unknown_dt_tasks.py")
        digest = hashlib.sha256(open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(here, "..", "eval",
            "unknown_dt_tasks.sha256")).read().split()[0]
        assert digest == recorded
if __name__ == "__main__":
    unittest.main()
