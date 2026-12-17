"""Unknown-app set G: freeze + post-F shape tests."""
import hashlib, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "eval"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import unknown_g_tasks as U
from aios.model import Node, Snapshot
from aios.rules import match_rule

EMPTY = {"gsettings": {}, "files": {}, "display": "",
         "reset_done": True}

def snap(*nodes):
    return Snapshot(rev=1, windows=(
        Node("w1", "win", "App", focused=True,
             children=nodes),))

class UnknownGTest(unittest.TestCase):
    def test_eight_tasks(self):
        assert len(U.TASKS) == 8
        assert len({t.name for t in U.TASKS}) == 8

    def test_no_task_passes_on_empty(self):
        for t in U.TASKS:
            assert not t.check(EMPTY), t.name

    def test_checks_pass_on_backend(self):
        gs = {(U._EYES, "play-sound"): "true",
              (U._MOVE, "countdown"): "false",
              (U._EYES, "lock-screen"): "true"}
        state = {"gsettings": gs,
                 "files": {"zenity-g.txt": "unknown-g\n",
                           "clipboard":
                           "#fff unknown-g-cert mem akua"},
                 "display": "", "reset_done": True}
        for t in U.TASKS:
            assert t.check(state), t.name

    def test_definitions_frozen(self):
        here = os.path.dirname(__file__)
        src = os.path.join(here, "..", "eval",
                           "unknown_g_tasks.py")
        digest = hashlib.sha256(
            open(src, "rb").read()).hexdigest()
        recorded = open(os.path.join(
            here, "..", "eval",
            "unknown_g_tasks.sha256")).read().split()[0]
        assert digest == recorded

class PostFShapeTest(unittest.TestCase):
    def test_dialog_entry_single_txt_ok(self):
        s = snap(Node("t1", "txt", "Name", value=""),
                 Node("b1", "btn", "キャンセル"),
                 Node("b2", "btn", "OK"))
        hit = match_rule(
            "Type 'unknown-g' in the entry field and press OK.",
            s)
        assert hit and hit.rule == "dialog-entry", hit
        assert [a.verb for a in hit.actions] == ["set", "act"]
        assert hit.actions[0].arg == "unknown-g"
        assert hit.actions[1].target == "b2"

    def test_dialog_entry_declines_two_txt(self):
        s = snap(Node("t1", "txt", "Name", value=""),
                 Node("t2", "txt", "Other", value=""),
                 Node("b2", "btn", "OK"))
        hit = match_rule(
            "Type 'x' in the entry field and press OK.", s)
        assert not hit or hit.rule != "dialog-entry", hit

    def test_picker_copy_hex_value(self):
        s = snap(Node("t1", "txt", "色", value="#3a7bd5"),
                 Node("b1", "btn", "閉じる"))
        hit = match_rule(
            "Copy the color name to the clipboard in the "
            "color picker.", s)
        assert hit and hit.rule == "copy-visible-label", hit
        assert hit.actions[0].verb == "native"

    def test_viewer_copy_named_token_in_value(self):
        s = snap(Node("t1", "txt", "発行先",
                      value="unknown-g-cert"),
                 Node("b1", "btn", "閉じる"))
        hit = match_rule(
            "Copy the certificate name unknown-g-cert to "
            "the clipboard in the certificate viewer.", s)
        assert hit and hit.rule == "copy-visible-label", hit

    def test_copy_named_user_label(self):
        s = snap(Node("l1", "lbl", "akua"),
                 Node("b1", "btn", "ユーザーを追加"))
        hit = match_rule(
            "Copy the name akua to the clipboard in the "
            "users settings.", s)
        assert hit and hit.rule == "copy-visible-label", hit

    def test_terminal_monitor_copy(self):
        s = snap(Node("t1", "txt", "btop", value="",
                      role="terminal"))
        hit = match_rule(
            "Copy the name mem to the clipboard from this "
            "terminal monitor.", s)
        assert hit and hit.rule == "terminal-monitor-copy", hit
        assert hit.actions[0].verb == "native"

    def test_terminal_copy_declines_without_terminal(self):
        s = snap(Node("l1", "lbl", "mem"))
        hit = match_rule(
            "Copy the name mem to the clipboard from this "
            "terminal monitor.", s)
        assert not hit or \
            hit.rule != "terminal-monitor-copy", hit

if __name__ == "__main__":
    unittest.main()
