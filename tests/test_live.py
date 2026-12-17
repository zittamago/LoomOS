"""Live AT-SPI compositor scaffold: fake objects, no desktop.

Covers the round-3 actuator findings: n_actions>0 candidate
preference (wrapper button vs main-menu toggle), menu two-step
(chk toggle -> 保存(S) appears -> act), calc set-expression
expansion, and the run_tier1 model-mode wiring (llama-server
callable + contained loop over a fake live tree).
"""
import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))

from aios.actions import Action, ActionError
from aios.agent import run_task
from aios.live import (LiveCompositor, calc_expression_actions,
                       calc_tokens, is_calc_expression)
from aios.model import Node, Snapshot

SHOW = ["showing", "visible", "enabled", "sensitive"]


class FakeObj:
    def __init__(self, name, actions=("click",)):
        self.name = name
        self.actions = list(actions)
        self.pressed = []
        self.text = None
        self.focused = False

    def get_n_actions(self):
        return len(self.actions)

    def get_action_name(self, i):
        return self.actions[i]

    def do_action(self, i):
        self.pressed.append(self.actions[i])
        return True

    def set_text_contents(self, text):
        self.text = text
        return True

    def grab_focus(self):
        self.focused = True
        return True


def raw(role, name="", obj=None, states=SHOW, value=None,
        children=(), n_actions=None):
    d = {"role": role, "name": name, "states": list(states),
         "value": value, "options": [], "children": list(children),
         "obj": obj}
    if n_actions is not None:
        d["n_actions"] = n_actions
    return d


def editor_tree(menu_open=False, objs=None):
    objs = objs if objs is not None else {}
    objs.setdefault("toggle", FakeObj("メインメニュー"))
    objs.setdefault("wrapper", FakeObj("メインメニュー", actions=()))
    objs.setdefault("save", FakeObj("保存(S)"))
    objs.setdefault("text", FakeObj("", actions=()))
    children = [
        raw("push button", "開く", FakeObj("開く")),
        # Wrapper with 0 actions next to the real toggle (probe).
        raw("push button", "メインメニュー", objs["wrapper"],
            n_actions=0),
        raw("toggle button", "メインメニュー", objs["toggle"],
            states=SHOW + (["checked"] if menu_open else [])),
        raw("text", "", objs["text"],
            states=SHOW + ["editable", "multi line"],
            value="hello aios"),
    ]
    if menu_open:
        children.append(raw("menu", "", None, children=[
            raw("menu item", "保存(S)", objs["save"])]))
    return [raw("application", "gnome-text-editor", children=[
        raw("frame", "hello.txt", FakeObj("hello.txt"),
            states=SHOW + ["active"], children=children)])], objs


