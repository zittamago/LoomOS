"""Unknown-app set I: freeze tests (brand-new surfaces)."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import unknown_i_tasks as U

EMPTY = {"gsettings": {}, "files": {}, "display": "",
         "reset_done": True}

class UnknownITest(unittest.TestCase):
    def test_eight_tasks(self):
        assert len(U.TASKS) == 8
        assert len({t.name for t in U.TASKS}) == 8

    def test_no_task_passes_on_empty(self):
        for t in U.TASKS:
            assert not t.check(EMPTY), t.name

    def test_checks_pass_on_backend(self):
        gs = {("org.gnome.desktop.peripherals.keyboard",
               "repeat"): "false",
              ("org.gnome.desktop.peripherals.mouse",
               "left-handed"): "true",
              ("org.gnome.desktop.notifications",
               "show-in-lock-screen"): "false",
              ("org.gnome.mutter", "dynamic-workspaces"): "false"}
        state = {"gsettings": gs,
                 "files": {"zenity-list.txt": "gamma\n",
                           "zenity-q.txt": "1\n",
                           "zenity-info.txt": "0\n",
                           "clipboard": "Passwords"},
                 "display": "", "reset_done": True}
        for t in U.TASKS:
            assert t.check(state), t.name

    def test_definitions_frozen(self):
        here = os.path.dirname(__file__)
        src = os.path.join(here, "..", "eval",
                           "unknown_i_tasks.py")
        digest = hashlib.sha256(
            open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(
            here, "..", "eval",
            "unknown_i_tasks.sha256")).read().split()[0]
        assert digest == recorded

if __name__ == "__main__":
    unittest.main()
