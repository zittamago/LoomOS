"""Hierarchy anchor + diff-first snapshot (oracle-ceiling design)."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from aios.agent import run_task
from aios.compositor import MockCompositor
from aios.model import Node, Snapshot
from aios.serialize import (estimate_tokens, to_diff_first_lines,
                            to_diff_lines, to_lines)


def dup_snapshot():
    return Snapshot(1, (
        Node("w-main", "win", "設定", focused=True, children=(
            Node("g-priv", "grp", "プライバシー", children=(
                Node("g-lock", "grp", "画面ロック", children=(
                    Node("c1", "chk", "", checked=False),)),)),
            Node("g-search", "grp", "検索候補", children=(
                Node("b-kyoto1", "btn", "京都"),
                Node("b-kyoto2", "btn", "京都"))),
            Node("b-save", "btn", "保存"),
            Node("t-name", "txt", "名前", value=""),
        )),))


class TestAnchor(unittest.TestCase):
    def test_duplicate_and_unlabelled_anchored(self):
        lines = to_lines(dup_snapshot())
        self.assertIn('btn b-kyoto1 "京都" @検索候補', lines)
        self.assertIn('btn b-kyoto2 "京都" @検索候補', lines)
        # Unlabelled switch: anchor supplies the missing context,
        # capped at the 2 nearest labelled ancestors.
        self.assertIn('chk c1 "" off @プライバシー>画面ロック', lines)

    def test_unique_focused_window_child_not_anchored(self):
        lines = to_lines(dup_snapshot())
        self.assertIn('btn b-save "保存"\n', lines + "\n")
        self.assertNotIn("@設定\n", lines)
        for line in lines.splitlines():
            if "b-save" in line or "t-name" in line:
                self.assertNotIn(" @", line)

    def test_anchor_truncation_and_space_folding(self):
        snap = Snapshot(1, (Node("w", "win", "Main Window Title Here",
                                 focused=False, children=(
            Node("g", "grp", "Search Candidates Group", children=(
                Node("b1", "btn", "Go"),)),)),))
        lines = to_lines(snap)
        # 12-char cap per level, whitespace folded to one token.
        self.assertIn('btn b1 "Go" @Search_Candi', lines)

    def test_anchors_off_restores_plain_lines(self):
        lines = to_lines(dup_snapshot(), anchors=False)
        self.assertNotIn(" @", lines)

    def test_secret_value_never_in_anchor_or_diff(self):
        snap = Snapshot(1, (Node("w", "win", "設定", focused=True,
                                 children=(
            Node("g", "grp", "アカウント", children=(
                Node("t-pw", "txt", "Password", value="hunter2",
                     secret=True),)),)),))
        self.assertNotIn("hunter2", to_lines(snap))
        self.assertIn('txt t-pw "Password" ="***" @アカウント',
                      to_lines(snap))


class TestDiffFirst(unittest.TestCase):
    def _pair(self):
        prev = Snapshot(1, (Node("w", "win", "設定", focused=True,
                                 children=(
            Node("c-wifi", "chk", "Wi-Fi", checked=False),
            Node("b-old", "btn", "旧"),
            Node("b-older", "btn", "旧2"),
            Node("t-q", "txt", "検索", value=""),)),))
        curr = Snapshot(2, (Node("w", "win", "設定", focused=True,
                                 children=(
            Node("c-wifi", "chk", "Wi-Fi", checked=True),
            Node("t-q", "txt", "検索", value="京都", focused=True),
            Node("g-cand", "grp", "検索候補", children=(
                Node("b-kyoto", "btn", "京都"),)),)),))
        return prev, curr

    def test_diff_header_added_before_changed(self):
        prev, curr = self._pair()
        diff = to_diff_lines(prev, curr)
        lines = diff.splitlines()
        self.assertTrue(lines[0].startswith("@rev 2 (diff from @1"))
        self.assertEqual(lines[1], "!changed:")
        added = next(i for i, l in enumerate(lines)
                     if l.startswith("+ "))
        changed = next(i for i, l in enumerate(lines)
                       if l.startswith("~ "))
        self.assertLess(added, changed)
        self.assertIn('+ btn b-kyoto "京都" @検索候補', diff)
        self.assertIn('~ chk c-wifi "Wi-Fi" on', diff)
        # Removed ids compactly on one line.
        self.assertIn("- b-old b-older", diff)
        # Focus line always present, actionable preferred.
        self.assertIn('!focus: txt t-q "検索" ="京都"', diff)

    def test_diff_no_changes_still_has_focus_line(self):
        prev, _ = self._pair()
        diff = to_diff_lines(prev, prev)
        self.assertIn("(no changes)", diff)
        self.assertIn("!focus:", diff)

    def test_diff_first_stateless_header_then_full(self):
        prev, curr = self._pair()
        text = to_diff_first_lines(prev, curr)
        self.assertLess(text.index("!changed:"),
                        text.index("!full:"))
        self.assertIn('btn b-kyoto "京都"', text.split("!full:")[1])
        # Single @rev header (diff header carries it).
        self.assertEqual(text.count("@rev"), 1)
        # No prev = plain full snapshot.
        self.assertEqual(to_diff_first_lines(None, curr),
                         to_lines(curr))

    def test_anchor_cost_bounded(self):
        kids = tuple(Node(f"b{i}", "btn", f"Button {i}")
                     for i in range(60))
        snap = Snapshot(1, (Node("w", "win", "Big", focused=True,
                                 children=kids),))
        # Unique labels under focused window: zero anchor cost.
        self.assertEqual(to_lines(snap),
                         to_lines(snap, anchors=False))
        dup = dup_snapshot()
        self.assertLess(estimate_tokens(to_lines(dup)),
                        estimate_tokens(to_lines(dup, anchors=False))
                        * 1.6)


class TestAgentWiring(unittest.TestCase):
    def _comp(self):
        return MockCompositor([Node("w", "win", "設定", focused=True,
                                    children=(
            Node("g", "grp", "検索候補", children=(
                Node("b-kyoto", "btn", "京都"),)),
            Node("c-wifi", "chk", "Wi-Fi", checked=False)))])

    def test_second_prompt_leads_with_changed(self):
        prompts = []
        outputs = iter(["chk c-wifi on", 'done "ok"'])
        def model(prompt, grammar):
            prompts.append(prompt)
            return next(outputs)
        r = run_task(self._comp(), "turn wifi on", model,
                     optimistic=False,
                     verify=lambda s: bool(
                         (n := s.find("c-wifi")) and n.checked))
        self.assertTrue(r.done)
        self.assertIn("@検索候補", prompts[0])
        self.assertIn("!changed:", prompts[1])
        self.assertIn('~ chk c-wifi "Wi-Fi" on', prompts[1])
        self.assertIn("!focus:", prompts[1])

    def test_diff_first_off_restores_plain_presentation(self):
        prompts = []
        outputs = iter(["chk c-wifi on", 'done "ok"'])
        def model(prompt, grammar):
            prompts.append(prompt)
            return next(outputs)
        r = run_task(self._comp(), "turn wifi on", model,
                     optimistic=False, diff_first=False,
                     verify=lambda s: bool(
                         (n := s.find("c-wifi")) and n.checked))
        self.assertTrue(r.done)
        self.assertNotIn("\n!changed:", prompts[1])
        self.assertNotIn("@検索候補", prompts[0])


if __name__ == "__main__":
    unittest.main()
