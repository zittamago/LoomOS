"""Modal/dialog scoped observation + readiness/empty separation.

Post-AK (Gemini evaluation): a usable dialog over a background
window scopes the snapshot to the dialog; an empty dialog /
shell-only window / missing window is a readiness state, not
an observed empty UI, and rules wait boundedly for it.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from aios.atspi import convert
from aios.model import Node, Snapshot
from aios.rules import match_rule
from aios.serialize import to_lines

SHOW = ["showing", "visible", "enabled", "sensitive"]


def raw(role, name="", children=(), states=SHOW, **kw):
    d = {"role": role, "name": name, "states": list(states),
         "value": None, "options": [], "children": list(children),
         "n_actions": 1}
    d.update(kw)
    return d


MAIN = raw("frame", "note.txt", [
    raw("push button", "保存"),
    raw("check box", "背景トグル"),
])
DIALOG = raw("dialog", "設定", [
    raw("check box", "行番号を表示(L)"),
    raw("push button", "閉じる"),
])


class ModalScope(unittest.TestCase):
    def test_usable_dialog_scopes_out_background(self):
        snap, stats = convert([MAIN, DIALOG], rev=1,
                              focus_only=False)
        self.assertEqual(snap.scope, "dialog")
        self.assertEqual(snap.readiness, "ready")
        self.assertEqual(len(snap.windows), 1)
        labels = [n.label for n in snap.walk()]
        self.assertIn("行番号を表示(L)", labels)
        self.assertNotIn("背景トグル", labels)
        self.assertEqual(stats.modal_scoped_windows_dropped, 1)
        self.assertIn("!scope: dialog", to_lines(snap))

    def test_prefs_titled_frame_scopes(self):
        prefs = raw("frame", "設定", [
            raw("check box", "行番号を表示(L)")])
        snap, _ = convert([MAIN, prefs], rev=1,
                          focus_only=False)
        self.assertEqual(snap.scope, "dialog")
        self.assertEqual(len(snap.windows), 1)

    def test_sole_dialog_not_scoped_away(self):
        snap, _ = convert([DIALOG], rev=1, focus_only=False)
        self.assertEqual(snap.scope, "all")
        self.assertEqual(snap.readiness, "ready")
        self.assertEqual(len(snap.windows), 1)

    def test_stacked_dialogs_all_kept(self):
        confirm = raw("alert", "確認", [
            raw("push button", "はい")])
        snap, _ = convert([MAIN, DIALOG, confirm], rev=1,
                          focus_only=False)
        self.assertEqual(snap.scope, "dialog")
        self.assertEqual(len(snap.windows), 2)


class Readiness(unittest.TestCase):
    def test_empty_dialog_keeps_background_not_ready(self):
        empty = raw("dialog", "設定", [
            raw("push button", "閉じる")])
        snap, stats = convert([MAIN, empty], rev=1,
                              focus_only=False)
        # Not scoped to the empty dialog (would blind), and
        # not read as a ready empty UI.
        self.assertEqual(snap.scope, "all")
        self.assertEqual(snap.readiness, "dialog-empty")
        self.assertEqual(stats.readiness, "dialog-empty")
        self.assertEqual(len(snap.windows), 2)
        self.assertIn("!readiness: dialog-empty",
                      to_lines(snap))

    def test_shell_only_window(self):
        shell = raw("frame", "ソフトウェア", [
            raw("push button", "閉じる")])
        snap, _ = convert([shell], rev=1, focus_only=False)
        self.assertEqual(snap.readiness, "shell-only")

    def test_no_window(self):
        snap, _ = convert([], rev=1, focus_only=False)
        self.assertEqual(snap.readiness, "no-window")
        self.assertEqual(snap.windows, ())

    def test_ready_target_absent_is_ready(self):
        snap, _ = convert([MAIN], rev=1, focus_only=False)
        self.assertEqual(snap.readiness, "ready")
        self.assertNotIn("!readiness:", to_lines(snap))


class ReadinessRule(unittest.TestCase):
    def _snap(self, readiness):
        return Snapshot(
            rev=1, readiness=readiness,
            windows=(Node("w1", "win", "ソフトウェア",
                          children=(Node("b1", "btn", "閉じる"),)),))

    def test_not_ready_waits_without_prior_action(self):
        hit = match_rule(
            "Turn on download updates in the Software "
            "preferences.", self._snap("shell-only"))
        self.assertIsNotNone(hit)
        self.assertEqual(hit.rule, "empty-snapshot-wait")
        self.assertEqual(hit.actions[0].verb, "wait")

    def test_not_ready_wait_bounded(self):
        hit = match_rule(
            "Turn on download updates in the Software "
            "preferences.", self._snap("shell-only"),
            history=["wait 1500", "wait 1500", "wait 1500"])
        self.assertTrue(
            hit is None or hit.rule != "empty-snapshot-wait")

    def test_ready_shell_keeps_old_behaviour(self):
        # Ready snapshot, nothing tried: no wait rule.
        hit = match_rule(
            "Turn on download updates in the Software "
            "preferences.", self._snap("ready"))
        self.assertTrue(
            hit is None or hit.rule != "empty-snapshot-wait")


if __name__ == "__main__":
    unittest.main()
