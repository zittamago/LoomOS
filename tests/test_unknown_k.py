"""Unknown-app set K: freeze tests (post-J shapes + fresh)."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import unknown_k_tasks as U

EMPTY = {"gsettings": {}, "files": {}, "display": "",
         "reset_done": True}

class UnknownKTest(unittest.TestCase):
    def test_eight_tasks(self):
        assert len(U.TASKS) == 8
        assert len({t.name for t in U.TASKS}) == 8
    def test_no_task_passes_on_empty(self):
        for t in U.TASKS:
            assert not t.check(EMPTY), t.name
    def test_checks_pass_on_backend(self):
        gs = {("org.gnome.desktop.break-reminders.eyesight",
               "notify-upcoming"): "true",
              ("org.gnome.desktop.break-reminders.movement",
               "notify-overdue"): "true",
              ("org.gnome.desktop.screensaver",
               "idle-activation-enabled"): "false"}
        state = {"gsettings": gs,
                 "files": {"zenity-check.txt": "delta\n",
                           "zenity-scale.txt": "35\n",
                           "zenity-color.txt": "rgb(0,0,0)\n",
                           "zenity-forms.txt": "unknown-k\n",
                           "zenity-file.txt": "/x/pick.txt\n",
                           "clipboard": ""},
                 "display": "", "reset_done": True}
        for t in U.TASKS:
            assert t.check(state), t.name
    def test_definitions_frozen(self):
        here = os.path.dirname(__file__)
        src = os.path.join(here, "..", "eval",
                           "unknown_k_tasks.py")
        digest = hashlib.sha256(
            open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(
            here, "..", "eval",
            "unknown_k_tasks.sha256")).read().split()[0]
        assert digest == recorded

if __name__ == "__main__":
    unittest.main()
