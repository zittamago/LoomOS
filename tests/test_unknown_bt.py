"""Unknown-app set BT: freeze tests."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import unknown_bt_tasks as U
EMPTY = {"gsettings": {}, "files": {}, "display": "", "reset_done": True}
_PINYIN = "com.github.libpinyin.ibus-libpinyin.libpinyin"
_TB = ("org.freedesktop.ibus.engine.typing-booster"
       ":/org/freedesktop/ibus/engine/typing-booster/")
WANT = {(_PINYIN, "export-bigram-phrase"): "false",
        (_PINYIN, "export-user-phrase"): "false",
        (_PINYIN, "incomplete-pinyin"): "false",
        (_PINYIN, "init-full"): "true",
        (_PINYIN, "init-simplified-chinese"): "false",
        (_PINYIN, "remember-every-input"): "false",
        (_TB, "inputmode"): "false",
        (_TB, "rememberlastusedpreeditime"): "true"}
class UnknownBTTest(unittest.TestCase):
    def test_eight_tasks(self):
        assert len(U.TASKS) == 8
        assert len({t.name for t in U.TASKS}) == 8
        assert len({t.app for t in U.TASKS}) == 2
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
        src = os.path.join(here, "..", "eval", "unknown_bt_tasks.py")
        digest = hashlib.sha256(open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(here, "..", "eval",
            "unknown_bt_tasks.sha256")).read().split()[0]
        assert digest == recorded
if __name__ == "__main__":
    unittest.main()
