"""Tier1 src13 fixes (2026-12-17, from src12 7/14).

1. Dialog candidate resolution: save-dialog 保存(S) and the
   folder-name txt were present in the snapshot but live
   resolution found no candidate.  Causes pinned here: a
   dialog nested inside the frame tree (candidate window =
   dialog title, snapshot window = frame title), label
   adoption convert() performs but flatten_candidates did not
   (sibling label-for フォルダー名 + unnamed entry; button text
   in a nested box), and identical labels where the dialog
   control must outrank the frame control behind the modal.
2. Editor draft/session cleanup in tier1 reset: kill editor,
   clear only draft/session files under its XDG dirs.
3. Files rename/trash deterministic rules: probe-first
   (named file node visible in Files context), select ->
   F2/Delete or visible menu item, trash only under explicit
   naming.  F2 is a rule-only key (validate yes, grammar no).
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))

from aios.actions import Action, ActionError, validate  # noqa: E402
from aios.atspi import convert                        # noqa: E402
from aios.gbnf import grammar_for                     # noqa: E402
from aios.live import (LiveCompositor, flatten_candidates,  # noqa: E402
                       key_events, resolve)
from aios.model import Node, Snapshot                 # noqa: E402
from aios.rules import match_rule                     # noqa: E402
import run_tier1                                      # noqa: E402

SHOW = ["showing", "visible", "enabled", "sensitive"]


class FakeObj:
    def __init__(self, name, actions=("click",)):
        self.name = name
        self.actions = list(actions)
        self.pressed = []
        self.text = None

    def get_n_actions(self):
        return len(self.actions)

    def get_action_name(self, i):
        return self.actions[i]

    def do_action(self, i):
        self.pressed.append(self.name)
        return True

    def set_text_contents(self, text):
        self.text = text
        return True

    def grab_focus(self):
        return True


def raw(role, name="", obj=None, states=SHOW, value=None,
        children=(), n_actions=None):
    d = {"role": role, "name": name, "states": list(states),
         "value": value, "options": [], "children": list(children),
         "obj": obj}
    if n_actions is not None:
        d["n_actions"] = n_actions
        d["actions"] = ["click"] * n_actions
    return d


def lines(hit):
    return [a.to_line().rsplit(" @", 1)[0] for a in hit.actions] \
        if hit else None


# ------------------------------------------------- dialog resolution

def save_dialog_tree(objs):
    """Editor frame with a nested save dialog: unnamed button
    whose 保存(S) text sits in a nested box, name entry labelled
    only by a preceding lbl in a wrapper panel."""
    return [raw("application", "gnome-text-editor", children=[
        raw("frame", "hello.txt",
            states=SHOW + ["active"], children=[
                raw("text", "", value="hello aios",
                    states=SHOW + ["editable", "multi line"]),
                raw("dialog", "名前を付けて保存", children=[
                    raw("panel", "", children=[
                        raw("label", "ファイル名"),
                        raw("entry", "", obj=objs["entry"],
                            value="hello.txt",
                            states=SHOW + ["editable", "focused"]),
                    ]),
                    raw("push button", "", obj=objs["save"],
                        n_actions=1, children=[
                            raw("panel", "", children=[
                                raw("label", "保存(S)")])]),
                    raw("push button", "キャンセル",
                        obj=objs["cancel"], n_actions=1),
                ]),
            ])])]


class DialogCandidateTests(unittest.TestCase):
    def objs(self):
        return {k: FakeObj(k) for k in ("entry", "save", "cancel")}

    def test_snapshot_carries_dialog_labels(self):
        snap, _ = convert(save_dialog_tree(self.objs()))
        labels = {(n.kind, n.label) for n in snap.walk()}
        self.assertIn(("btn", "保存(S)"), labels)
        self.assertIn(("txt", "ファイル名"), labels)

    def test_nested_dialog_save_and_name_txt_resolve(self):
        objs = self.objs()
        live = LiveCompositor(lambda: save_dialog_tree(objs))
        snap = live.snapshot()
        save = next(n for n in snap.walk()
                    if n.label == "保存(S)")
        entry = next(n for n in snap.walk()
                     if n.kind == "txt" and n.label == "ファイル名")
        # Snapshot window is the frame; candidate window chain
        # must still match it via the outermost title.
        live.apply(Action("set", snap.rev, target=entry.id,
                          arg="final.txt"))
        self.assertEqual(objs["entry"].text, "final.txt")
        snap = live.snapshot()
        save = next(n for n in snap.walk()
                    if n.label == "保存(S)")
        live.apply(Action("act", snap.rev, target=save.id))
        self.assertEqual(objs["save"].pressed, ["save"])
        self.assertEqual(objs["cancel"].pressed, [])

    def test_folder_name_txt_sibling_adoption(self):
        objs = {"entry": FakeObj("entry"),
                "create": FakeObj("create")}
        tree = [raw("application", "nautilus", children=[
            raw("frame", "aios-tier1", states=SHOW + ["active"],
                children=[
                    raw("dialog", "新しいフォルダー", children=[
                        raw("panel", "", children=[
                            raw("panel", "", children=[
                                raw("label", "フォルダー名")]),
                            raw("entry", "", obj=objs["entry"],
                                value="",
                                states=SHOW + ["editable",
                                               "focused"]),
                        ]),
                        raw("push button", "作成",
                            obj=objs["create"], n_actions=1),
                    ])])])]
        live = LiveCompositor(lambda: tree)
        snap = live.snapshot()
        txt = next(n for n in snap.walk()
                   if n.kind == "txt" and n.label == "フォルダー名")
        live.apply(Action("set", snap.rev, target=txt.id,
                          arg="reports"))
        self.assertEqual(objs["entry"].text, "reports")

    def test_dialog_control_outranks_frame_twin(self):
        # Identical actionable 保存(S) in the frame menu and in
        # the modal: the dialog one wins, not ambiguity refusal.
        frame_save, dialog_save = FakeObj("frame"), FakeObj("dialog")
        tree = [raw("application", "gnome-text-editor", children=[
            raw("frame", "hello.txt", states=SHOW + ["active"],
                children=[
                    raw("menu item", "保存(S)", obj=frame_save,
                        n_actions=1),
                    raw("dialog", "保存しますか", children=[
                        raw("push button", "保存(S)",
                            obj=dialog_save, n_actions=1),
                        raw("push button", "保存しない",
                            obj=FakeObj("discard"), n_actions=1),
                    ])])])]
        cand = resolve(Node("b1", "btn", "保存(S)"), "hello.txt",
                       flatten_candidates(tree))
        self.assertIs(cand.obj, dialog_save)

    def test_window_mismatch_fallback_unique_label(self):
        save = FakeObj("save")
        tree = [raw("application", "gnome-text-editor", children=[
            raw("dialog", "名前を付けて保存", children=[
                raw("push button", "保存(S)", obj=save,
                    n_actions=1)])])]
        cand = resolve(Node("b1", "btn", "保存(S)"),
                       "hello.txt - テキストエディター",
                       flatten_candidates(tree))
        self.assertIs(cand.obj, save)

    def test_window_mismatch_fallback_still_refuses_tie(self):
        tree = [raw("application", "app", children=[
            raw("frame", "one", children=[
                raw("push button", "保存", obj=FakeObj("a"),
                    n_actions=1),
                raw("push button", "保存", obj=FakeObj("b"),
                    n_actions=1)])])]
        with self.assertRaises(ActionError):
            resolve(Node("b1", "btn", "保存"), "elsewhere",
                    flatten_candidates(tree))

    def test_value_echo_lbl_not_adopted(self):
        # lbl echoing the entry value: convert() keeps the txt
        # unnamed, so the candidate must stay unnamed too.
        tree = [raw("frame", "w", states=SHOW + ["active"],
                    children=[
                        raw("label", "hello.txt"),
                        raw("entry", "", obj=FakeObj("e"),
                            value="hello.txt",
                            states=SHOW + ["editable"])])]
        cands = flatten_candidates(tree)
        entry = next(c for c in cands if c.kind == "txt")
        self.assertEqual(entry.name, "")


# ---------------------------------------------- editor draft cleanup

class EditorStateCleanupTests(unittest.TestCase):
    def make_home(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        data = home / ".local/share/gnome-text-editor"
        config = home / ".config/gnome-text-editor"
        (data / "drafts").mkdir(parents=True)
        config.mkdir(parents=True)
        (data / "drafts" / "draft-1").write_text("x")
        (data / "drafts" / "nested").mkdir()
        (data / "drafts" / "nested" / "deep").write_text("x")
        (data / "session.json").write_text("{}")
        (config / "session").write_text("x")
        (config / "drafts-backup").write_text("x")
        # Untouched: settings and other app state.
        (config / "settings.ini").write_text("x")
        (data / "recent-files").write_text("x")
        return home, data, config

    def test_clears_only_draft_session(self):
        home, data, config = self.make_home()
        report = run_tier1.clear_editor_draft_state(
            home=str(home))
        removed = {os.path.basename(p) for p in report["removed"]}
        self.assertEqual(removed, {"draft-1", "session.json",
                                   "session", "drafts-backup"})
        self.assertTrue((config / "settings.ini").exists())
        self.assertTrue((data / "recent-files").exists())
        # No recursion into subdirectories of a drafts dir.
        self.assertTrue(
            (data / "drafts" / "nested" / "deep").exists())
        self.assertEqual(report["errors"], [])

    def test_symlink_not_followed(self):
        home, data, config = self.make_home()
        outside = home / "outside"
        outside.mkdir()
        (outside / "keep").write_text("x")
        try:
            os.symlink(outside, data / "session-link")
        except OSError:
            self.skipTest("symlinks unavailable")
        report = run_tier1.clear_editor_draft_state(
            home=str(home))
        self.assertTrue((outside / "keep").exists())
        self.assertIn(str(data / "session-link"),
                      report["skipped"])

    def test_reset_kills_before_clearing(self):
        home, data, config = self.make_home()
        order = []

        def killer(signal):
            order.append(("kill", signal,
                          (data / "session.json").exists()))
            return True

        report = run_tier1.reset_editor_state(
            home=str(home), killer=killer,
            sleeper=lambda s: None)
        self.assertEqual([k[1] for k in order], ["TERM", "KILL"])
        self.assertTrue(all(k[2] for k in order))
        self.assertFalse((data / "session.json").exists())
        self.assertEqual(report["killed"], ["TERM", "KILL"])

    def test_xdg_dirs(self):
        dirs = run_tier1.editor_state_dirs(environ={
            "XDG_DATA_HOME": "/x/data",
            "XDG_CONFIG_HOME": "/x/config"})
        self.assertEqual(dirs, [
            "/x/data/gnome-text-editor",
            "/x/config/gnome-text-editor"])


# ------------------------------------------------ files rename/trash

def files_snap(extra=(), title="aios-tier1"):
    kids = [Node("c-folder-menu", "chk", "現在のフォルダーメニュー",
                 checked=False),
            Node("b-home", "btn", "ホーム")]
    kids += list(extra)
    return Snapshot(0, (Node("w1", "win", title, focused=True,
                             children=tuple(kids)),))


class FilesRenameTests(unittest.TestCase):
    TASK = "Rename draft.txt to final.txt."

    def test_select_then_f2_then_dialog(self):
        snap = files_snap([Node("b-draft", "btn",
                                "draft.txt. ファイル")])
        hit = match_rule(self.TASK, snap)
        self.assertEqual(hit.rule, "files-rename")
        self.assertEqual(lines(hit), ["act b-draft"])
        # Selected (focused row): F2, once.
        snap = files_snap([Node("b-draft", "btn",
                                "draft.txt. ファイル",
                                focused=True)])
        self.assertEqual(lines(match_rule(self.TASK, snap)),
                         ["key F2"])
        # F2, no dialog: native file rename (src15).
        self.assertEqual(
            lines(match_rule(self.TASK, snap,
                             history=["key F2"])),
            ["native file-rename:draft.txt=final.txt"])
        # Rename dialog: set + confirm in one batch.
        snap = Snapshot(0, (Node(
            "w1", "win", "名前を変更", focused=True, children=(
                Node("t-name", "txt", "名前", value="draft.txt"),
                Node("b-ok", "btn", "名前を変更"),
                Node("b-cancel", "btn", "キャンセル"))),))
        hit = match_rule(self.TASK, snap, history=["key F2"])
        self.assertEqual(lines(hit),
                         ['set t-name "final.txt"', "act b-ok"])
        # Done: new present, old gone, step in history.
        snap = files_snap([Node("b-final", "btn",
                                "final.txt. ファイル")])
        hit = match_rule(self.TASK, snap, history=["key F2"])
        self.assertEqual(hit.actions[-1].verb, "done")

    def test_menu_item_when_visible_and_selected(self):
        snap = files_snap([
            Node("b-draft", "btn", "draft.txt. ファイル",
                 focused=True),
            Node("b-rename", "btn", "名前を変更(R)")])
        self.assertEqual(lines(match_rule(self.TASK, snap)),
                         ["act b-rename"])

    def test_no_file_node_no_rule(self):
        self.assertIsNone(match_rule(self.TASK, files_snap()))
        # Editor tab with the same label is not Files proof.
        snap = Snapshot(0, (Node(
            "w1", "win", "draft.txt", focused=True, children=(
                Node("b-tab", "btn", "draft.txt", focused=True),
                Node("t-buf", "txt", "", value="x"))),))
        self.assertIsNone(match_rule(self.TASK, snap))

    def test_ja_and_negation(self):
        snap = files_snap([Node("b-draft", "btn",
                                "draft.txt. ファイル",
                                focused=True)])
        self.assertEqual(lines(match_rule(
            "draft.txt を final.txt に名前を変更して", snap)),
            ["key F2"])
        self.assertIsNone(match_rule(
            "Do not rename draft.txt to final.txt.", snap))


class FilesTrashTests(unittest.TestCase):
    TASK = "Move junk.txt to the trash."

    def test_select_then_delete_then_done(self):
        snap = files_snap([Node("b-junk", "btn",
                                "junk.txt. ファイル")])
        hit = match_rule(self.TASK, snap)
        self.assertEqual(hit.rule, "files-trash")
        self.assertEqual(lines(hit), ["act b-junk"])
        snap = files_snap([Node("b-junk", "btn",
                                "junk.txt. ファイル",
                                focused=True)])
        self.assertEqual(lines(match_rule(self.TASK, snap)),
                         ["key Delete"])
        self.assertEqual(
            lines(match_rule(self.TASK, snap,
                             history=["key Delete"])),
            ["native file-trash:junk.txt"])
        hit = match_rule(self.TASK, files_snap(),
                         history=["key Delete"])
        self.assertEqual(hit.actions[-1].verb, "done")
        # Bare select-act + row absent (opened in editor):
        # not done without Files context.
        snap = Snapshot(0, (Node(
            "w1", "win", "junk.txt", focused=True, children=(
                Node("t-buf", "txt", "", value="junk"),)),))
        self.assertIsNone(match_rule(self.TASK, snap,
                                     history=["act b-junk"]))

    def test_menu_item_destructive_explicit_only(self):
        snap = files_snap([
            Node("b-junk", "btn", "junk.txt. ファイル",
                 focused=True),
            Node("b-trash", "btn", "ゴミ箱へ移動",
                 destructive=True)])
        self.assertEqual(lines(match_rule(self.TASK, snap)),
                         ["act b-trash"])
        # No explicit file/verb naming: never fires.
        self.assertIsNone(match_rule("Clean up this folder.",
                                     snap))
        self.assertIsNone(match_rule(
            "Do not move junk.txt to the trash.", snap))
        self.assertIsNone(match_rule(
            "junk.txt をゴミ箱に入れないで", snap))

    def test_confirm_dialog_after_delete(self):
        snap = Snapshot(0, (
            Node("w1", "win", "aios-tier1", focused=False,
                 children=(Node("b-junk", "btn",
                                "junk.txt. ファイル"),)),
            Node("w2", "win", "確認", focused=True, children=(
                Node("l-q", "lbl", "ゴミ箱へ移動しますか"),
                Node("b-trash", "btn", "ゴミ箱へ移動",
                     destructive=True),
                Node("b-cancel", "btn", "キャンセル")))))
        hit = match_rule(self.TASK, snap, history=["key Delete"])
        self.assertEqual(lines(hit), ["act b-trash"])


class F2KeyTests(unittest.TestCase):
    def test_f2_rule_only(self):
        snap = files_snap()
        action = validate(Action("key", 0, arg="F2"), snap)
        self.assertEqual(action.arg, "F2")
        self.assertEqual(key_events("F2"), [(0xFFBF, "", "both")])
        self.assertNotIn('"F2"', grammar_for(snap))


if __name__ == "__main__":
    unittest.main()
