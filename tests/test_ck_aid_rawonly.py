"""Set CK: trajectory aid logging + raw-only reach.

CJ show-map flipped via dialog-row but trajectory serialized
neither accessible_id nor the rule reason, so aid vs pack
label attribution was unprovable.  CI negotiate-port sat
raw-only in the remote-desktop subpage and CJ editor rows
were pruned below the fold: BX reveal was restricted to
Settings-panel claims and yielded forever inside a subpage
(back row present), so neither revealed.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.model import Node, Snapshot
from aios.rules import match_rule
from aios.setup_pack import validate_pack
from aios.trajectory import make_step_event, snapshot_record


def _pack(page, key, labels, window="設定,Settings"):
    return validate_pack({
        "pack": "ck",
        "dialog_pages": [{
            "page_label": page, "entries": list(labels),
            "negatives": [], "window": window,
            "rows": [{"key": key, "labels": list(labels)}],
            "negative_rows": []}]})


class TrajectoryAid(unittest.TestCase):
    def test_snapshot_record_carries_accessible_id(self):
        snap = Snapshot(rev=1, windows=(Node(
            "w1", "win", "設定", children=(
                Node("c1", "chk", "ミニマップを表示",
                     checked=False, role="check box",
                     accessible_id="show_map_switch"),)),))
        rec = snapshot_record(snap)
        nodes = {n["id"]: n for n in rec["nodes"]}
        self.assertEqual(nodes["c1"]["accessible_id"],
                         "show_map_switch")
        self.assertNotIn("accessible_id", nodes["w1"])

    def test_step_event_carries_rule_reason(self):
        snap = Snapshot(rev=1, windows=(
            Node("w1", "win", "設定"),))
        ev = make_step_event(
            task="t", step=1, before=snap, after=snap,
            actions=[], applied=[], raw_lines=[],
            error=None, verdict="ok", tags=[],
            rule_name="dialog-row",
            rule_reason="via aid aid=show_map_switch")
        self.assertEqual(ev["rule_reason"],
                         "via aid aid=show_map_switch")


class ViaAttribution(unittest.TestCase):
    TASK = ("Turn on show map in the Text Editor "
            "preferences.")

    def _snap(self, label, aid=""):
        return Snapshot(rev=1, windows=(Node(
            "w1", "win", "設定", focused=True, children=(
                Node("c1", "chk", label, checked=False,
                     role="check box", accessible_id=aid),
                Node("c2", "chk", "行番号を表示",
                     checked=True, role="check box"))),))

    def test_label_flip_names_via_label(self):
        hit = match_rule(
            self.TASK, self._snap("ミニマップを表示"),
            packs=[_pack("表示", "show map",
                         ["ミニマップを表示"],
                         window="設定,Preferences")])
        self.assertEqual(hit.rule, "dialog-row")
        self.assertIn("via label", hit.reason)

    def test_aid_flip_names_via_aid(self):
        # Label matches no pack label; aid carries the key.
        hit = match_rule(
            self.TASK,
            self._snap("概要を表示", aid="showMapSwitch"),
            packs=[_pack("表示", "show map",
                         ["ミニマップを表示"],
                         window="設定,Preferences")])
        self.assertEqual(hit.rule, "dialog-row")
        self.assertIn("via aid", hit.reason)
        self.assertIn("aid=showMapSwitch", hit.reason)


class RawOnlyReach(unittest.TestCase):
    def test_settings_subpage_raw_only_reveals(self):
        # CI negotiate-port shape: inside remote-desktop
        # subpage (back row, scrollable), claim page is not
        # a Settings panel, row pruned below the fold.
        task = ("Turn off negotiate port in the Settings "
                "preferences.")
        kids = [
            Node("b1", "btn", "ネットワーク", n_actions=0,
                 focusable=True),
            Node("b3", "btn", "システム", n_actions=0,
                 focusable=True, checked=True),
            Node("b0", "btn", "戻る", n_actions=1,
                 focusable=True),
            Node("c7", "chk", "リモートデスクトップ",
                 checked=True, role="toggle button",
                 n_actions=1),
            Node("s1", "scr", "", scroll=0, scroll_max=100,
                 role="scroll bar"),
        ]
        snap = Snapshot(rev=3, windows=(
            Node("w1", "win", "リモートデスクトップ",
                 focused=True, children=tuple(kids)),))
        hit = match_rule(
            task, snap,
            packs=[_pack("リモートデスクトップ",
                         "negotiate port",
                         ["ポートをネゴシエート"])])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "dialog-row")
        self.assertEqual(hit.actions[0].verb, "scr")
        self.assertEqual(hit.actions[0].amount, 100)

    def test_editor_prefs_page_raw_only_reveals(self):
        # CJ shape: non-Settings prefs dialog, claiming
        # sidebar page checked/current, row pruned.
        task = ("Turn on enable snippets in the Text "
                "Editor preferences.")
        kids = [
            Node("b1", "btn", "表示", n_actions=0,
                 focusable=True, checked=True),
            Node("b2", "btn", "エディター", n_actions=0,
                 focusable=True),
            Node("c7", "chk", "行番号を表示", checked=True,
                 role="check box"),
            Node("s1", "scr", "", scroll=0, scroll_max=80,
                 role="scroll bar"),
        ]
        snap = Snapshot(rev=2, windows=(
            Node("w1", "win", "設定", focused=True,
                 children=tuple(kids)),))
        # Unvisited sibling page: explore owns it first
        # (CA/BB protection); after the walk, reveal.
        hit = match_rule(
            task, snap, history=["act b2"],
            packs=[_pack("表示", "enable snippets",
                         ["スニペットを有効化"],
                         window="設定,Preferences")])
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "dialog-row")
        self.assertEqual(hit.actions[0].verb, "scr")


if __name__ == "__main__":
    unittest.main()