class LiveEditorTests(unittest.TestCase):
    def test_snapshot_prunes_to_editor_nodes(self):
        tree, _ = editor_tree()
        live = LiveCompositor(lambda: tree)
        snap = live.snapshot()
        kinds = [n.kind for n in snap.walk()]
        self.assertIn("txt", kinds)
        self.assertIn("chk", kinds)
        self.assertEqual(live.raw_labels().count("メインメニュー"), 2)

    def test_chk_toggle_prefers_actionable_candidate(self):
        tree, objs = editor_tree()
        live = LiveCompositor(lambda: tree)
        snap = live.snapshot()
        toggle = next(n for n in snap.walk()
                      if n.kind == "chk" and n.label == "メインメニュー")
        live.apply(Action("chk", snap.rev, target=toggle.id, arg="on"))
        self.assertEqual(objs["toggle"].pressed, ["click"])
        self.assertEqual(objs["wrapper"].pressed, [])

    def test_chk_idempotent_noop(self):
        tree, objs = editor_tree(menu_open=True)
        live = LiveCompositor(lambda: tree)
        snap = live.snapshot()
        toggle = next(n for n in snap.walk() if n.kind == "chk")
        self.assertTrue(toggle.checked)
        live.apply(Action("chk", snap.rev, target=toggle.id, arg="on"))
        self.assertEqual(objs["toggle"].pressed, [])

    def test_set_text_and_save_menu_item(self):
        state = {"open": False}
        objs = {}

        def provider():
            tree, _ = editor_tree(menu_open=state["open"], objs=objs)
            return tree

        live = LiveCompositor(provider)
        snap = live.snapshot()
        txt = next(n for n in snap.walk() if n.kind == "txt")
        live.apply(Action("set", snap.rev, target=txt.id,
                          arg="hello aios"))
        self.assertEqual(objs["text"].text, "hello aios")
        # Menu opens (provider now reports it), save appears.
        state["open"] = True
        snap = live.snapshot()
        save = next(n for n in snap.walk() if n.label == "保存(S)")
        live.apply(Action("act", snap.rev, target=save.id))
        self.assertEqual(objs["save"].pressed, ["click"])

    def test_ambiguous_identical_buttons_refuse(self):
        tree = [raw("frame", "W", FakeObj("W"),
                    states=SHOW + ["active"], children=[
                        raw("push button", "OK", FakeObj("a")),
                        raw("push button", "OK", FakeObj("b"))])]
        live = LiveCompositor(lambda: tree)
        snap = live.snapshot()
        ok = next(n for n in snap.walk() if n.label == "OK")
        with self.assertRaises(ActionError):
            live.apply(Action("act", snap.rev, target=ok.id))

    def test_win_close_and_key_unwired(self):
        tree, _ = editor_tree()
        live = LiveCompositor(lambda: tree)
        snap = live.snapshot()
        win = snap.windows[0]
        with self.assertRaises(ActionError):
            live.apply(Action("win", snap.rev, target=win.id,
                              arg="close"))
        with self.assertRaises(ActionError):
            live.apply(Action("key", snap.rev, arg="Escape"))
        live.apply(Action("win", snap.rev, target=win.id,
                          arg="focus"))

    def test_rule_layer_editor_save_e2e_over_live(self):
        # The round-3 failure, fixed deterministically: model sets
        # text, rule layer opens menu and presses 保存(S).
        state = {"open": False, "saved": False}
        objs = {}

        class SaveObj(FakeObj):
            def do_action(self, i):
                state["saved"] = True
                return super().do_action(i)

        class ToggleObj(FakeObj):
            def do_action(self, i):
                state["open"] = True
                return super().do_action(i)

        objs["toggle"] = ToggleObj("メインメニュー")
        objs["save"] = SaveObj("保存(S)")

        def provider():
            tree, _ = editor_tree(menu_open=state["open"], objs=objs)
            return tree

        live = LiveCompositor(provider)
        outputs = iter(['set t1 "hello aios"'])
        result = run_task(
            live, "Write 'hello aios' in the editor and save the file.",
            lambda p, g: next(outputs), max_steps=8,
            batch=True, optimistic=False, gate_escape=True,
            commit_gate_until_progress=True, strong_commit_gate=True,
            commit_family_gate=True, commit_rearm=True,
            fail_containment=True, rule_layer=True,
            verify=lambda snap: state["saved"])
        self.assertTrue(result.done, result.errors)
        self.assertTrue(state["saved"])
        self.assertEqual(result.decodes, 1)
        self.assertIn("editor-save-menu", result.rule_names)
        self.assertIn("editor-save", result.rule_names)


def calc_snapshot(display="0"):
    buttons = [Node(f"b{i}", "btn", label) for i, label in enumerate(
        list("0123456789") + ["+", "÷", "=", "C"])]
    return Snapshot(rev=0, windows=(Node(
        "w1", "win", "電卓", focused=True, children=tuple(
            [Node("t1", "txt", "", value=display, readonly=True)]
            + buttons)),))


