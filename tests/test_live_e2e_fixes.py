"""Live E2E failure fixes (2026-12-16 evening).

1. AT-SPI exceptions -> ActionError, agent error injection,
   tier1 tag L4 (not model-unavailable).
2. Ambiguous candidates prefer focused / most-recent window;
   duplicate app windows closed before the task (terminate +
   verified count); convert drops duplicate windows (calc
   kept=74 was two calculator instances).
3. Calc rule not firing on a real calculator: normalize_label
   strips / - . ( ) to "", so ÷/−/. matched the parenthesis
   buttons, looked ambiguous, and the rule declined.  Fixture
   mimics the real snapshot (labels +, ÷, digits, display txt,
   parenthesis buttons).
"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))

from aios.actions import Action, ActionError          # noqa: E402
from aios.agent import run_task                       # noqa: E402
from aios.atspi import convert                        # noqa: E402
from aios.live import LiveCompositor, calc_button_node  # noqa: E402
from aios.rules import match_rule                     # noqa: E402

SHOW = ["showing", "visible", "enabled", "sensitive"]
CALC_LABELS = ["メインメニュー", "C", "(", ")", "%", "÷",
               "7", "8", "9", "×", "4", "5", "6", "−",
               "1", "2", "3", "+", "±", "0", ".", "="]


class FakeObj:
    def __init__(self, name, fail=False):
        self.name = name
        self.fail = fail
        self.pressed = []
        self.text = None

    def get_n_actions(self):
        return 1

    def get_action_name(self, i):
        return "click"

    def do_action(self, i):
        if self.fail:
            raise RuntimeError("AT-SPI object vanished")
        self.pressed.append(self.name)
        return True

    def set_text_contents(self, text):
        if self.fail:
            raise RuntimeError("EditableText gone")
        self.text = text
        return True

    def grab_focus(self):
        return True


def raw(role, name="", obj=None, states=SHOW, value=None,
        children=()):
    return {"role": role, "name": name, "states": list(states),
            "value": value, "options": [], "children": list(children),
            "obj": obj, "n_actions": 1, "actions": ["click"]}


def calc_tree(active=False, display="0", objs=None):
    objs = objs if objs is not None else {}
    children = [raw("text", "", FakeObj("display"),
                    states=SHOW + ["read only"], value=display)]
    for label in CALC_LABELS:
        objs.setdefault(label, FakeObj(label))
        children.append(raw("push button", label, objs[label]))
    return raw("application", "gnome-calculator", children=[
        raw("frame", "電卓",
            states=SHOW + (["active"] if active else []),
            children=children)])


class CalcRuleRealFixtureTests(unittest.TestCase):
    def snap(self, trees):
        snapshot, stats = convert(
            trees, app=("gnome-calculator", "電卓"),
            window_title=("電卓",))
        return snapshot, stats

    def test_divide_and_minus_and_point_fire(self):
        snapshot, stats = self.snap([calc_tree(active=True)])
        self.assertEqual(len(snapshot.windows), 1)
        for task, first in (("Calculate 17 + 25.", "1"),
                            ("Calculate 144 divided by 12.", "1"),
                            ("Calculate 9 - 4.", "9"),
                            ("Calculate 1.5 + 2.5.", "1")):
            hit = match_rule(task, snapshot)
            self.assertIsNotNone(hit, task)
            self.assertEqual(hit.rule, "calc-expression")
            node = snapshot.find(hit.actions[0].target)
            self.assertEqual(node.label, first, task)

    def test_full_divide_sequence_walks_history(self):
        snapshot, _ = self.snap([calc_tree(active=True)])
        history = []
        labels = []
        for _ in range(10):
            hit = match_rule("Calculate 144 divided by 12.",
                             snapshot, history=history)
            self.assertIsNotNone(hit)
            action = hit.actions[0]
            if action.verb in ("done", "wait"):
                break  # display fixture static: wait, not done
            labels.append(snapshot.find(action.target).label)
            history.append(action.to_line())
        self.assertEqual(labels, ["1", "4", "4", "÷", "1", "2", "="])

    def test_calc_button_node_symbol_not_paren(self):
        snapshot, _ = self.snap([calc_tree(active=True)])
        self.assertEqual(calc_button_node("/", snapshot).label, "÷")
        self.assertEqual(calc_button_node("-", snapshot).label, "−")
        self.assertEqual(calc_button_node(".", snapshot).label, ".")

    def test_duplicate_calc_windows_convert_keeps_one(self):
        # kept=74 live: two instances both matched the filter.
        snapshot, stats = self.snap([calc_tree(), calc_tree()])
        self.assertEqual(len(snapshot.windows), 1)
        self.assertEqual(stats.duplicate_windows_dropped, 1)
        self.assertLess(stats.kept_nodes, 40)
        hit = match_rule("Calculate 144 divided by 12.", snapshot)
        self.assertIsNotNone(hit)

    def test_duplicate_calc_focused_window_kept(self):
        snapshot, _ = self.snap([calc_tree(active=True),
                                 calc_tree()])
        self.assertEqual(len(snapshot.windows), 1)
        self.assertTrue(snapshot.windows[0].focused)

    def test_calc_rule_prefers_focused_of_two_windows(self):
        # Snapshot from a source that did not dedupe: rule must
        # still fire, on the focused window's buttons.
        from aios.model import Node, Snapshot
        def win(wid, focused, base):
            kids = [Node(f"t{base}", "txt", "", value="0",
                         readonly=True)]
            kids += [Node(f"b{base + i}", "btn", label)
                     for i, label in enumerate(CALC_LABELS)]
            return Node(wid, "win", "電卓", focused=focused,
                        children=tuple(kids))
        snapshot = Snapshot(0, (win("w1", False, 0),
                                win("w2", True, 100)))
        self.assertEqual(len(snapshot.windows), 2)
        hit = match_rule("Calculate 17 + 25.", snapshot)
        self.assertIsNotNone(hit)
        focused = next(w for w in snapshot.windows if w.focused)
        self.assertIsNotNone(focused.find(hit.actions[0].target))


class AmbiguousCandidateTests(unittest.TestCase):
    def two_windows(self, first_active, second_active):
        objs = {"a": FakeObj("a"), "b": FakeObj("b")}
        tree = [
            raw("frame", "電卓",
                states=SHOW + (["active"] if first_active else []),
                children=[raw("push button", "+", objs["a"])]),
            raw("frame", "電卓",
                states=SHOW + (["active"] if second_active else []),
                children=[raw("push button", "+", objs["b"])]),
        ]
        return tree, objs

    def press_plus(self, tree):
        live = LiveCompositor(lambda: tree)
        snap = live.snapshot()
        plus = next(n for n in snap.walk() if n.label == "+")
        live.apply(Action("act", snap.rev, target=plus.id))
        return live

    def test_focused_window_candidate_wins(self):
        tree, objs = self.two_windows(True, False)
        # convert dedupes identical windows keeping focused; the
        # surviving + must resolve to the focused window's obj.
        self.press_plus(tree)
        self.assertEqual(objs["a"].pressed, ["a"])
        self.assertEqual(objs["b"].pressed, [])

    def test_most_recent_window_candidate_wins(self):
        tree, objs = self.two_windows(False, False)
        self.press_plus(tree)
        self.assertEqual(objs["b"].pressed, ["b"])
        self.assertEqual(objs["a"].pressed, [])

    def test_same_window_ambiguity_still_refuses(self):
        tree = [raw("frame", "W", states=SHOW + ["active"],
                    children=[raw("push button", "OK", FakeObj("a")),
                              raw("push button", "OK", FakeObj("b"))])]
        live = LiveCompositor(lambda: tree)
        snap = live.snapshot()
        ok = next(n for n in snap.walk() if n.label == "OK")
        with self.assertRaises(ActionError):
            live.apply(Action("act", snap.rev, target=ok.id))

    def test_matching_window_count_sees_duplicates(self):
        live = LiveCompositor(
            lambda: [calc_tree(), calc_tree()],
            app=("gnome-calculator",), window_title=("電卓",))
        self.assertEqual(live.matching_window_count(), 2)
        self.assertEqual(len(live.snapshot().windows), 1)


class AtspiExceptionTests(unittest.TestCase):
    def test_do_action_exception_becomes_action_error(self):
        tree = [raw("frame", "W", states=SHOW + ["active"],
                    children=[raw("push button", "OK",
                                  FakeObj("OK", fail=True))])]
        live = LiveCompositor(lambda: tree)
        snap = live.snapshot()
        ok = next(n for n in snap.walk() if n.label == "OK")
        with self.assertRaises(ActionError) as ctx:
            live.apply(Action("act", snap.rev, target=ok.id))
        self.assertIn("AT-SPI", str(ctx.exception))
        self.assertIn("vanished", str(ctx.exception))

    def test_set_text_exception_becomes_action_error(self):
        tree = [raw("frame", "W", states=SHOW + ["active"],
                    children=[raw("entry", "名前",
                                  FakeObj("名前", fail=True),
                                  states=SHOW + ["editable"],
                                  value="")])]
        live = LiveCompositor(lambda: tree)
        snap = live.snapshot()
        txt = next(n for n in snap.walk() if n.kind == "txt")
        with self.assertRaises(ActionError):
            live.apply(Action("set", snap.rev, target=txt.id,
                              arg="zitta"))

    def test_provider_exception_becomes_action_error(self):
        def provider():
            raise RuntimeError("bus disconnected")
        live = LiveCompositor(provider)
        with self.assertRaises(ActionError) as ctx:
            live.snapshot()
        self.assertIn("bus disconnected", str(ctx.exception))

    def test_agent_injects_live_error_and_recovers(self):
        # First act raises AT-SPI; error is fed back, model
        # retries, second attempt lands.  No exception escapes.
        state = {"fail": True, "pressed": False}

        class Flaky(FakeObj):
            def do_action(self, i):
                if state["fail"]:
                    state["fail"] = False
                    raise RuntimeError("object vanished")
                state["pressed"] = True
                return True

        tree = [raw("frame", "W", states=SHOW + ["active"],
                    children=[raw("push button", "OK", Flaky("OK"))])]
        live = LiveCompositor(lambda: tree)
        snap = live.snapshot()
        ok_id = next(n for n in snap.walk() if n.label == "OK").id
        outputs = iter([f"act {ok_id}", f"act {ok_id}",
                        'done "pressed"'])
        prompts = []

        def model(prompt, grammar):
            prompts.append(prompt)
            return next(outputs)

        result = run_task(live, "Press OK.", model, max_steps=6,
                          batch=True, optimistic=False)
        self.assertTrue(result.done, result.errors)
        self.assertTrue(state["pressed"])
        self.assertTrue(any("AT-SPI" in e for e in result.errors))
        self.assertTrue(any("AT-SPI" in p for p in prompts))

    def test_agent_snapshot_failure_retries_then_fails_clean(self):
        def provider():
            raise RuntimeError("bus disconnected")
        live = LiveCompositor(provider)
        result = run_task(
            live, "Press OK.",
            lambda p, g: (_ for _ in ()).throw(
                AssertionError("model must not be called")),
            max_steps=6, batch=True, optimistic=False,
            impossibility_precheck=True)
        self.assertTrue(result.failed)
        self.assertIn("consecutive errors", result.summary)
        self.assertTrue(any("AT-SPI" in e for e in result.errors))


class Tier1DuplicateAndTagTests(unittest.TestCase):
    def stub_runner(self, R):
        orig = (R.sh, R.subprocess.Popen, R.time.sleep)
        cmds = []
        R.sh = lambda cmd: (cmds.append(cmd),
                            type("R", (), {"stdout": ""})())[1]
        R.subprocess.Popen = lambda *a, **k: type(
            "P", (), {"terminate": lambda self: None})()
        R.time.sleep = lambda s: None
        return orig, cmds

    def restore(self, R, orig):
        R.sh, R.subprocess.Popen, R.time.sleep = orig

    def test_close_duplicates_terminates_and_verifies(self):
        import run_tier1 as R
        import tier1_tasks as T
        task = next(t for t in T.TASKS
                    if t.name == "calc-17-plus-25")
        orig, cmds = self.stub_runner(R)
        counts = iter([2, 1, 0])
        try:
            info = R.close_duplicate_app_windows(
                task, window_counter=lambda: next(counts))
        finally:
            self.restore(R, orig)
        self.assertEqual(info["before"], 2)
        self.assertEqual(info["after"], 0)
        self.assertTrue(info["terminated"])
        self.assertTrue(any("pkill" in c
                            and "gnome-calculator" in c
                            for c in cmds))

    def test_close_duplicates_noop_when_zero(self):
        import run_tier1 as R
        import tier1_tasks as T
        task = next(t for t in T.TASKS
                    if t.name == "calc-17-plus-25")
        orig, cmds = self.stub_runner(R)
        try:
            info = R.close_duplicate_app_windows(
                task, window_counter=lambda: 0)
        finally:
            self.restore(R, orig)
        self.assertFalse(info["terminated"])
        self.assertFalse(any("pkill" in c for c in cmds))

    def test_live_failure_tagged_l4_not_model_unavailable(self):
        import run_tier1 as R
        import tier1_tasks as T
        task = next(t for t in T.TASKS
                    if t.name == "calc-17-plus-25")
        objs = {label: FakeObj(label, fail=True)
                for label in CALC_LABELS}
        tree = [calc_tree(active=True, objs=objs)]
        orig, _cmds = self.stub_runner(R)
        try:
            out = R.run_task(
                task, dry_run=False,
                model=lambda p, g: 'fail "cannot"',
                live_factory=lambda: LiveCompositor(
                    lambda: tree,
                    app=task.app_patterns,
                    window_title=task.title_patterns))
        finally:
            self.restore(R, orig)
        self.assertFalse(out["ok"], out)
        self.assertEqual(out["tag"], "L4-execution", out)
        self.assertIn("duplicate_windows", out)


if __name__ == "__main__":
    unittest.main()
