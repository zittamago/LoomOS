"""Set CO: sidebar scroll/search jump + reveal renumber.

CM negotiate-port: pack claims subpage リモートデスクトップ
under システム, below the sidebar fold; sidebar walk
exhausted ~5 visible panels.  CN dialog-row reveal churned
10x as scroll-bar ids renumbered (tried keyed by id).
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.model import Node, Snapshot
from aios.rules import match_rule
from aios.setup_pack import validate_pack


def _pack(page, key, labels, window="設定,Settings"):
    return validate_pack({
        "pack": "co",
        "dialog_pages": [{
            "page_label": page, "entries": list(labels),
            "negatives": [], "window": window,
            "rows": [{"key": key, "labels": list(labels)}],
            "negative_rows": []}]})


TASK = "Turn off negotiate port in the Settings preferences."
PACK = [_pack("リモートデスクトップ", "negotiate port",
              ["ポートをネゴシエート"])]


def _snap(kids, rev=1):
    return Snapshot(rev=rev, windows=(
        Node("w1", "win", "設定", focused=True,
             children=tuple(kids)),))


def _sidebar():
    return [
        Node("b1", "btn", "ネットワーク", n_actions=0,
             focusable=True, role="list item"),
        Node("b2", "btn", "電源", n_actions=0,
             focusable=True, role="list item", checked=True),
        Node("c1", "chk", "画面を暗くする", checked=False,
             role="check box"),
    ]


class SearchJump(unittest.TestCase):
    def test_ctrl_f_for_claim_page(self):
        hit = match_rule(TASK, _snap(_sidebar()), packs=PACK)
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "settings-search-entry")
        self.assertEqual(hit.actions[0].arg, "ctrl+f")

    def test_set_claim_label_then_enter(self):
        kids = _sidebar() + [
            Node("t1", "txt", "", value="", focusable=True)]
        hit = match_rule(TASK, _snap(kids, rev=2),
                         history=["key ctrl+f"], packs=PACK)
        self.assertIsNotNone(hit)
        self.assertEqual(hit.actions[0].verb, "set")
        self.assertEqual(hit.actions[0].arg,
                         "システム")  # CQ host panel
        hit2 = match_rule(
            TASK, _snap(kids, rev=3),
            history=["key ctrl+f",
                     'set t1 "システム"'],
            packs=PACK)
        self.assertIsNotNone(hit2)
        # CQ: host row below fold -> native deep-link to
        # the host panel crosses the sidebar fold.
        self.assertEqual(hit2.actions[0].arg,
                         "settings-panel:system")

    def test_entry_visible_no_search(self):
        kids = _sidebar() + [
            Node("b4", "btn", "リモートデスクトップ",
                 n_actions=0, focusable=True)]
        hit = match_rule(TASK, _snap(kids), packs=PACK)
        self.assertIsNotNone(hit)
        self.assertNotEqual(hit.rule, "settings-search-entry")
        self.assertEqual(hit.actions[0].target, "b4")


class SidebarScroll(unittest.TestCase):
    def test_scroll_when_sidebar_exhausted(self):
        kids = _sidebar() + [
            Node("b5", "btn", "省電力", n_actions=1,
                 focusable=True),
            Node("s1", "scr", "", scroll=1120,
                 scroll_max=1120, role="scroll bar"),
        ]
        hit = match_rule(
            TASK, _snap(kids),
            history=["key ctrl+f",
                     'set t1 "システム"',
                     "key Enter", "wait 1200",
                     "native settings-panel:system",
                     "act b1", "act b2"],
            packs=PACK)
        self.assertIsNotNone(hit)
        self.assertEqual(hit.actions[0].verb, "scr")
        self.assertEqual(hit.actions[0].amount, 1120)


class RevealRenumber(unittest.TestCase):
    def test_renumbered_bar_not_rescrolled(self):
        task = ("Turn on show grid in the Text Editor "
                "preferences.")
        kids = [
            Node("b1", "btn", "表示", n_actions=0,
                 focusable=True, checked=True),
            Node("c7", "chk", "スペルチェック", checked=True,
                 role="check box"),
            # Bar id renumbered s1 -> s9 across snapshots.
            Node("s9", "scr", "", scroll=560,
                 scroll_max=1120, role="scroll bar"),
        ]
        pack = [_pack("General", "show grid",
                      ["グリッドを表示"],
                      window="設定,Preferences")]
        hit = match_rule(
            task, _snap(kids, rev=2),
            history=["scr s1 =1120", "scr s2 =560"],
            packs=pack)
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "dialog-row")
        self.assertEqual(hit.actions[0].verb, "key")
        self.assertEqual(hit.actions[0].arg, "Tab")


if __name__ == "__main__":
    unittest.main()