class CalcPrimitiveTests(unittest.TestCase):
    def test_expression_detection_and_tokens(self):
        self.assertTrue(is_calc_expression("17+25"))
        self.assertTrue(is_calc_expression("144÷12="))
        self.assertFalse(is_calc_expression("hello"))
        self.assertFalse(is_calc_expression("42"))
        self.assertEqual(calc_tokens("17+25"),
                         ["1", "7", "+", "2", "5", "="])
        self.assertEqual(calc_tokens("144÷12="),
                         ["1", "4", "4", "/", "1", "2", "="])

    def test_expression_actions_clear_stale_display(self):
        snap = calc_snapshot(display="99")
        acts = calc_expression_actions("17+25", snap)
        labels = [snap.find(a.target).label for a in acts]
        self.assertEqual(labels, ["C", "1", "7", "+", "2", "5", "="])
        snap0 = calc_snapshot(display="0")
        labels0 = [snap0.find(a.target).label for a in
                   calc_expression_actions("17+25", snap0)]
        self.assertEqual(labels0, ["1", "7", "+", "2", "5", "="])

    def test_live_set_expression_presses_buttons(self):
        objs = {label: FakeObj(label) for label in
                list("0123456789") + ["+", "÷", "=", "C"]}
        children = [raw("text", "", FakeObj("display"),
                        states=SHOW + ["read only"], value="0")]
        children += [raw("push button", label, objs[label])
                     for label in objs]
        tree = [raw("frame", "電卓", FakeObj("電卓"),
                    states=SHOW + ["active"], children=children)]
        live = LiveCompositor(lambda: tree)
        snap = live.snapshot()
        display = next(n for n in snap.walk() if n.kind == "txt")
        self.assertTrue(display.readonly)
        live.apply(Action("set", snap.rev, target=display.id,
                          arg="17+25"))
        pressed = [label for label, o in objs.items() if o.pressed]
        self.assertEqual(sorted(pressed), sorted("17+25="))
        self.assertEqual(objs["C"].pressed, [])


class Tier1ModelModeTests(unittest.TestCase):
    def test_llama_request_and_content(self):
        import run_tier1 as R
        body = R.llama_request("prompt", "root ::= \"x\"")
        self.assertEqual(body["temperature"], 0.0)
        self.assertTrue(body["cache_prompt"])
        self.assertEqual(body["grammar"], "root ::= \"x\"")
        self.assertNotIn("grammar", R.llama_request("prompt"))
        self.assertEqual(R.llama_content(b'{"content": "done"}'),
                         "done")
        seen = {}

        class Resp:
            def read(self):
                return b'{"content": "act b1"}'

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def opener(req, timeout=None):
            seen["url"] = req.full_url
            seen["body"] = json.loads(req.data)
            return Resp()

        model = R.make_llama_model("http://127.0.0.1:8080/",
                                   opener=opener)
        self.assertEqual(model("p", "g"), "act b1")
        self.assertEqual(seen["url"],
                         "http://127.0.0.1:8080/completion")
        self.assertEqual(seen["body"]["grammar"], "g")

    def test_display_from_snapshot(self):
        import run_tier1 as R
        self.assertEqual(R.display_from_snapshot(calc_snapshot("42")),
                         "42")

    def test_model_mode_over_fake_live(self):
        # Full tier1 wiring without a desktop: fake live factory,
        # scripted model, backend check on the calc display.
        import run_tier1 as R
        import tier1_tasks as T
        task = next(t for t in T.TASKS if t.name == "calc-17-plus-25")
        objs = {label: FakeObj(label) for label in
                list("0123456789") + ["+", "=", "C"]}
        state = {"display": "0", "expr": ""}

        class CalcObj(FakeObj):
            def do_action(self, i):
                state["expr"] += self.name
                if self.name == "=":
                    state["display"] = str(eval(
                        state["expr"].rstrip("=")))  # noqa: S307
                return super().do_action(i)

        objs = {label: CalcObj(label) for label in objs}

        def provider():
            children = [raw("text", "", FakeObj("display"),
                            states=SHOW + ["read only"],
                            value=state["display"])]
            children += [raw("push button", label, objs[label])
                         for label in objs]
            return [raw("frame", "電卓", FakeObj("電卓"),
                        states=SHOW + ["active"], children=children)]

        def exploding(prompt, grammar):
            raise AssertionError("rule layer should do calc")

        # Reset/launch would touch the real desktop; stub them out.
        orig_sh, orig_popen, orig_sleep = R.sh, R.subprocess.Popen, R.time.sleep
        R.sh = lambda cmd: type("R", (), {"stdout": ""})()
        R.subprocess.Popen = lambda *a, **k: type(
            "P", (), {"terminate": lambda self: None})()
        R.time.sleep = lambda s: None
        try:
            out = R.run_task(
                task, dry_run=False, model=exploding,
                live_factory=lambda: LiveCompositor(provider))
        finally:
            R.sh, R.subprocess.Popen, R.time.sleep = \
                orig_sh, orig_popen, orig_sleep
        self.assertTrue(out["ok"], out)
        self.assertEqual(out["tag"], "ok")
        self.assertEqual(out["decodes"], 0)
        self.assertIn("calc-expression", out["rule_names"])
        self.assertTrue(out["target_in_raw"])


if __name__ == "__main__":
    unittest.main()
