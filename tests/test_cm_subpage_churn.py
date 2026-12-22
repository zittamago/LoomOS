"""Set CM: subpage arrival + reveal churn.

CK negotiate-port: pack claims page リモートデスクトップ
(a subpage of システム, not a sidebar panel).  Sidebar
panels ranked -20 and were filtered out of prefs-explore,
so it pressed power-profile content rows on the leftover
電源 panel and never walked to システム.  CK show-grid:
dialog-row reveal fired 14x (scr max, scr mid, 12 Tabs)
on a row absent from the snapshot.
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
        "pack": "cm",
        "dialog_pages": [{
            "page_label": page, "entries": list(labels),
            "negatives": [], "window": window,
            "rows": [{"key": key, "labels": list(labels)}],
            "negative_rows": []}]})


class SubpageArrival(unittest.TestCase):
    TASK = ("Turn off negotiate port in the Settings "
            "preferences.")
    PACK = None

    @classmethod
    def setUpClass(cls):
        cls.PACK = [_pack("リモートデスクトップ",
                          "negotiate port",
                          ["ポートをネゴシエート"])]

    def test_sidebar_walk_beats_content_rows(self):
        # Leftover 電源 panel: sidebar panels + power
        # profile content rows, entry not visible.
        kids = [
            Node("b1", "btn", "ネットワーク", n_actions=0,
                 focusable=True, role="list item"),
            Node("b2", "btn", "電源", n_actions=0,
                 focusable=True, role="list item",
                 checked=True),
            Node("b3", "btn", "システム", n_actions=0,
                 focusable=True, role="list item"),
            Node("b4", "btn", "省電力", n_actions=1,
                 focusable=True),
            Node("b5", "btn", "バランス", n_actions=1,
                 focusable=True),
            Node("c1", "chk", "画面を暗くする",
                 checked=False, role="check box"),
        ]
        snap = Snapshot(rev=1, windows=(
            Node("w1", "win", "設定", focused=True,
                 children=tuple(kids)),))
        # Set CQ: host search + native deep-link run first;
        # after they settle, sidebar walk owns and the host
        # panel (b3) outranks other sidebar panels.
        hit = match_rule(
            self.TASK, snap, packs=self.PACK,
            history=["key ctrl+f",
                     'set t1 "システム"',
                     "key Enter", "wait 1200",
                     "native settings-panel:system"])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "prefs-explore")
        self.assertEqual(hit.actions[0].target, "b3")

    def test_claim_entry_outranks_sidebar(self):
        # システム panel reached: entry row visible.
        kids = [
            Node("b1", "btn", "ネットワーク", n_actions=0,
                 focusable=True, role="list item"),
            Node("b3", "btn", "システム", n_actions=0,
                 focusable=True, role="list item",
                 checked=True),
            Node("b4", "btn", "リモートデスクトップ",
                 n_actions=0, focusable=True),
            Node("b5", "btn", "日時と時刻", n_actions=0,
                 focusable=True),
            Node("c1", "chk", "自動時刻設定",
                 checked=True, role="check box"),
        ]
        snap = Snapshot(rev=1, windows=(
            Node("w1", "win", "設定", focused=True,
                 children=tuple(kids)),))
        hit = match_rule(self.TASK, snap, packs=self.PACK)
        self.assertIsNotNone(hit)
        self.assertEqual(hit.actions[0].target, "b4")


class RevealChurn(unittest.TestCase):
    def test_tab_cap_six_after_scroll_reveal(self):
        task = ("Turn on show grid in the Text Editor "
                "preferences.")
        kids = [
            Node("b1", "btn", "表示", n_actions=0,
                 focusable=True, checked=True),
            Node("c7", "chk", "スペルチェック", checked=True,
                 role="check box"),
            Node("s1", "scr", "", scroll=560,
                 scroll_max=1120, role="scroll bar"),
        ]
        snap = Snapshot(rev=2, windows=(
            Node("w1", "win", "設定", focused=True,
                 children=tuple(kids)),))
        pack = [_pack("General", "show grid",
                      ["グリッドを表示"],
                      window="設定,Preferences")]
        hist = ["scr s1 =1120", "scr s1 =560"] \
            + ["key Tab"] * 6
        hit = match_rule(task, snap, history=hist,
                         packs=pack)
        self.assertTrue(
            hit is None or hit.rule != "dialog-row",
            f"reveal churned past cap: {hit}")
        # Under the cap, reveal still Tabs.
        hit2 = match_rule(task, snap,
                          history=hist[:-1], packs=pack)
        self.assertIsNotNone(hit2)
        self.assertEqual(hit2.rule, "dialog-row")
        self.assertEqual(hit2.actions[0].verb, "key")


if __name__ == "__main__":
    unittest.main()
