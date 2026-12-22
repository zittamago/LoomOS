"""Set CQ: subpage host-panel identification (sidebar fold)."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from aios.model import Node, Snapshot
from aios.rules import match_rule, _SUBPAGE_HOST
from aios.setup_pack import validate_pack

def _pack(page, key, labels):
    return validate_pack({"pack": "cq", "dialog_pages": [{
        "page_label": page, "entries": list(labels),
        "negatives": [], "window": "設定,Settings",
        "rows": [{"key": key, "labels": list(labels)}],
        "negative_rows": []}]})

TASK = "Turn off negotiate port in the Settings preferences."
PACK = [_pack("リモートデスクトップ", "negotiate port",
              ["ポートをネゴシエート"])]

def _snap(kids, rev=1, title="設定"):
    return Snapshot(rev=rev, windows=(
        Node("w1", "win", title, focused=True,
             children=tuple(kids)),))

def _sidebar():
    return [
        Node("b1", "btn", "ネットワーク", n_actions=0,
             focusable=True, role="list item"),
        Node("b2", "btn", "電源", n_actions=0,
             focusable=True, role="list item", checked=True),
        Node("c1", "chk", "画面を暗くする", checked=False,
             role="check box")]

class HostPanel(unittest.TestCase):
    def test_host_map(self):
        self.assertEqual(
            _SUBPAGE_HOST["リモートデスクトップ"][0], "system")
    def test_search_host_not_claim(self):
        kids = _sidebar() + [Node("t1", "txt", "", value="",
                                  focusable=True)]
        hit = match_rule(TASK, _snap(kids, rev=2),
                         history=["key ctrl+f"], packs=PACK)
        self.assertEqual(hit.actions[0].arg, "システム")
    def test_on_host_entry_visible_explore(self):
        kids = _sidebar() + [
            Node("b3", "btn", "システム", n_actions=0,
                 focusable=True, role="list item",
                 checked=True),
            Node("b4", "btn", "リモートデスクトップ",
                 n_actions=0, focusable=True)]
        hit = match_rule(TASK, _snap(kids, title="システム"),
                         packs=PACK)
        self.assertIsNotNone(hit)
        self.assertEqual(hit.actions[0].target, "b4")

if __name__ == "__main__":
    unittest.main()
