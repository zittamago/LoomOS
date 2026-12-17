"""Unknown-app set H: freeze tests (brand-new surfaces)."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import unknown_h_tasks as U

EMPTY = {"gsettings": {}, "files": {}, "display": "",
         "reset_done": True}

class UnknownHTest(unittest.TestCase):
    def test_eight_tasks(self):
        assert len(U.TASKS) == 8
        assert len({t.name for t in U.TASKS}) == 8

    def test_no_task_passes_on_empty(self):
        for t in U.TASKS:
            assert not t.check(EMPTY), t.name

    def test_checks_pass_on_backend(self):
        gs = {("org.gnome.desktop.sound",
               "input-feedback-sounds"): "true",
              ("org.gnome.desktop.search-providers",
               "disable-external"): "true",
              ("org.gnome.desktop.screensaver",
               "lock-enabled"): "false",
              ("org.gnome.mutter", "edge-tiling"): "true"}
        state = {"gsettings": gs,
                 "files": {"zenity-list.txt": "beta\n",
                           "zenity-q.txt": "0\n",
                           "clipboard": "Extensions Fedora"},
                 "display": "", "reset_done": True}
        for t in U.TASKS:
            assert t.check(state), t.name

    def test_definitions_frozen(self):
        here = os.path.dirname(__file__)
        src = os.path.join(here, "..", "eval",
                           "unknown_h_tasks.py")
        digest = hashlib.sha256(
            open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(
            here, "..", "eval",
            "unknown_h_tasks.sha256")).read().split()[0]
        assert digest == recorded

if __name__ == "__main__":
    unittest.main()
