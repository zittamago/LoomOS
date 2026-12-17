"""Tier1 src15: screen-blank sel value-label, editor-write,
Files row Selection (src14 10/14)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.live import Candidate, _do_action
from aios.model import Node, Snapshot
from aios.rules import match_rule


def lines(hit):
    return [a.to_line().rsplit(" @", 1)[0] for a in hit.actions] \
        if hit else None


def snap(win_label, children, focused=True):
    win = Node("w1", "win", win_label, focused=focused,
               children=tuple(children))
    return Snapshot(1, (win,))


class ScreenBlankSelValueLabelTests(unittest.TestCase):
    def test_value_label_combo_emits_native(self):
        # src14 live shape: sel label="" value=field label,
        # no options extracted.
        s = snap("設定", [
            Node("b6", "btn", "電源", focused=True),
            Node("b24", "btn", "省電力(P)", focused=True),
            Node("s1", "sel", "",
                 value="画面が暗くなるまでの時間(E)"),
        ])
        hit = match_rule("Set screen blank to 10 minutes.", s,
                         history=["act b30", "act b24"])
        self.assertEqual(hit.rule, "settings-native")
        self.assertEqual(
            lines(hit),
            ["native gsettings:org.gnome.desktop.session:"
             "idle-delay=600"])


class EditorWriteTests(unittest.TestCase):
    def editor(self, value):
        return snap("hello.txt (~/aios-tier1) - テキストエディター", [
            Node("t1", "txt", "", value=value),
            Node("c3", "chk", "メインメニュー", checked=False),
            Node("b7", "btn", "rep.txt"),
        ])

    def test_write_into_empty_buffer(self):
        hit = match_rule(
            "Write 'hello aios' in the editor and save the file.",
            self.editor(""))
        self.assertEqual(hit.rule, "editor-write")
        self.assertEqual(lines(hit), ['set t1 "hello aios"'])

    def test_write_declines_nonempty_buffer(self):
        hit = match_rule(
            "Write 'hello aios' in the editor and save the file.",
            self.editor("existing\n"))
        self.assertNotEqual(hit.rule if hit else None,
                            "editor-write")


class FakeObj:
    def __init__(self, name, role, parent=None, children=()):
        self._name, self._role = name, role
        self._parent, self._children = parent, list(children)
        self.selected = []
        self.acted = []

    def get_name(self):
        return self._name

    def get_role_name(self):
        return self._role

    def get_parent(self):
        return self._parent

    def get_child_count(self):
        return len(self._children)

    def get_child_at_index(self, i):
        return self._children[i]

    def select_child(self, i):
        self.selected.append(i)
        return True

    def do_action(self, i):
        self.acted.append(i)
        return True


class FilesSelectionTests(unittest.TestCase):
    def test_scroll_to_only_cell_selects_via_parent_list(self):
        lst = FakeObj("", "list")
        row = FakeObj("draft.txt. ファイル", "table row",
                      parent=lst)
        cell = FakeObj("draft.txt", "table cell", parent=row)
        lst._children = [row]
        row._children = [cell]
        cand = Candidate(obj=cell, role="table cell", kind="btn",
                         name="draft.txt", n_actions=1,
                         actions=("listitem.scroll-to",))
        _do_action(cand)
        self.assertEqual(lst.selected, [0])
        self.assertEqual(cell.acted, [])


if __name__ == "__main__":
    unittest.main()


class NativeFileFallbackTests(unittest.TestCase):
    def files(self, label):
        return snap("aios-tier1", [
            Node("b1", "btn", "現在のフォルダーメニュー"),
            Node("b2", "btn", label, focused=True),
            Node("b3", "btn", "ホーム"),
        ])

    def test_rename_after_f2_no_dialog_native(self):
        hit = match_rule("Rename draft.txt to final.txt.",
                         self.files("draft.txt. ファイル"),
                         history=["act b2", "key F2"])
        self.assertEqual(
            lines(hit), ["native file-rename:draft.txt=final.txt"])

    def test_trash_after_delete_no_effect_native(self):
        hit = match_rule("Move junk.txt to the trash.",
                         self.files("junk.txt. ファイル"),
                         history=["act b2", "key Delete"])
        self.assertEqual(lines(hit),
                         ["native file-trash:junk.txt"])

    def test_native_file_spec_safety(self):
        from aios.actions import (ActionError, native_argv,
                                  parse)
        self.assertEqual(
            native_argv("file-trash:junk.txt", root="/tmp/x"),
            ["gio", "trash", "--", "/tmp/x/junk.txt"])
        with self.assertRaises(ActionError):
            native_argv("file-trash:junk.txt")
        with self.assertRaises(ActionError):
            parse("native file-trash:../junk.txt @1")
