"""Value-control family (sets DO/DP): rule + live sel."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from aios.model import Node, Snapshot
from aios.rules import match_rule


def snap(*nodes):
    return Snapshot(rev=1, windows=(Node(
        id="w1", kind="win", label="設定", focused=True,
        children=tuple(nodes)),))


class ValueControlRuleTest(unittest.TestCase):
    def test_indent_sel(self):
        s = snap(Node(id="s1", kind="sel", label="文字",
                      accessible_id="character_row"))
        hit = match_rule(
            "Set the indent style to space in the Text "
            "Editor preferences.", s)
        self.assertEqual(hit.rule, "value-control")
        self.assertEqual(hit.actions[0].verb, "sel")
        self.assertEqual(hit.actions[0].arg, "スペース")

    def test_week_start_sel(self):
        s = snap(Node(id="s1", kind="sel",
                      label="週の始まりの曜日(I)",
                      accessible_id="week_start_day_row"))
        hit = match_rule(
            "Set the week start day to monday in the "
            "Settings preferences.", s)
        self.assertEqual(hit.actions[0].arg, "月曜日")

    def test_cursor_radio_page(self):
        s = snap(Node(id="g1", kind="grp",
                      label="カーソルの大きさ", children=(
                          Node(id="c1", kind="chk",
                               label="標準", checked=True),
                          Node(id="c2", kind="chk",
                               label="大", checked=False))))
        hit = match_rule(
            "Set the cursor size to 48 in the Settings "
            "accessibility preferences.", s)
        self.assertEqual(hit.actions[0].verb, "chk")
        self.assertEqual(hit.actions[0].target, "c2")

    def test_cursor_entry(self):
        s = snap(Node(id="b1", kind="btn",
                      label="カーソルの大きさ(C)"))
        hit = match_rule(
            "Set the cursor size to 24 in the Settings "
            "accessibility preferences.", s)
        self.assertEqual(hit.actions[0].verb, "act")

    def test_files_mode_button(self):
        s = snap(Node(id="b1", kind="btn", label="一覧表示"))
        hit = match_rule(
            "Set the default folder viewer to list-view "
            "in the Files preferences.", s)
        self.assertEqual(hit.actions[0].target, "b1")

    def test_files_sort_declines(self):
        # View-options sort is per-folder metadata, not
        # default-sort-order (probe 2026-12-19); prefs
        # dialog has no default-sort row.  Decline.
        s = snap(Node(id="c1", kind="chk",
                      label="表示オプション", checked=False),
                 Node(id="b1", kind="btn", label="サイズ(S)"))
        hit = match_rule(
            "Set the default sort order to size in the "
            "Files preferences.", s)
        self.assertTrue(hit is None
                        or hit.rule != "value-control")

    def test_week_start_panel_route(self):
        # Sidebar システム press never switches panels;
        # week-start must route via Settings panel arrival
        # (datetime), not settings-subpage sidebar press.
        s = snap(
            Node(id="b1", kind="btn", label="Wi-Fi"),
            Node(id="b2", kind="btn", label="ネットワーク"),
            Node(id="b3", kind="btn", label="システム"),
            Node(id="b4", kind="btn",
                 label="アクセシビリティ"))
        hit = match_rule(
            "Set the week start day to monday in the "
            "Settings preferences.", s)
        self.assertIsNotNone(hit)
        self.assertNotEqual(hit.rule, "settings-subpage")

    def test_no_row_declines(self):
        # tab-width / mag-factor: no observed GUI row.
        s = snap(Node(id="b1", kind="btn", label="閉じる"))
        self.assertIsNone(match_rule(
            "Set the tab width to 8 in the Text Editor "
            "preferences.", s))
        hit = match_rule(
            "Set the magnifier zoom factor to 3.0 in the "
            "Settings accessibility preferences.", s)
        self.assertTrue(hit is None
                        or hit.rule != "value-control")

    def test_history_guard(self):
        s = snap(Node(id="s1", kind="sel", label="文字",
                      accessible_id="character_row"))
        hit = match_rule(
            "Set the indent style to tab in the Text "
            "Editor preferences.", s,
            history=['sel s1 "タブ"'])
        self.assertTrue(hit is None
                        or hit.rule != "value-control")


if __name__ == "__main__":
    unittest.main()
