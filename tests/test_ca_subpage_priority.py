"""Set CA: subpage entry priority (BZ seams).

BZ live: a11y panel arrived with タイピング(T) visible, but
dialog-row reveal scr/Tab ran first and the one
prefs-explore turn chose chk c2 -- live subpage rows are
focusable btn role "", never candidates while a chk toggle
button existed.  Also: titlebar-uses-system-font routed to
the system panel ("system" in the target phrase beat the
pack claim), and disable-lock-screen negative never fired
on a leftover 共有 panel (title/hint proof failed).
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
        "pack": "settings-ca",
        "dialog_pages": [
            {"page_label": "アクセシビリティ",
             "entries": ["スローキー"], "negatives": [],
             "window": "設定,Settings",
             "rows": [{"key": "slowkeys beep accept",
                       "labels": ["キー入力を受け付けたら"
                                  "ビープ音"]}],
             "negative_rows": []},
            {"page_label": "外観", "entries": [],
             "negatives": [], "window": "設定,Settings",
             "rows": [{"key": "titlebar uses system font",
                       "labels": ["タイトルバーにシステム"
                                  "フォントを使用"]}],
             "negative_rows": []},
            {"page_label": "プライバシーとセキュリティ",
             "entries": [], "negatives": [],
             "window": "設定,Settings", "rows": [],
             "negative_rows": [{
                 "key": "disable camera",
                 "schema": "org.gnome.desktop.privacy",
                 "key_name": "disable-camera"}]}]})


def _panel_top():
    kids = [
        Node("b1", "btn", "ネットワーク", n_actions=0,
             focusable=True),
        Node("b2", "btn", "外観", n_actions=0,
             focusable=True),
        Node("b3", "btn", "アクセシビリティ", n_actions=0,
             focusable=True, checked=True),
        Node("c1", "chk", "常にアクセシビリティメニューを"
             "表示する(A)", checked=False,
             role="toggle button", n_actions=1),
        Node("c2", "chk", "スクリーンリーダー",
             checked=False, role="toggle button",
             n_actions=1),
        Node("b4", "btn", "見る(S)", n_actions=0,
             focusable=True),
        Node("b5", "btn", "タイピング(T)", n_actions=0,
             focusable=True),
        Node("b6", "btn", "ポインターとクリック(P)",
             n_actions=0, focusable=True),
        Node("s1", "scr", "", scroll=0, scroll_max=100),
    ]
    return Snapshot(rev=2, windows=(
        Node("w1", "win", "設定", focused=True,
             children=tuple(kids)),))


class SubpagePriority(unittest.TestCase):
    def test_subpage_entry_beats_chk_and_reveal(self):
        hit = match_rule(TASK, _panel_top(), packs=[_pack()])
        self.assertEqual(hit.rule, "prefs-explore")
        self.assertEqual(hit.actions[0].verb, "act")
        self.assertIn(hit.actions[0].target,
                      ("b4", "b5", "b6"))

    def test_reveal_yields_even_after_tab(self):
        hit = match_rule(TASK, _panel_top(),
                         history=("key Tab", "scr s1 =100"),
                         packs=[_pack()])
        self.assertEqual(hit.rule, "prefs-explore")
        self.assertIn(hit.actions[0].target,
                      ("b4", "b5", "b6"))

    def test_walk_visits_next_subpage(self):
        hit = match_rule(TASK, _panel_top(),
                         history=("act b4",), packs=[_pack()])
        self.assertEqual(hit.actions[0].target, "b5")

    def test_subpage_return_before_wrong_rows(self):
        kids = [
            Node("b1", "btn", "ネットワーク", n_actions=0,
                 focusable=True),
            Node("b3", "btn", "アクセシビリティ",
                 n_actions=0, focusable=True, checked=True),
            Node("b0", "btn", "戻る", n_actions=1,
                 focusable=True),
            Node("c7", "chk", "点滅カーソル", checked=False,
                 role="toggle button", n_actions=1),
        ]
        snap = Snapshot(rev=3, windows=(
            Node("w1", "win", "見る", focused=True,
                 children=tuple(kids)),))
        hit = match_rule(TASK, snap, history=("act b4",),
                         packs=[_pack()])
        self.assertEqual(hit.rule, "prefs-explore")
        self.assertEqual(hit.actions[0].target, "b0")

    def test_pack_panel_beats_system_phrase(self):
        kids = [
            Node("b1", "btn", "ネットワーク", n_actions=0,
                 focusable=True),
            Node("b2", "btn", "外観", n_actions=0,
                 focusable=True),
            Node("b3", "btn", "システム", n_actions=0,
                 focusable=True),
            Node("t1", "txt", "検索", value=""),
        ]
        snap = Snapshot(rev=1, windows=(
            Node("w1", "win", "設定", focused=True,
                 children=tuple(kids)),))
        hit = match_rule(
            "Turn on titlebar uses system font in the "
            "Settings preferences.", snap,
            history=("key ctrl+f",), packs=[_pack()])
        self.assertIsNotNone(hit)
        self.assertIn("外観", hit.reason + str(
            [a.arg for a in hit.actions]))

    def test_negative_on_leftover_panel(self):
        kids = [
            Node("b1", "btn", "ネットワーク", n_actions=0,
                 focusable=True),
            Node("b2", "btn", "外観", n_actions=0,
                 focusable=True),
            Node("b3", "btn", "共有", n_actions=0,
                 focusable=True, checked=True),
            Node("c1", "chk", "メディア共有", checked=False,
                 role="toggle button", n_actions=1),
        ]
        snap = Snapshot(rev=1, windows=(
            Node("w1", "win", "共有", focused=True,
                 children=tuple(kids)),))
        hit = match_rule(
            "Turn on disable camera in the Settings "
            "preferences.", snap, packs=[_pack()])
        self.assertIsNotNone(hit)
        self.assertIn(hit.rule, ("dialog-negative",
                                "settings-native"))


if __name__ == "__main__":
    unittest.main()
