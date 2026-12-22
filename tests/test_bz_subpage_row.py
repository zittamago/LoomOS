"""Set BZ: Settings subpage arrival + reveal yields to walk.

BY seam: panel arrival fired 7/7 but in-panel/subpage rows
(a11y beep/magnifier) stayed funnel none -- the subpage
window title (タイピング) was not recognised as an arrived
prefs dialog, and dialog-row reveal Tabs on the panel top
preempted the prefs-explore subpage walk.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.model import Node, Snapshot
from aios.rules import match_rule
from aios.setup_pack import validate_pack

TASK = ("Turn on slowkeys beep accept in the "
        "Settings preferences.")


def _pack():
    return validate_pack({
        "pack": "settings-bz",
        "dialog_pages": [{
            "page_label": "アクセシビリティ",
            "entries": ["スローキー"],
            "negatives": [],
            "window": "設定,Settings",
            "rows": [{"key": "slowkeys beep accept",
                      "labels": ["キー入力を受け付けたらビープ音",
                                 "Beep when a key is accepted"]}],
            "negative_rows": []}]})


def _sidebar():
    return [Node("b1", "btn", "外観", role="list item",
                 n_actions=0, focusable=True),
            Node("b2", "btn", "アクセシビリティ",
                 role="list item", n_actions=0,
                 focusable=True, checked=True),
            Node("b3", "btn", "ネットワーク", role="list item",
                 n_actions=0, focusable=True)]


def _subpage():
    kids = _sidebar() + [
        Node("c1", "chk", "キー入力を受け付けたらビープ音",
             checked=False, role="check box")]
    return Snapshot(rev=3, windows=(
        Node("w1", "win", "タイピング", focused=True,
             children=tuple(kids)),))


def _panel_top():
    kids = _sidebar() + [
        Node("b4", "btn", "タイピング", role="list item",
             n_actions=0, focusable=True),
        Node("b5", "btn", "見る", role="list item",
             n_actions=0, focusable=True),
        Node("c9", "chk", "スクリーンリーダー",
             checked=False, role="check box")]
    return Snapshot(rev=2, windows=(
        Node("w1", "win", "アクセシビリティ", focused=True,
             children=tuple(kids)),))


class SubpageRow(unittest.TestCase):
    def test_subpage_title_dialog_row_flips(self):
        hit = match_rule(TASK, _subpage(), packs=[_pack()])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "dialog-row")
        self.assertEqual(hit.actions[0].verb, "chk")
        self.assertEqual(hit.actions[0].target, "c1")

    def test_panel_top_reveal_yields_to_subpage_walk(self):
        hit = match_rule(TASK, _panel_top(), packs=[_pack()])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "prefs-explore")


if __name__ == "__main__":
    unittest.main()
