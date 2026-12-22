"""Set CU: entry shape probe -> inside-subpage fixes."""
import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from aios.model import Node, Snapshot
from aios.rules import match_rule
from aios.setup_pack import validate_pack

def pack(rows):
    return [validate_pack({"pack": "cu", "dialog_pages": [{
        "page_label": "リモートデスクトップ",
        "entries": [], "negatives": [],
        "window": "設定,Settings", "rows": rows,
        "negative_rows": []}]})]

def snap():
    # CS live shape: inside subpage, grp claim + back row,
    # enable chk named after tab, aid suffixes.
    kids = [
        Node("b1", "btn", "システム", n_actions=0,
             focusable=True, role="list item"),
        Node("b2", "btn", "アプリ", n_actions=0,
             focusable=True, role="list item"),
        Node("g4", "grp", "リモートデスクトップ", children=(
            Node("g5", "grp", "デスクトップ共有(S)", children=(
                Node("c3", "chk", "デスクトップ共有(D)",
                     checked=True, role="check box",
                     accessible_id="suffixes"),
                Node("c4", "chk", "リモートコントロール(C)",
                     checked=False, role="check box",
                     accessible_id="suffixes"),
                Node("s1", "scr", "", scroll_max=236,
                     role="scroll bar"))),
            Node("b14", "btn", "戻る", n_actions=0,
                 focusable=True),
            Node("b15", "btn", "デスクトップ共有(S)",
                 n_actions=0, focusable=True, focused=True),
            Node("b16", "btn", "リモートログイン(L)",
                 n_actions=0, focusable=True)))]
    return Snapshot(rev=1, windows=(
        Node("w1", "win", "設定", focused=True,
             children=tuple(kids)),))

class EntryShape(unittest.TestCase):
    def test_page_enable_flips_tab_named_chk(self):
        hit = match_rule(
            "Turn off enable in the Settings preferences.",
            snap(), packs=pack([
                {"key": "enable",
                 "labels": ["RDP バックエンドが有効かどうか"]},
                {"key": "view only",
                 "labels": ["画面内容の表示のみを許可"]}]))
        self.assertIsNotNone(hit)
        self.assertEqual(hit.actions[0].verb, "chk")
        self.assertEqual(hit.actions[0].target, "c3")
        self.assertIn("page-enable", hit.reason)

    def test_duplicate_enable_declines_flip(self):
        hit = match_rule(
            "Turn off enable in the Settings preferences.",
            snap(), packs=pack([
                {"key": "enable", "labels": ["RDP 有効"]},
                {"key": "enable", "labels": ["VNC 有効"]}]))
        if hit is not None:
            self.assertNotEqual(
                (hit.actions[0].verb, hit.actions[0].target),
                ("chk", "c3"))

    def test_no_search_inside_claim_subpage(self):
        hit = match_rule(
            "Turn on negotiate port in the Settings "
            "preferences.", snap(), packs=pack([
                {"key": "negotiate port",
                 "labels": ["別の RDP ポートを検索"]}]))
        if hit is not None:
            self.assertNotIn("ctrl+f",
                             [a.arg for a in hit.actions])

if __name__ == "__main__":
    unittest.main()
