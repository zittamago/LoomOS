"""Post-AC prefs-dialog interior exploration shapes.

AC (non-Settings apps) measured 2/8 both conditions; arrival
was deterministic and the wall moved inside the dialog:
target on a subpage/page (snippets, solaris, visual bell in
振る舞い) or below the fold.  _prefs_explore_rule scrolls a
real scroll bar to max once, Tab-walks when no bar exists,
then presses unvisited page buttons (toggle-button chk /
page-tab / list-item btn, else a >=2 plain-btn page list),
bounded, never destructive/commit labels.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.model import Node, Snapshot  # noqa: E402
from aios.rules import match_rule  # noqa: E402

TASK = "Turn off the visual bell in the Terminal preferences."


def snap(prefs_children, title="設定"):
    main = Node("w1", "win", "ターミナル", focused=True,
                children=(Node("c1", "chk", "メインメニュー",
                               checked=False),))
    prefs = Node("w2", "win", title, children=prefs_children)
    return Snapshot(rev=1, windows=(main, prefs))


def lines(hit):
    return [a.to_line().rsplit(" @", 1)[0]
            for a in hit.actions] if hit else None


class PrefsExplore(unittest.TestCase):
    def test_scroll_bar_to_max_first(self):
        s = snap((
            Node("c5", "chk", "カーソルの点滅", checked=True,
                 role="switch"),
            Node("v1", "scr", "", scroll=0, scroll_max=100,
                 role="scroll bar")))
        hit = match_rule(TASK, s, history=["act b9"])
        self.assertEqual(hit.rule, "prefs-explore")
        self.assertEqual(lines(hit), ["scr v1 =100"])

    def test_tab_walk_when_no_scroll_bar(self):
        s = snap((
            Node("c5", "chk", "カーソルの点滅", checked=True,
                 role="switch"),))
        hit = match_rule(TASK, s, history=["act b9"])
        self.assertEqual(lines(hit), ["key Tab"])
        hit = match_rule(TASK, s, history=["act b9"] +
                         ["key Tab"] * 3)
        self.assertNotEqual(lines(hit), ["key Tab"])

    def test_page_toggle_buttons_visited_in_order(self):
        kids = (
            Node("c2", "chk", "一般", checked=True,
                 role="toggle button"),
            Node("c3", "chk", "振る舞い", checked=False,
                 role="toggle button"),
            Node("c4", "chk", "外観", checked=False,
                 role="toggle button"),
            Node("c5", "chk", "カーソルの点滅", checked=True,
                 role="switch"),
            Node("v1", "scr", "", scroll=100, scroll_max=100,
                 role="scroll bar"))
        hit = match_rule(TASK, snap(kids),
                         history=["act b9", "scr v1 =100"])
        self.assertEqual(hit.rule, "prefs-explore")
        self.assertEqual(lines(hit), ["chk c3 on"])
        # 振る舞い visited (now checked), next page is 外観;
        # the previously-current 一般 is not revisited first
        kids2 = (
            Node("c2", "chk", "一般", checked=False,
                 role="toggle button"),
            Node("c3", "chk", "振る舞い", checked=True,
                 role="toggle button"),
            Node("c4", "chk", "外観", checked=False,
                 role="toggle button"),
            Node("c5", "chk", "カーソルの点滅", checked=True,
                 role="switch"),
            Node("v1", "scr", "", scroll=100, scroll_max=100,
                 role="scroll bar"))
        hit = match_rule(TASK, snap(kids2),
                         history=["act b9", "scr v1 =100",
                                  "chk c3 on"])
        self.assertEqual(lines(hit), ["chk c4 on"])

    def test_page_tabs_unfocused_pressed(self):
        s = snap((
            Node("b2", "btn", "プロセス", focused=True,
                 role="page tab"),
            Node("b3", "btn", "リソース", role="page tab"),
            Node("c5", "chk", "依存関係を表示", checked=False,
                 role="switch"),
            Node("v1", "scr", "", scroll=50, scroll_max=50,
                 role="scroll bar")))
        hit = match_rule(
            "Turn on solaris mode in the System Monitor "
            "preferences.", s, history=["act b9", "scr v1 =50"])
        self.assertEqual(lines(hit), ["act b3"])

    def test_plain_btn_page_list_needs_two(self):
        one = snap((
            Node("b2", "btn", "振る舞い"),
            Node("c5", "chk", "カーソルの点滅", checked=True,
                 role="switch"),
            Node("v1", "scr", "", scroll=50, scroll_max=50,
                 role="scroll bar")))
        hit = match_rule(TASK, one,
                         history=["act b9", "scr v1 =50"])
        self.assertNotEqual(lines(hit), ["act b2"])
        two = snap((
            Node("b2", "btn", "一般"),
            Node("b3", "btn", "振る舞い"),
            Node("b4", "btn", "フォントを選択"),
            Node("b5", "btn", "閉じる"),
            Node("c5", "chk", "カーソルの点滅", checked=True,
                 role="switch"),
            Node("v1", "scr", "", scroll=50, scroll_max=50,
                 role="scroll bar")))
        hit = match_rule(TASK, two,
                         history=["act b9", "scr v1 =50"])
        self.assertEqual(lines(hit), ["act b2"])

    def test_visible_target_declines(self):
        s = snap((
            Node("c3", "chk", "振る舞い", checked=False,
                 role="toggle button"),
            Node("c5", "chk", "視覚ベル", checked=True,
                 role="switch")))
        hit = match_rule(TASK, s, history=["act b9"])
        self.assertEqual(lines(hit), ["chk c5 off"])

    def test_no_prefs_dialog_declines(self):
        s = snap((Node("c5", "chk", "何か", checked=True),),
                 title="情報")
        hit = match_rule(TASK, s, history=["act b9"] +
                         ["key Tab"] * 3)
        self.assertNotEqual(getattr(hit, "rule", None),
                            "prefs-explore")

    def test_history_total_bound_stops_exploration(self):
        # AD Ptyxis: page ids renumber, candidate-count bound
        # reset; history chk-on total must cap page presses
        kids = (
            Node("c2", "chk", "一般", checked=True,
                 role="toggle button"),
            Node("c3", "chk", "振る舞い", checked=False,
                 role="toggle button"),
            Node("c5", "chk", "カーソルの点滅", checked=True,
                 role="switch"),
            Node("v1", "scr", "", scroll=100, scroll_max=100,
                 role="scroll bar"))
        hist = ["chk c2 on"] + [f"chk c{i} on"
                                for i in range(6, 13)]
        hit = match_rule(TASK, snap(kids), history=hist)
        self.assertNotEqual(lines(hit), ["chk c3 on"])

    def test_total_step_cap_exact_rule_history(self):
        # AE Ptyxis: 18 explore steps consumed max_steps;
        # total cap (8) declines regardless of step kind
        s = snap((
            Node("c5", "chk", "カーソルの点滅", checked=True,
                 role="switch"),
            Node("v1", "scr", "", scroll=0, scroll_max=100,
                 role="scroll bar")))
        hit = match_rule(
            TASK, s, history=["act b9"],
            rule_history=["preferences-arrival"] +
            ["prefs-explore"] * 7)
        self.assertEqual(hit.rule, "prefs-explore")
        hit = match_rule(
            TASK, s, history=["act b9"],
            rule_history=["preferences-arrival"] +
            ["prefs-explore"] * 8)
        self.assertNotEqual(getattr(hit, "rule", None),
                            "prefs-explore")

    def test_total_step_cap_history_proxy(self):
        # no rule_history: explore-shaped lines sum to cap
        s = snap((
            Node("c3", "chk", "振る舞い", checked=False,
                 role="toggle button"),
            Node("c5", "chk", "カーソルの点滅", checked=True,
                 role="switch"),
            Node("v1", "scr", "", scroll=100, scroll_max=100,
                 role="scroll bar")))
        hist = (["act b9", "scr v1 =100"] + ["key Tab"] * 3 +
                [f"chk c{i} on" for i in range(6, 9)] +
                ["act b7", "act b8"])
        # proxy: scr1 + Tab3 + chk-on(3-1) + act(3-1) = 8
        hit = match_rule(TASK, s, history=hist)
        self.assertNotEqual(getattr(hit, "rule", None),
                            "prefs-explore")

    def test_back_after_subpage_exhausted(self):
        s = snap((
            Node("b2", "btn", "戻る"),
            Node("c5", "chk", "カーソルの点滅", checked=True,
                 role="switch"),
            Node("v1", "scr", "", scroll=50, scroll_max=50,
                 role="scroll bar")))
        # page row b7 was pressed to enter this subpage; the
        # row list is gone, only back remains -> back once
        hit = match_rule(TASK, s,
                         history=["act b9", "scr v1 =50",
                                  "act b7"] + ["key Tab"] * 3)
        self.assertEqual(lines(hit), ["act b2"])
        hit = match_rule(TASK, s,
                         history=["act b9", "scr v1 =50",
                                  "act b7", "act b2"] +
                         ["key Tab"] * 3)
        self.assertNotEqual(lines(hit), ["act b2"])


if __name__ == "__main__":
    unittest.main()
