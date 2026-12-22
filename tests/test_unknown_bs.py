"""Unknown-app set BS: freeze tests."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import unknown_bs_tasks as U
EMPTY = {"gsettings": {}, "files": {}, "display": "", "reset_done": True}
_TB = ("org.freedesktop.ibus.engine.typing-booster"
       ":/org/freedesktop/ibus/engine/typing-booster/")
WANT = {(_TB, "colorm17npreedit"): "true",
        (_TB, "colorpreeditspellcheck"): "true",
        (_TB, "labeluserdb"): "true",
        (_TB, "preeditstyleonlywhenlookup"): "true",
        (_TB, "aichatenable"): "false",
        (_TB, "unicodedataall"): "true",
        ("org.freedesktop.ibus.panel.emoji",
         "has-partial-match"): "false",
        ("org.freedesktop.ibus.panel.emoji",
         "load-emoji-at-startup"): "false"}
class UnknownBSTest(unittest.TestCase):
    def test_eight_tasks(self):
        assert len(U.TASKS) == 8
        assert len({t.name for t in U.TASKS}) == 8
        assert len({t.app for t in U.TASKS}) == 2
        assert all(t.toggle_labels for t in U.TASKS)
    def test_typing_booster_launch_and_schema(self):
        tb = [t for t in U.TASKS if t.app == "typingbooster"]
        assert len(tb) == 6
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
        src = os.path.join(here, "..", "eval", "unknown_bs_tasks.py")
        digest = hashlib.sha256(open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(here, "..", "eval",
            "unknown_bs_tasks.sha256")).read().split()[0]
        assert digest == recorded
if __name__ == "__main__":
    unittest.main()
