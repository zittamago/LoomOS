"""Unknown-app set EM: freeze tests."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
import unknown_em_tasks as U
EMPTY = {"gsettings": {}, "files": {}, "display": "", "reset_done": True}
WANT = {('org.gnome.desktop.peripherals.mouse', 'double-click'): '400', ('org.gnome.desktop.peripherals.mouse', 'drag-threshold'): '16', ('org.gnome.desktop.wm.preferences', 'num-workspaces'): '6', ('org.gnome.desktop.screensaver', 'lock-delay'): 'uint32 300', ('org.gnome.gnome-system-monitor', 'update-interval'): '5000', ('org.gnome.gnome-system-monitor', 'graph-update-interval'): '2000', ('org.gnome.calculator', 'accuracy'): '12', ('org.gnome.TextEditor', 'indent-width'): '4'}
class UnknownEMTest(unittest.TestCase):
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
        src = os.path.join(here, "..", "eval", "unknown_em_tasks.py")
        digest = hashlib.sha256(open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(here, "..", "eval",
            "unknown_em_tasks.sha256")).read().split()[0]
        assert digest == recorded
if __name__ == "__main__": unittest.main()
