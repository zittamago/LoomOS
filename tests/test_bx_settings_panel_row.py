"""Set BX: Settings panel arrival from pack page + raw-only row.

BW seam: fresh Settings tasks name only the key, never the
panel, so panel navigation declined and pack rows were never
reached; show-full-name was funnel raw-only with dialog-row
firing once and no flip.  BX: (1) a pack dialog page whose
page_label is a known Settings panel and whose row map claims
the task key names the arrival panel; (2) a Settings window
titled by its panel is an arrived prefs dialog when the pack
hint is Settings, so dialog-row owns the interior; (3) when
the claiming page is current but the row is absent from the
pruned snapshot (raw-only / below fold), dialog-row reveals
in place (scroll max -> mid -> bounded Tab) instead of
declining to page presses that walk away.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.model import Node, Snapshot
from aios.rules import match_rule
from aios.setup_pack import validate_pack

TASK = ("Turn on show full name in top bar in the "
        "Settings preferences.")


def _pack(page="プライバシーとセキュリティ"):
    return validate_pack({
        "pack": "settings-bx",
        "dialog_pages": [{
            "page_label": page,
            "entries": ["トップバーにフルネームを表示"],
            "negatives": [],
            "window": "設定,Settings",
            "rows": [{"key": "show full name in top bar",
                      "labels": ["トップバーにフルネームを表示",
                                 "Show full name in top bar"]}],
            "negative_rows": []}]})


def _overview():
    kids = [Node("b1", "btn", "外観", role="list item",
                 n_actions=0, focusable=True),
            Node("b2", "btn", "プライバシーとセキュリティ",
                 role="list item", n_actions=0, focusable=True),
            Node("b3", "btn", "ネットワーク", role="list item",
                 n_actions=0, focusable=True),
            Node("c1", "chk", "位置情報サービス", checked=False,
                 role="check box")]
    return Snapshot(rev=1, windows=(
        Node("w1", "win", "設定", focused=True,
             children=tuple(kids)),))


def _panel(row=True, bar=False):
    kids = [Node("b2", "btn", "プライバシーとセキュリティ",
                 role="list item", n_actions=0, focusable=True,
                 focused=True),
            Node("c9", "chk", "位置情報サービス", checked=False,
                 role="check box")]
    if row:
        kids.append(Node("c1", "chk",
                         "トップバーにフルネームを表示",
                         checked=False, role="check box"))
    if bar:
        kids.append(Node("v1", "scr", "", scroll=0,
                         scroll_max=100, role="scroll bar"))
    return Snapshot(rev=2, windows=(
        Node("w1", "win", "プライバシーとセキュリティ",
             focused=True, children=tuple(kids)),))


class SettingsPanelArrival(unittest.TestCase):
    def test_pack_page_names_panel_search(self):
        hit = match_rule(TASK, _overview(), packs=[_pack()])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "settings-search-entry")
        self.assertEqual(hit.actions[0].verb, "key")
        self.assertEqual(hit.actions[0].arg, "ctrl+f")

    def test_no_pack_no_panel_arrival(self):
        hit = match_rule(TASK, _overview())
        self.assertTrue(
            hit is None or hit.rule != "settings-search-entry")

    def test_non_panel_page_declines(self):
        hit = match_rule(TASK, _overview(),
                         packs=[_pack(page="General")])
        self.assertTrue(
            hit is None or hit.rule != "settings-search-entry")

    def test_panel_title_is_arrived_dialog_row_flips(self):
        hit = match_rule(TASK, _panel(), packs=[_pack()])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "dialog-row")
        self.assertEqual(hit.actions[0].verb, "chk")
        self.assertEqual(hit.actions[0].target, "c1")
        self.assertEqual(hit.actions[0].arg, "on")


class RawOnlyRowReveal(unittest.TestCase):
    def test_scroll_max_then_mid_then_tab(self):
        hit = match_rule(TASK, _panel(row=False, bar=True),
                         packs=[_pack()])
        self.assertEqual(hit.rule, "dialog-row")
        self.assertEqual(hit.actions[0].verb, "scr")
        self.assertEqual(hit.actions[0].amount, 100)
        hit = match_rule(TASK, _panel(row=False, bar=True),
                         history=["scr v1 =100"],
                         packs=[_pack()])
        self.assertEqual(hit.rule, "dialog-row")
        self.assertEqual(hit.actions[0].amount, 50)
        hit = match_rule(
            TASK, _panel(row=False, bar=True),
            history=["scr v1 =100", "scr v1 =50"],
            packs=[_pack()])
        self.assertEqual(hit.rule, "dialog-row")
        self.assertEqual(hit.actions[0].verb, "key")
        self.assertEqual(hit.actions[0].arg, "Tab")

    def test_tab_walk_bounded(self):
        hit = match_rule(TASK, _panel(row=False),
                         history=["key Tab"] * 12,
                         packs=[_pack()])
        self.assertTrue(hit is None
                        or hit.rule != "dialog-row")

    def test_row_absent_other_page_declines(self):
        # Claiming page is privacy; current window is the
        # overview (設定) with no privacy title/tab focused:
        # reveal must not fire, arrival/explore own it.
        hit = match_rule(TASK, _overview(), packs=[_pack()])
        self.assertNotEqual(hit.rule, "dialog-row")


if __name__ == "__main__":
    unittest.main()
