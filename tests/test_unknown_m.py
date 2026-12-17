"""Unknown-app set M: freeze tests (post-L shapes + fresh)."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import unknown_m_tasks as U

EMPTY = {"gsettings": {}, "files": {}, "display": "",
         "reset_done": True}

class UnknownMTest(unittest.TestCase):
    def test_eight_tasks(self):
        assert len(U.TASKS) == 8
        assert len({t.name for t in U.TASKS}) == 8
    def test_no_task_passes_on_empty(self):
        for t in U.TASKS:
            assert not t.check(EMPTY), t.name
    def test_checks_pass_on_backend(self):
        gs = {("org.gnome.desktop.peripherals.touchpad",
               "tap-and-drag"): "true",
              ("org.gnome.settings-daemon.plugins.power",
               "idle-dim"): "true",
              ("org.gnome.desktop.interface",
               "locate-pointer"): "true"}
        state = {"gsettings": gs,
                 "files": {"zenity-check.txt": "zeta\n",
                           "zenity-password.txt": "unknown-m\n",
                           "zenity-file.txt": "/x/pick-m.txt\n",
                           "zenity-progress.txt": "done\n",
                           "zenity-dir.txt": "/x/dir-m\n",
                           "clipboard": ""},
                 "display": "", "reset_done": True}
        for t in U.TASKS:
            assert t.check(state), t.name
    def test_definitions_frozen(self):
        here = os.path.dirname(__file__)
        src = os.path.join(here, "..", "eval",
                           "unknown_m_tasks.py")
        digest = hashlib.sha256(
            open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(
            here, "..", "eval",
            "unknown_m_tasks.sha256")).read().split()[0]
        assert digest == recorded

if __name__ == "__main__":
    unittest.main()
