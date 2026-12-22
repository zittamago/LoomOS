"""Unknown-app set BO: freeze tests."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import unknown_bo_tasks as U
EMPTY = {"gsettings": {}, "files": {}, "display": "", "reset_done": True}
_TB = ("org.freedesktop.ibus.engine.typing-booster"
       ":/org/freedesktop/ibus/engine/typing-booster/")
WANT = {("org.freedesktop.ibus.general", "use-xmodmap"): "false",
        ("org.freedesktop.ibus.panel",
         "show-icon-on-systray"): "false",
        ("org.freedesktop.ibus.panel",
         "use-custom-font"): "true",
        ("org.freedesktop.ibus.general",
         "use-system-keyboard-layout"): "true",
        (_TB, "asciidigits"): "true",
        (_TB, "shownumberofcandidates"): "true",
        (_TB, "useibuskeymap"): "true",
        (_TB, "rememberinputmode"): "false"}
class UnknownBOTest(unittest.TestCase):
    def test_eight_tasks(self):
        assert len(U.TASKS) == 8
        assert len({t.name for t in U.TASKS}) == 8
        assert len({t.app for t in U.TASKS}) == 2
        assert all(t.toggle_labels for t in U.TASKS)
    def test_typing_booster_launch_and_schema(self):
        tb = [t for t in U.TASKS if t.app == "typingbooster"]
        assert all(t.launch[-2:] == ("-n", "typing-booster")
                   for t in tb)
        assert all(":/org/freedesktop/ibus/engine/"
                   "typing-booster/" in cmd
                   for t in tb for cmd in t.reset)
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
        src = os.path.join(here, "..", "eval", "unknown_bo_tasks.py")
        digest = hashlib.sha256(open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(here, "..", "eval",
            "unknown_bo_tasks.sha256")).read().split()[0]
        assert digest == recorded
if __name__ == "__main__":
    unittest.main()
