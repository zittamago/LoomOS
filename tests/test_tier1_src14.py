"""Tier1 src14: screen-blank native, editor append/replace,
win-focus fallback, files rename/trash completion (src13 9/14)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.gbnf import grammar_for
from aios.model import Node, Snapshot
from aios.rules import match_rule


def lines(hit):
    return [a.to_line().rsplit(" @", 1)[0] for a in hit.actions] \
        if hit else None


def snap(win_label, children, focused=True):
    win = Node("w1", "win", win_label, focused=focused,
               children=tuple(children))
    return Snapshot(1, (win,))


class ScreenBlankNativeTests(unittest.TestCase):
    def power(self):
        return snap("電源", [
            Node("b1", "btn", "省電力(P)"),
            Node("b2", "btn", "電源"),
            Node("b3", "btn", "ディスプレイ"),
        ])

    def test_no_attempt_keeps_gui_nav(self):
        hit = match_rule("Set screen blank to 10 minutes.",
                         self.power())
        self.assertNotEqual(hit.rule if hit else None,
                            "settings-native")

    def test_nav_attempted_target_absent_emits_native(self):
        hit = match_rule("Set screen blank to 10 minutes.",
                         self.power(),
                         history=["act b1", "act b2"])
        self.assertEqual(hit.rule, "settings-native")
        self.assertEqual(
            lines(hit),
            ["native gsettings:org.gnome.desktop.session:"
             "idle-delay=600"])


class EditorAppendReplaceTests(unittest.TestCase):
    def editor(self, value):
        return snap("notes.txt", [
            Node("t1", "txt", "", value=value),
            Node("c1", "chk", "メインメニュー", checked=False),
        ])

    def test_append_line(self):
        hit = match_rule(
            "Add a second line 'second line' and save.",
            self.editor("first line\n"))
        self.assertEqual(hit.rule, "editor-append")
        self.assertEqual(
            lines(hit),
            ['set t1 "first line\\nsecond line\\n"'])

    def test_append_already_present_declines(self):
        hit = match_rule(
            "Add a second line 'second line' and save.",
            self.editor("first line\nsecond line\n"))
        self.assertNotEqual(hit.rule if hit else None,
                            "editor-append")

    def test_replace_all(self):
        hit = match_rule(
            "Replace 'foo' with 'bar' everywhere and save.",
            self.editor("foo foo\n"))
        self.assertEqual(hit.rule, "editor-replace")
        self.assertEqual(lines(hit), ['set t1 "bar bar\\n"'])


class FilesCompletionTests(unittest.TestCase):
    def files(self, label):
        return snap("aios-tier1", [
            Node("b1", "btn", "現在のフォルダーメニュー"),
            Node("b2", "btn", label),
            Node("b3", "btn", "ホーム"),
        ])

    def test_rename_after_select_act_sends_f2(self):
        hit = match_rule("Rename draft.txt to final.txt.",
                         self.files("draft.txt. ファイル"),
                         history=["act b2"])
        self.assertEqual(lines(hit), ["key F2"])

    def test_trash_after_select_act_sends_delete(self):
        hit = match_rule("Move junk.txt to the trash.",
                         self.files("junk.txt. ファイル"),
                         history=["act b2"])
        self.assertEqual(lines(hit), ["key Delete"])

    def test_rename_first_step_selects(self):
        hit = match_rule("Rename draft.txt to final.txt.",
                         self.files("draft.txt. ファイル"))
        self.assertEqual(lines(hit), ["act b2"])


class WinFocusGrammarTests(unittest.TestCase):
    def test_exclude_win_focus(self):
        s = snap("rep.txt", [Node("t1", "txt", "", value="foo")],
                 focused=False)
        self.assertIn("win-focus-id", grammar_for(s, batch=True))
        self.assertNotIn(
            "win-focus-id",
            grammar_for(s, batch=True, exclude_win_focus=True))


if __name__ == "__main__":
    unittest.main()
