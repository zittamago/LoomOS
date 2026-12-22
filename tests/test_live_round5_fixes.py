"""Round-5 live fixes (2026-12-16 night).

1. Save-confirm dialog (保存しますか) rule + dialog win-focus
   candidate in live.py; convert keeps target-app dialogs whose
   title does not match the file title.
2. Inter-task cleanup in run_tier1: previous Tier1 apps/dialogs
   closed (TERM -> KILL), snapshot verified target-app only.
3. n_actions=0 act/chk candidates excluded from grammar and the
   actionable set (snapshot keeps them, marked noact).
4. editor-save dirty detection against realistic fixtures:
   trailing-newline readback, renumbered txt id, extra find-bar
   txt / sidebar chk, an intervening 開く act is not a save,
   empty/truncated readback.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))

from aios.actions import Action, ActionError, validate  # noqa: E402
from aios.agent import run_task                       # noqa: E402
from aios.atspi import convert                        # noqa: E402
from aios.compositor import MockCompositor            # noqa: E402
from aios.gbnf import grammar_for                     # noqa: E402
from aios.live import LiveCompositor, flatten_candidates, resolve  # noqa: E402
from aios.model import Node, Snapshot                 # noqa: E402
from aios.rules import match_rule                     # noqa: E402
from aios.serialize import to_lines                   # noqa: E402

SHOW = ["showing", "visible", "enabled", "sensitive"]


class FakeObj:
    def __init__(self, name, actions=("click",), grab=True):
        self.name = name
        self.actions = list(actions)
        self.pressed = []
        self.focused = False
        self.grab = grab

    def get_n_actions(self):
        return len(self.actions)

    def get_action_name(self, i):
        return self.actions[i]

    def do_action(self, i):
        self.pressed.append(self.name)
        return True

    def set_text_contents(self, text):
        return True

    def grab_focus(self):
        self.focused = self.grab
        return self.grab


def raw(role, name="", obj=None, states=SHOW, value=None,
        children=(), n_actions=None):
    d = {"role": role, "name": name, "states": list(states),
         "value": value, "options": [], "children": list(children),
         "obj": obj}
    if n_actions is not None:
        d["n_actions"] = n_actions
        d["actions"] = ["click"] * n_actions
    return d


def dialog_snapshot(with_save=True, focused=False):
    kids = [Node("l1", "lbl", "変更を保存しますか？")]
    if with_save:
        kids.append(Node("b-save", "btn", "保存"))
    kids += [Node("b-discard", "btn", "保存しない"),
             Node("b-cancel", "btn", "キャンセル")]
    return Snapshot(0, (
        Node("w1", "win", "hello.txt", focused=not focused,
             children=(Node("t1", "txt", "", value="hello aios"),)),
        Node("w2", "win", "保存しますか", focused=focused,
             children=tuple(kids)),
    ))


class SaveConfirmRuleTests(unittest.TestCase):
    def test_save_task_presses_exact_save(self):
        hit = match_rule("Write 'hello aios' in the editor and "
                         "save the file.", dialog_snapshot())
        self.assertEqual(hit.rule, "save-confirm-dialog")
        self.assertEqual([a.to_line() for a in hit.actions],
                         ["act b-save @0"])

    def test_dont_save_declines(self):
        hit = match_rule("Close the editor without saving. "
                         "Do not save.", dialog_snapshot(),
                         history=['set t1 "hello aios"'])
        self.assertIsNone(hit)

    def test_dirty_history_close_task_saves(self):
        hit = match_rule("Close the editor.", dialog_snapshot(),
                         history=['set t1 "hello aios"'])
        self.assertEqual(hit.rule, "save-confirm-dialog")

    def test_no_save_button_focuses_dialog_once(self):
        snap = dialog_snapshot(with_save=False)
        hit = match_rule("Save the file.", snap)
        self.assertEqual(hit.rule, "save-confirm-focus")
        self.assertEqual([a.to_line() for a in hit.actions],
                         ["win w2 focus @0"])
        hit2 = match_rule("Save the file.", snap,
                          history=["win w2 focus @0"])
        self.assertIsNone(hit2)

    def test_rule_passes_strong_gate_in_agent(self):
        state = {"saved": False}

        def on_act(comp, node):
            if node.id == "b-save":
                state["saved"] = True

        comp = MockCompositor(
            list(dialog_snapshot().windows), on_act=on_act)
        result = run_task(
            comp, "Save the file.",
            lambda p, g: (_ for _ in ()).throw(
                AssertionError("model must not be called")),
            max_steps=6, batch=True, optimistic=False,
            gate_escape=True, commit_gate_until_progress=True,
            strong_commit_gate=True, commit_family_gate=True,
            commit_rearm=True, fail_containment=True,
            rule_layer=True, verify=lambda snap: state["saved"])
        self.assertTrue(result.done, result.errors)
        self.assertIn("save-confirm-dialog", result.rule_names)


class DialogLiveTests(unittest.TestCase):
    def tree(self, objs):
        return [raw("application", "gnome-text-editor", children=[
            raw("frame", "hello.txt", objs["frame"],
                states=SHOW + ["active"], children=[
                    raw("text", "", objs["text"],
                        states=SHOW + ["editable", "multi line"],
                        value="hello aios")]),
            raw("dialog", "保存しますか", objs["dialog"], children=[
                raw("label", "変更を保存しますか？"),
                raw("push button", "保存", objs["save"]),
                raw("push button", "保存しない", objs["discard"]),
                raw("push button", "キャンセル", objs["cancel"]),
            ]),
        ])]

    def objs(self):
        return {k: FakeObj(k) for k in
                ("frame", "text", "dialog", "save", "discard",
                 "cancel")}

    def test_convert_keeps_target_app_dialog(self):
        snap, stats = convert(
            self.tree(self.objs()),
            app=("gnome-text-editor", "テキストエディター"),
            window_title=("hello.txt",))
        # Post-AK modal scope: usable save dialog scopes the
        # snapshot to the dialog; background frame is inert.
        self.assertEqual(len(snap.windows), 1)
        self.assertEqual(snap.scope, "dialog")
        self.assertEqual(stats.dialog_windows_kept, 1)
        labels = [n.label for n in snap.walk() if n.kind == "btn"]
        self.assertIn("保存", labels)
        hit = match_rule("Save the file.", snap)
        self.assertEqual(hit.rule, "save-confirm-dialog")

    def test_win_focus_falls_back_to_dialog_button(self):
        objs = self.objs()
        objs["dialog"].grab = False      # frame refuses focus
        live = LiveCompositor(
            lambda: self.tree(objs),
            app=("gnome-text-editor",),
            window_title=("hello.txt",))
        snap = live.snapshot()
        dialog = next(w for w in snap.windows
                      if w.label == "保存しますか")
        live.apply(Action("win", snap.rev, target=dialog.id,
                          arg="focus"))
        self.assertTrue(objs["save"].focused)

    def test_resolve_win_by_role_when_label_mismatches(self):
        objs = self.objs()
        tree = self.tree(objs)
        tree[0]["children"][1]["name"] = ""   # unnamed dialog
        cands = flatten_candidates(tree)
        node = Node("w9", "win", "変更を保存しますか？")
        cand = resolve(node, "変更を保存しますか？", cands)
        self.assertEqual(cand.role, "dialog")

    def test_window_info_marks_save_confirm(self):
        live = LiveCompositor(
            lambda: self.tree(self.objs()),
            app=("gnome-text-editor",),
            window_title=("hello.txt",))
        infos = live.window_info()
        self.assertEqual(len(infos), 2)
        dialog = next(i for i in infos if i["dialog"])
        self.assertTrue(dialog["save_confirm"])
        self.assertEqual(live.matching_window_count(), 1)


class NoActionTests(unittest.TestCase):
    def snap(self):
        return Snapshot(0, (Node("w1", "win", "hello.txt",
                                 focused=True, children=(
            Node("b-wrap", "btn", "メインメニュー", n_actions=0),
            Node("c-menu", "chk", "メインメニュー", checked=False,
                 n_actions=1),
            Node("c-dead", "chk", "サイドバー", checked=False,
                 n_actions=0),
            Node("b-open", "btn", "開く", n_actions=1),
            Node("t1", "txt", "", value="", n_actions=0),
        )),))

    def test_grammar_excludes_noact_act_and_chk(self):
        grammar = grammar_for(self.snap(), batch=True)
        self.assertNotIn('"b-wrap"', grammar)
        self.assertNotIn('"c-dead"', grammar)
        self.assertIn('"b-open"', grammar)
        self.assertIn('"c-menu"', grammar)
        # txt set uses EditableText, not actions: still offered.
        self.assertIn('"t1"', grammar)

    def test_snapshot_marks_noact_and_validate_refuses(self):
        snap = self.snap()
        self.assertIn("noact", to_lines(snap))
        with self.assertRaises(ActionError):
            validate(Action("act", 0, target="b-wrap"), snap)
        with self.assertRaises(ActionError):
            validate(Action("chk", 0, target="c-dead", arg="on"),
                     snap)

    def test_convert_propagates_n_actions(self):
        tree = [raw("frame", "hello.txt", states=SHOW + ["active"],
                    children=[
                        raw("push button", "メインメニュー",
                            FakeObj("wrap", actions=()),
                            n_actions=0),
                        raw("toggle button", "メインメニュー",
                            FakeObj("toggle"), n_actions=1),
                    ])]
        snap, stats = convert(tree)
        wrap = next(n for n in snap.walk()
                    if n.kind == "btn")
        self.assertEqual(wrap.n_actions, 0)
        self.assertFalse(wrap.has_actions)
        self.assertEqual(stats.no_action_nodes, 1)
        self.assertNotIn(f'"{wrap.id}"',
                         grammar_for(snap, batch=True))


class EditorDirtyFixtureTests(unittest.TestCase):
    TASK = "Write 'hello aios' in the editor and save the file."

    def editor(self, value="hello aios\n", extra=(), menu_open=False,
               txt_id="t1", win_label="hello.txt", readonly=False):
        kids = [Node("b-open", "btn", "開く"),
                Node("c-menu", "chk", "メインメニュー",
                     checked=menu_open),
                Node(txt_id, "txt", "", value=value,
                     readonly=readonly)]
        kids += list(extra)
        if menu_open:
            kids.append(Node("b-save", "btn", "保存(S)"))
        return Snapshot(0, (Node("w1", "win", win_label,
                                 focused=True,
                                 children=tuple(kids)),))

    def test_trailing_newline_readback_is_dirty(self):
        hit = match_rule(self.TASK, self.editor(),
                         history=['set t1 "hello aios"'])
        self.assertEqual(hit.rule, "editor-save-menu")

    def test_renumbered_txt_id_still_dirty(self):
        hit = match_rule(self.TASK, self.editor(txt_id="t2"),
                         history=['set t1 "hello aios"'])
        self.assertEqual(hit.rule, "editor-save-menu")

    def test_extra_find_bar_and_sidebar_chk(self):
        extra = [Node("t-find", "txt", "検索", value="hello"),
                 Node("c-side", "chk", "サイドバー", checked=True),
                 Node("s-enc", "sel", "文字コード",
                      value="UTF-8", options=("UTF-8", "EUC-JP"))]
        hit = match_rule(self.TASK, self.editor(extra=extra),
                         history=['set t1 "hello aios"'])
        self.assertEqual(hit.rule, "editor-save-menu")

    def test_intervening_open_act_is_not_a_save(self):
        hit = match_rule(
            self.TASK, self.editor(),
            history=['set t1 "hello aios"', "act b-open"])
        self.assertEqual(hit.rule, "editor-save-menu")

    def test_empty_and_truncated_readback(self):
        hit = match_rule(self.TASK, self.editor(value=""),
                         history=['set t1 "hello aios"'])
        self.assertEqual(hit.rule, "editor-save-menu")
        long_value = "x" * 300
        hit = match_rule(
            self.TASK, self.editor(value="x" * 239 + "…"),
            history=[f'set t1 "{long_value}"'])
        self.assertEqual(hit.rule, "editor-save-menu")

    def test_readonly_flag_on_own_set_still_saves(self):
        hit = match_rule(self.TASK,
                         self.editor(readonly=True),
                         history=['set t1 "hello aios"'])
        self.assertEqual(hit.rule, "editor-save-menu")

    def test_menu_open_save_target_after_dirty(self):
        hit = match_rule(
            self.TASK, self.editor(menu_open=True),
            history=['set t1 "hello aios"', "chk c-menu on"])
        self.assertEqual(hit.rule, "editor-save")
        self.assertEqual(hit.actions[0].target, "b-save")

    def test_form_still_not_editor(self):
        # Multi-field form, no menu toggle/filename: a history
        # set must not trigger an early Save.
        snap = Snapshot(0, (Node("w1", "win", "設定", focused=True,
                                 children=(
            Node("t1", "txt", "名前", value="zitta"),
            Node("t2", "txt", "メール", value="a@b.example"),
            Node("s1", "sel", "テーマ", value="dark",
                 options=("light", "dark")),
            Node("b-save", "btn", "保存"),
        )),))
        hit = match_rule("Set name and save.", snap,
                         history=['set t1 "zitta"'])
        self.assertNotEqual(getattr(hit, "rule", None),
                            "editor-save")


class CleanupTests(unittest.TestCase):
    def stub(self, R):
        orig = (R.sh, R.time.sleep)
        cmds = []
        R.sh = lambda cmd: (cmds.append(cmd),
                            type("R", (), {"stdout": ""})())[1]
        R.time.sleep = lambda s: None
        return orig, cmds

    def test_cleanup_term_then_kill_dialog(self):
        import run_tier1 as R
        orig, cmds = self.stub(R)
        states = iter([
            [{"app": "gnome-text-editor", "title": "保存しますか",
              "role": "dialog", "save_confirm": True}],
            [{"app": "gnome-text-editor", "title": "保存しますか",
              "role": "dialog", "save_confirm": True}],
            [],
        ])
        try:
            info = R.cleanup_inter_task(
                window_info=lambda: next(states))
        finally:
            R.sh, R.time.sleep = orig
        self.assertEqual(info["terminated"], ["editor"])
        self.assertEqual(info["killed"], ["editor"])
        self.assertTrue(info["verified_clean"])
        self.assertTrue(any("pkill -TERM" in c for c in cmds))
        self.assertTrue(any("pkill -KILL" in c for c in cmds))

    def test_verify_only_target_app(self):
        import run_tier1 as R
        import tier1_tasks as T
        task = next(t for t in T.TASKS
                    if t.name == "editor-write-hello")
        ok = R.verify_only_target_app(task, [
            {"app": "gnome-text-editor", "title": "hello.txt",
             "matched": True},
            {"app": "gnome-text-editor", "title": "保存しますか",
             "dialog": True, "save_confirm": True},
            {"app": "gnome-terminal", "title": "btop"},
        ])
        self.assertTrue(ok["only_target_app"], ok)
        bad = R.verify_only_target_app(task, [
            {"app": "gnome-text-editor", "title": "hello.txt",
             "matched": True},
            {"app": "gnome-calculator", "title": "電卓"},
        ])
        self.assertFalse(bad["only_target_app"])
        self.assertEqual(len(bad["extra_windows"]), 1)

    def test_run_task_records_cleanup_and_extra_app(self):
        import run_tier1 as R
        import tier1_tasks as T
        task = next(t for t in T.TASKS
                    if t.name == "editor-write-hello")
        orig = (R.sh, R.subprocess.Popen, R.time.sleep)
        cmds = []
        R.sh = lambda cmd: (cmds.append(cmd),
                            type("R", (), {"stdout": ""})())[1]
        R.subprocess.Popen = lambda *a, **k: type(
            "P", (), {"terminate": lambda self: None})()
        R.time.sleep = lambda s: None
        # Previous calculator left open next to the editor.
        tree = [
            raw("application", "gnome-calculator", children=[
                raw("frame", "電卓", FakeObj("電卓"),
                    children=[raw("push button", "+",
                                  FakeObj("+"))])]),
            raw("application", "gnome-text-editor", children=[
                raw("frame", "hello.txt", FakeObj("hello.txt"),
                    states=SHOW + ["active"], children=[
                        raw("toggle button", "メインメニュー",
                            FakeObj("toggle")),
                        raw("text", "", FakeObj("text"),
                            states=SHOW + ["editable",
                                           "multi line"],
                            value="")])]),
        ]
        try:
            out = R.run_task(
                task, dry_run=False,
                model=lambda p, g: 'fail "cannot"',
                live_factory=lambda: LiveCompositor(
                    lambda: tree,
                    app=task.app_patterns,
                    window_title=task.title_patterns))
        finally:
            R.sh, R.subprocess.Popen, R.time.sleep = orig
        self.assertIn("inter_task_cleanup", out)
        cleanup = out["inter_task_cleanup"]
        self.assertIn("calculator",
                      cleanup["before_launch"]["terminated"])
        self.assertIn("editor",
                      cleanup["before_launch"]["terminated"])
        self.assertIn("after_task", cleanup)
        # Fake tree never actually closes: verification must say
        # so instead of claiming only-target.
        self.assertFalse(out["only_target_app"])


if __name__ == "__main__":
    unittest.main()
