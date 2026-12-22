"""Post-AH: visible prefs toggle, noun missing from lexicon.

AH 0/8: arrival fired everywhere but wrap-text / adblock /
kill-dialog targets sat visible in the arrived dialog while
toggle-noun declined (折り返す / Block Advertisements /
終了の前に警告する matched no lexicon noun).  Also Web prefs
page buttons (Appearance/Privacy) tripped _settings_context
and prefs-explore never ran.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.model import Node, Snapshot  # noqa: E402
from aios.rules import match_rule  # noqa: E402


def snap(prefs_children, prefs_title="設定"):
    main = Node("w1", "win", "note.txt", focused=True,
                children=(Node("c3", "chk", "メインメニュー",
                               checked=False),))
    prefs = Node("w2", "win", prefs_title,
                 children=tuple(prefs_children))
    return Snapshot(rev=1, windows=(main, prefs))


def lines(hit):
    return [a.to_line().rsplit(" @", 1)[0]
            for a in hit.actions] if hit else None


class AhLexicon(unittest.TestCase):
    def test_wrap_text_visible_toggle(self):
        s = snap([Node("c10", "chk",
                       "自動的に行を折り返す (Alt+W)",
                       checked=True),
                  Node("c5", "chk", "行番号を表示(L)",
                       checked=False)])
        hit = match_rule(
            "Turn off wrap text in the Text Editor "
            "preferences.", s)
        self.assertEqual(hit.rule, "toggle-noun")
        self.assertEqual(lines(hit), ["chk c10 off"])

    def test_adblock_visible_toggle(self):
        s = snap([Node("c1", "chk", "Block Advertisements",
                       checked=False),
                  Node("c2", "chk", "Block Cookie Banners",
                       checked=False),
                  Node("c3x", "chk", "Block Popup Windows",
                       checked=False)],
                 prefs_title="Preferences")
        hit = match_rule(
            "Turn on adblock in the Web preferences.", s)
        self.assertEqual(hit.rule, "toggle-noun")
        self.assertEqual(lines(hit), ["chk c1 on"])

    def test_kill_dialog_visible_toggle(self):
        s = snap([Node("c1", "chk",
                       "プロセスの終了または強制停止の前に"
                       "警告する(F)", checked=True),
                  Node("c2", "chk", "スムーズ更新を有効にする(S)",
                       checked=False)])
        hit = match_rule(
            "Turn off the kill dialog in the System Monitor "
            "preferences.", s)
        self.assertEqual(hit.rule, "toggle-noun")
        self.assertEqual(lines(hit), ["chk c1 off"])

    def test_explore_unlabelled_scroll_bar(self):
        s = snap([Node("c4", "chk", "カスタムフォント(F)",
                       checked=False),
                  Node("v1", "scr", "", scroll=0,
                       scroll_max=1120)])
        hit = match_rule(
            "Turn on show grid in the Text Editor "
            "preferences.", s)
        self.assertEqual(hit.rule, "prefs-explore")
        self.assertEqual(lines(hit), ["scr v1 =1120"])

    def test_explore_not_blocked_by_sidebar_words(self):
        s = snap([Node("b1", "btn", "Appearance"),
                  Node("b2", "btn", "Privacy"),
                  Node("c1", "chk", "Mouse Gestures",
                       checked=False)],
                 prefs_title="Preferences")
        hit = match_rule(
            "Turn on inhibit logout in the Terminal "
            "preferences.", s)
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "prefs-explore")


if __name__ == "__main__":
    unittest.main()
