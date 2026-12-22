"""Unknown-app set BL: freeze tests."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import unknown_bl_tasks as U
EMPTY = {"gsettings": {}, "files": {}, "display": "", "reset_done": True}
_PINYIN = "com.github.libpinyin.ibus-libpinyin.libpinyin"
_BOPO = "com.github.libpinyin.ibus-libpinyin.libbopomofo"
WANT = {(_PINYIN, "correct-pinyin-iou-iu"): "false",
        (_PINYIN, "correct-pinyin-mg-ng"): "true",
        (_PINYIN, "correct-pinyin-on-ong"): "false",
        (_PINYIN, "correct-pinyin-ue-ve"): "true",
        (_PINYIN, "fuzzy-pinyin-an-ang"): "false",
        (_PINYIN, "fuzzy-pinyin-en-eng"): "true",
        (_PINYIN, "fuzzy-pinyin-in-ing"): "false",
        (_PINYIN, "fuzzy-pinyin-f-h"): "true"}
class UnknownBLTest(unittest.TestCase):
    def test_eight_tasks(self):
        assert len(U.TASKS) == 8
        assert len({t.name for t in U.TASKS}) == 8
        assert len({t.app for t in U.TASKS}) == 1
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
        src = os.path.join(here, "..", "eval", "unknown_bl_tasks.py")
        digest = hashlib.sha256(open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(here, "..", "eval",
            "unknown_bl_tasks.sha256")).read().split()[0]
        assert digest == recorded
if __name__ == "__main__":
    unittest.main()
