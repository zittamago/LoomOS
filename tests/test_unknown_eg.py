"""Unknown-app set EG: freeze tests."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import unknown_eg_tasks as U
EMPTY = {"gsettings": {}, "files": {}, "display": "", "reset_done": True}
WANT = {('org.gnome.desktop.wm.keybindings', 'close'): "['<Super>q']", ('org.gnome.desktop.wm.keybindings', 'minimize'): "['<Alt>F9']", ('org.gnome.desktop.wm.keybindings', 'maximize'): "['<Super>m']", ('org.gnome.desktop.wm.keybindings', 'toggle-fullscreen'): "['<Super>f']", ('org.gnome.desktop.wm.keybindings', 'show-desktop'): "['<Super>d']", ('org.gnome.desktop.wm.keybindings', 'switch-windows'): "['<Super>w']", ('org.gnome.desktop.wm.keybindings', 'begin-move'): "['<Super>z']", ('org.gnome.desktop.wm.keybindings', 'activate-window-menu'): "['<Super>o']"}
class UnknownEGTest(unittest.TestCase):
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
        src = os.path.join(here, "..", "eval", "unknown_eg_tasks.py")
        digest = hashlib.sha256(open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(here, "..", "eval",
            "unknown_eg_tasks.sha256")).read().split()[0]
        assert digest == recorded
if __name__ == "__main__":
    unittest.main()
