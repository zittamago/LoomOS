"""Live key/wait containment + dialog focus + tab-close order.

Round-7 live fixes:
1. key Enter only after act/set/menu-open, same-batch after a
   set/menu-open chk, or in a dialog/name field; wait only once
   after act/key; alternating key/wait arms a breaker excluding
   both from the grammar until real progress.
2. Editor dialog win focus resolves to the dialog (not the
   same-titled frame) and falls back to its affirmative
   control / name field, never キャンセル/保存しない.
3. タブを閉じる without selected state prefers the tab named
   by the focused window title, then focused-window order.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))

from aios.agent import run_task                       # noqa: E402
from aios.compositor import MockCompositor            # noqa: E402
from aios.gbnf import grammar_for                     # noqa: E402
from aios.live import LiveCompositor, flatten_candidates, resolve  # noqa: E402
from aios.model import Node, Snapshot                 # noqa: E402

SHOW = ["showing", "visible", "enabled", "sensitive"]
KW = dict(gate_escape=True, commit_gate_until_progress=True,
          key_wait_containment=True, optimistic=False)


def settings_comp():
    return MockCompositor([Node(
        "w1", "win", "設定", focused=True, children=(
            Node("t-name", "txt", "表示名", value=""),
            Node("c-menu", "chk", "メインメニュー", checked=False),
            Node("b-open", "btn", "開く"),
            Node("b-save", "btn", "保存")))])


def scripted(outputs, grammars=None):
    it = iter(outputs)

    def model(prompt, grammar):
        if grammars is not None:
            grammars.append(grammar)
        return next(it)
    return model


class GrammarKeyTests(unittest.TestCase):
    def snap(self):
        return settings_comp().snapshot()

    def test_enter_requires_state_barrier(self):
        g = grammar_for(self.snap(), batch=True, include_rev=False,
                        enter_requires_state=True)
        self.assertIn("enter-barrier", g)
        self.assertIn('state "\\n" enter-barrier', g)
        root = g.splitlines()[0]
        self.assertNotIn("root ::= enter-barrier", root)
        self.assertNotIn("| enter-barrier |", root)
        # Other keys still decode bare; Enter is not in key-name.
        key_rule = next(line for line in g.splitlines()
                        if line.startswith("key-name"))
        self.assertNotIn('"Enter"', key_rule)
        self.assertIn('"Escape"', key_rule)

    def test_allowed_keys_empty_removes_key(self):
        g = grammar_for(self.snap(), batch=True, include_rev=False,
                        allowed_keys=frozenset(), exclude_wait=True)
        self.assertNotIn('"key "', g)
        self.assertNotIn('"wait "', g)
        self.assertIn('"done " string', g)

    def test_enter_requires_state_single_mode_undecodable(self):
        g = grammar_for(self.snap(), include_rev=False,
                        enter_requires_state=True)
        self.assertNotIn('"Enter"', g)


class KeyWaitRunTests(unittest.TestCase):
    def test_bare_enter_and_wait_gated_then_set_enter(self):
        grammars = []
        comp = settings_comp()
        r = run_task(
            comp, "Set the display name to zitta.",
            scripted(["key Enter", "wait 500",
                      'set t-name "zitta"\nkey Enter',
                      'done "set"'], grammars),
            max_steps=8, max_consecutive_errors=5, **KW)
        self.assertTrue(r.done, r.errors)
        self.assertEqual(
            [h for h in r.history if h.startswith("key")],
            ["key Enter @0"])           # only the set+Enter one
        self.assertFalse(any(h.startswith("wait")
                             for h in r.history))
        self.assertEqual(len(r.errors), 2)
        # First grammar: bare Enter split off, wait excluded.
        self.assertIn("enter-barrier", grammars[0])
        self.assertNotIn('"wait "', grammars[0])
        self.assertGreater(r.key_gate_steps, 0)

    def test_enter_after_act_and_wait_once_after_key(self):
        grammars = []
        comp = settings_comp()
        r = run_task(
            comp, "Open the panel.",
            scripted(["act b-open", "key Enter", "wait 500",
                      "wait 500", 'done "opened"'], grammars),
            max_steps=8, max_consecutive_errors=5, **KW)
        self.assertTrue(r.done, r.errors)
        self.assertEqual(
            [h.split(" @")[0] for h in r.history
             if not h.startswith("done")],
            ["act b-open", "key Enter", "wait 500"])
        # After act, Enter decodes bare (no enter-barrier split);
        # after key, exactly one wait decodes.
        self.assertNotIn("enter-barrier", grammars[1])
        self.assertIn('"wait "', grammars[2])
        self.assertNotIn('"wait "', grammars[3])

    def test_enter_after_menu_open_chk(self):
        comp = settings_comp()
        r = run_task(
            comp, "Open the menu.",
            scripted(["chk c-menu on", "key Enter",
                      'done "menu"']),
            max_steps=6, **KW)
        self.assertTrue(r.done, r.errors)
        self.assertTrue(any(h.startswith("key Enter")
                            for h in r.history))

    def test_enter_in_dialog_and_name_field_first_turn(self):
        dialog = MockCompositor([Node(
            "w1", "win", "新しいフォルダー", focused=True, children=(
                Node("t-name", "txt", "フォルダー名",
                     value="新しいフォルダー"),
                Node("b-create", "btn", "作成")))])
        r = run_task(dialog, "Create the folder.",
                     scripted(["key Enter", 'done "created"']),
                     max_steps=4, **KW)
        self.assertTrue(r.done, r.errors)
        self.assertTrue(any(h.startswith("key Enter") for h in r.history))

        name_only = MockCompositor([Node(
            "w1", "win", "ファイル", focused=True, children=(
                Node("t-name", "txt", "名前", value="reports",
                     focused=True),
                Node("b-open", "btn", "開く")))])
        r = run_task(name_only, "Confirm the name.",
                     scripted(["key Enter", 'done "ok"']),
                     max_steps=4, **KW)
        self.assertTrue(r.done, r.errors)

    def test_wait_not_minted_by_focus_or_set(self):
        comp = MockCompositor([
            Node("w1", "win", "設定", focused=True, children=(
                Node("t-name", "txt", "表示名", value=""),)),
            Node("w2", "win", "ファイル", children=(
                Node("b-open", "btn", "開く"),))])
        r = run_task(
            comp, "Focus files, set the name.",
            scripted(["win w2 focus", "wait 500",
                      'set t-name "zitta"', "wait 500",
                      'done "done"']),
            max_steps=8, max_consecutive_errors=5, **KW)
        self.assertTrue(r.done, r.errors)
        self.assertFalse(any(h.startswith("wait")
                             for h in r.history))
        self.assertEqual(len(r.errors), 2)

    def test_alternating_key_wait_breaker_excludes_both(self):
        grammars = []
        dialog = MockCompositor([Node(
            "w1", "win", "保存しますか", focused=True, children=(
                Node("l1", "lbl", "変更を保存しますか？"),
                Node("b-save", "btn", "保存"),
                Node("b-cancel", "btn", "キャンセル"),
                Node("b-details", "btn", "詳細")))])
        r = run_task(
            dialog, "Save the file.",
            scripted(["key Enter", "wait 500", "key Enter",
                      "key Enter", "wait 500",
                      "act b-details", "wait 500",
                      'done "saved"'], grammars),
            max_steps=10, max_consecutive_errors=5, **KW)
        self.assertTrue(r.done, r.errors)
        self.assertEqual(r.key_wait_breaker_trips, 1)
        self.assertGreater(r.key_wait_breaker_steps, 0)
        # key,wait,key applied; the next key and wait are gated;
        # act progress re-arms one settling wait.
        self.assertEqual(
            [h.split(" @")[0] for h in r.history
             if not h.startswith("done")],
            ["key Enter", "wait 500", "key Enter",
             "act b-details", "wait 500"])
        self.assertEqual(len(r.errors), 2)
        # Grammar while breaker-armed offers neither verb.
        self.assertNotIn('"key "', grammars[3])
        self.assertNotIn('"wait "', grammars[3])
        self.assertNotIn('"key "', grammars[4])
        self.assertIn('"wait "', grammars[6])

    def test_default_off_unchanged(self):
        comp = settings_comp()
        r = run_task(comp, "Press enter and wait.",
                     scripted(["key Enter", "wait 500",
                               'done "ok"']),
                     max_steps=5, optimistic=False)
        self.assertTrue(r.done, r.errors)
        self.assertEqual(r.key_gate_steps, 0)
        self.assertEqual(r.key_wait_breaker_trips, 0)


# ------------------------------------------------------- live dialog

class FakeObj:
    def __init__(self, name, actions=("click",), grab=True):
        self.name = name
        self.actions = list(actions)
        self.focused = False
        self.grab = grab

    def get_n_actions(self):
        return len(self.actions)

    def get_action_name(self, i):
        return self.actions[i]

    def do_action(self, i):
        return True

    def set_text_contents(self, text):
        return True

    def grab_focus(self):
        self.focused = self.grab
        return self.grab


def raw(role, name="", obj=None, states=SHOW, value=None,
        children=()):
    return {"role": role, "name": name, "states": list(states),
            "value": value, "options": [],
            "children": list(children), "obj": obj,
            "n_actions": 1, "actions": ["click"]}


def editor_tree(objs, dialog_name="hello.txt"):
    # GTK order: cancel / discard before save; dialog carries
    # the same title as the editor frame behind it.
    return [raw("application", "gnome-text-editor", children=[
        raw("frame", "hello.txt", objs["frame"],
            states=SHOW + ["active"], children=[
                raw("text", "", objs["text"],
                    states=SHOW + ["editable", "multi line"],
                    value="hello aios")]),
        raw("dialog", dialog_name, objs["dialog"], children=[
            raw("label", "変更を保存しますか？"),
            raw("push button", "キャンセル", objs["cancel"]),
            raw("push button", "保存しない", objs["discard"]),
            raw("push button", "保存", objs["save"]),
        ]),
    ])]


class DialogFocusTests(unittest.TestCase):
    def objs(self):
        return {k: FakeObj(k) for k in
                ("frame", "text", "dialog", "save", "discard",
                 "cancel")}

    def test_resolve_dialog_over_same_titled_frame(self):
        objs = self.objs()
        node = Node("w2", "win", "hello.txt", children=(
            Node("l1", "lbl", "変更を保存しますか？"),
            Node("b-save", "btn", "保存"),
            Node("b-cancel", "btn", "キャンセル")))
        cand = resolve(node, "hello.txt",
                       flatten_candidates(editor_tree(objs)))
        self.assertEqual(cand.role, "dialog")
        self.assertIs(cand.obj, objs["dialog"])

    def test_win_focus_lands_on_save_not_cancel(self):
        objs = self.objs()
        live = LiveCompositor(
            lambda: editor_tree(objs),
            app=("gnome-text-editor",),
            window_title=("hello.txt",))
        snap = live.snapshot()
        dialog = next(w for w in snap.windows
                      if any(n.label == "保存" for n in w.walk()))
        from aios.actions import Action
        live.apply(Action("win", snap.rev, target=dialog.id,
                          arg="focus"))
        self.assertTrue(objs["save"].focused)
        self.assertFalse(objs["cancel"].focused)
        self.assertFalse(objs["discard"].focused)
        self.assertFalse(objs["text"].focused)

    def test_dialog_frame_refusal_falls_back_to_name_field(self):
        objs = {k: FakeObj(k) for k in
                ("frame", "dialog", "name", "cancel", "create")}
        objs["dialog"].grab = False
        objs["name"].actions = []      # txt: n_actions=0
        tree = [raw("application", "nautilus", children=[
            raw("dialog", "新しいフォルダー", objs["dialog"],
                children=[
                    raw("entry", "フォルダー名", objs["name"],
                        states=SHOW + ["editable"],
                        value="新しいフォルダー"),
                    raw("push button", "キャンセル",
                        objs["cancel"]),
                    raw("push button", "作成", objs["create"]),
                ])])]
        live = LiveCompositor(lambda: tree, app=("nautilus",))
        snap = live.snapshot()
        from aios.actions import Action
        live.apply(Action("win", snap.rev,
                          target=snap.windows[0].id, arg="focus"))
        self.assertTrue(objs["name"].focused)
        self.assertFalse(objs["cancel"].focused)


# --------------------------------------------------------- tab close

class TabCloseOrderTests(unittest.TestCase):
    def tree(self, frame_title="b.txt", frame_states=None,
             tab_names=("a.txt", "b.txt")):
        objs = [FakeObj(f"close-{n}") for n in tab_names]
        tabs = [raw("page tab", name, FakeObj(name), children=[
                    raw("label", name),
                    raw("push button", "タブを閉じる", objs[i])])
                for i, name in enumerate(tab_names)]
        tree = [raw("frame", frame_title, FakeObj("frame"),
                    states=frame_states or SHOW + ["active"],
                    children=[raw("page tab list", "",
                                  children=tabs)])]
        return tree, objs

    def test_no_selected_state_title_names_active_tab(self):
        tree, objs = self.tree()
        cand = resolve(Node("b9", "btn", "タブを閉じる"), "b.txt",
                       flatten_candidates(tree))
        self.assertIs(cand.obj, objs[1])

    def test_no_selected_no_title_match_focused_window_order(self):
        tree, objs = self.tree(frame_title="テキストエディター")
        cand = resolve(Node("b9", "btn", "タブを閉じる"),
                       "テキストエディター",
                       flatten_candidates(tree))
        # Deterministic last tab in the focused window instead
        # of an ambiguity refusal.
        self.assertIs(cand.obj, objs[1])

    def test_focused_window_wins_over_later_window(self):
        tree1, objs1 = self.tree(frame_title="a.txt")
        tree2, objs2 = self.tree(
            frame_title="c.txt", frame_states=SHOW,
            tab_names=("c.txt", "d.txt"))
        cand = resolve(Node("b9", "btn", "タブを閉じる"), "",
                       flatten_candidates(tree1 + tree2))
        self.assertIs(cand.obj, objs1[0])


if __name__ == "__main__":
    unittest.main()
