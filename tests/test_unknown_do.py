"""Unknown-app set DO: freeze tests."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import unknown_do_tasks as U
EMPTY = {"gsettings": {}, "files": {}, "display": "", "reset_done": True}
WANT = {('org.gnome.TextEditor', 'indent-style'): "'space'", ('org.gnome.TextEditor', 'tab-width'): 'uint32 8', ('org.gnome.TextEditor', 'line-height'): '1.5', ('org.gnome.nautilus.preferences', 'default-folder-viewer'): "'icon-view'", ('org.gnome.nautilus.preferences', 'default-sort-order'): "'size'", ('org.gnome.desktop.interface', 'cursor-size'): '48', ('org.gnome.desktop.calendar', 'week-start-day'): "'monday'", ('org.gnome.desktop.a11y.magnifier', 'mag-factor'): '3.0'}
class UnknownDOTest(unittest.TestCase):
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
        src = os.path.join(here, "..", "eval", "unknown_do_tasks.py")
        digest = hashlib.sha256(open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(here, "..", "eval",
            "unknown_do_tasks.sha256")).read().split()[0]
        assert digest == recorded
if __name__ == "__main__":
    unittest.main()
