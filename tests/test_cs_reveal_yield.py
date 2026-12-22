"""Set CS: dialog-row reveal yields to subpage entry press."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from aios.model import Node, Snapshot
from aios.rules import match_rule
from aios.setup_pack import validate_pack

TASK = "Turn off negotiate port in the Settings preferences."
PACK = [validate_pack({"pack": "cs", "dialog_pages": [{
    "page_label": "リモートデスクトップ",
    "entries": ["ポートをネゴシエート"], "negatives": [],
    "window": "設定,Settings",
    "rows": [{"key": "negotiate port",
              "labels": ["ポートをネゴシエート"]}],
    "negative_rows": []}]})]

def _snap(entry_focused):
    kids = [
        Node("b1", "btn", "ネットワーク", n_actions=0,
             focusable=True, role="list item"),
        Node("b2", "btn", "電源", n_actions=0,
             focusable=True, role="list item"),
        Node("b3", "btn", "システム", n_actions=0,
             focusable=True, role="list item", checked=True),
        Node("b4", "btn", "リモートデスクトップ",
             n_actions=0, focusable=True,
             focused=entry_focused),
        Node("c1", "chk", "画面を暗くする", checked=False,
             role="check box"),
        Node("s1", "scr", "", scroll_max=100,
             role="scroll bar")]
    return Snapshot(rev=1, windows=(
        Node("w1", "win", "システム", focused=True,
             children=tuple(kids)),))

class RevealYield(unittest.TestCase):
    def test_focused_entry_pressed_not_reveal(self):
        hit = match_rule(TASK, _snap(True), packs=PACK)
        self.assertEqual(hit.actions[0].verb, "act")
        self.assertEqual(hit.actions[0].target, "b4")
    def test_unfocused_entry_pressed(self):
        hit = match_rule(TASK, _snap(False), packs=PACK)
        self.assertEqual(hit.actions[0].target, "b4")

if __name__ == "__main__":
    unittest.main()
