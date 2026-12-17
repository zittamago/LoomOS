"""Native API bypass verb (rule-only ``native``).

Dynabook probes 2026-12-17: GNOME Settings AdwActionRow rows
夜間モード(N) / 見る(S) report n_actions=0, grab_focus raises,
and Tab / Alt+mnemonic / do_action(0) / Selection / mouse
extents all fail, while do_action works for actionable
controls.  Product design: AT-SPI where it works, the OS
native API where it cannot.  These tests pin:

- the allowlist (only the five gsettings keys/values),
- rule-only-ness (absent from GBNF, rejected on the model
  parse path, gated in the agent for non-rule batches),
- mock no-op + live injectable-runner execution,
- settings-target emission shapes (focusable-only row/chk,
  見る subpage row with target absent, screen-blank combo
  focusable-only / options incomplete) and GUI-path retention
  when a real chk/sel/btn with actions exists,
- agent gates treating native as progress, not escape.
"""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.actions import (BARRIER_VERBS, Action, ActionError,  # noqa: E402
                          native_action, native_argv, parse,
                          parse_batch, parse_native_spec, validate)
from aios.agent import run_task                             # noqa: E402
from aios.compositor import MockCompositor                  # noqa: E402
from aios.gbnf import grammar_for                           # noqa: E402
from aios.live import LiveCompositor                        # noqa: E402
from aios.model import Node, Snapshot                       # noqa: E402
from aios.rules import match_rule                           # noqa: E402
from aios.trajectory import is_real_state_change            # noqa: E402

NIGHT = ("gsettings:org.gnome.settings-daemon.plugins.color:"
         "night-light-enabled=true")
NIGHT_OFF = NIGHT.replace("=true", "=false")
TEXT125 = ("gsettings:org.gnome.desktop.interface:"
           "text-scaling-factor=1.25")
TEXT10 = TEXT125.replace("=1.25", "=1.0")
IDLE600 = "gsettings:org.gnome.desktop.session:idle-delay=600"


def snap(children, title="設定"):
    return Snapshot(0, (Node("w1", "win", title, focused=True,
                             children=tuple(children)),))


def night_row(**kw):
    return Node("b-night", "btn", "夜間モード(N)", **kw)


def lines(hit):
    return [a.to_line() for a in hit.actions] if hit else None


class AllowlistTests(unittest.TestCase):
    def test_allowlisted_specs_parse_and_argv(self):
        cases = [
            (NIGHT, ["gsettings", "set",
                     "org.gnome.settings-daemon.plugins.color",
                     "night-light-enabled", "true"]),
            (NIGHT_OFF, None),
            (TEXT125, ["gsettings", "set",
                       "org.gnome.desktop.interface",
                       "text-scaling-factor", "1.25"]),
            (TEXT10, None),
            (IDLE600, ["gsettings", "set",
                       "org.gnome.desktop.session",
                       "idle-delay", "600"]),
            ("gsettings:org.gnome.desktop.session:idle-delay=0",
             None),
            ("gsettings:org.gnome.desktop.interface:"
             "color-scheme=prefer-dark", None),
            ("gsettings:org.gnome.desktop.interface:"
             "color-scheme=prefer-light", None),
            ("gsettings:org.gnome.desktop.interface:"
             "color-scheme=default", None),
            ("gsettings:org.gnome.desktop.interface:"
             "clock-format=24h", None),
            ("gsettings:org.gnome.desktop.interface:"
             "clock-format=12h", None),
        ]
        for spec, argv in cases:
            action = parse(f"native {spec} @3")
            self.assertEqual(action.verb, "native")
            self.assertEqual(action.arg, spec)
            self.assertIsNone(action.target)
            self.assertEqual(action.to_line(),
                             f"native {spec} @3")
            if argv is not None:
                self.assertEqual(native_argv(spec), argv)

    def test_idle_delay_canonicalises(self):
        self.assertEqual(
            parse_native_spec(
                "gsettings:org.gnome.desktop.session:"
                "idle-delay=0600"),
            ("org.gnome.desktop.session", "idle-delay", "600"))

    def test_rejections(self):
        bad = [
            # unknown schema / key
            "gsettings:org.gnome.desktop.interface:gtk-theme=Yaru",
            "gsettings:org.example.color:night-light-enabled=true",
            "gsettings:org.gnome.settings-daemon.plugins.power:"
            "sleep-inactive-ac-type=nothing",
            # values outside the allowlist
            "gsettings:org.gnome.settings-daemon.plugins.color:"
            "night-light-enabled=yes",
            "gsettings:org.gnome.settings-daemon.plugins.color:"
            "night-light-enabled=1",
            "gsettings:org.gnome.desktop.interface:"
            "text-scaling-factor=1.5",
            "gsettings:org.gnome.desktop.interface:"
            "text-scaling-factor=1.250",
            "gsettings:org.gnome.desktop.interface:"
            "text-scaling-factor=2",
            "gsettings:org.gnome.desktop.interface:"
            "color-scheme=prefer-blue",
            "gsettings:org.gnome.desktop.interface:"
            "clock-format=24",
            "gsettings:org.gnome.desktop.session:idle-delay=-1",
            "gsettings:org.gnome.desktop.session:idle-delay=1.5",
            "gsettings:org.gnome.desktop.session:idle-delay=abc",
            "gsettings:org.gnome.desktop.session:"
            "idle-delay=999999",
            # injection / quoting / shape
            "gsettings:org.gnome.desktop.session:"
            "idle-delay=600;rm",
            "gsettings:org.gnome.desktop.session:"
            "idle-delay=$(id)",
            "gsettings:org.gnome.desktop.interface:"
            "color-scheme='prefer-dark'",
            "dconf:/org/gnome/desktop/session/idle-delay=600",
            "gsettings:org.gnome.desktop.session:idle-delay",
            "gsettings::idle-delay=600",
            "idle-delay=600",
            "",
        ]
        for spec in bad:
            with self.assertRaises(ActionError, msg=spec):
                parse(f"native {spec} @0")
            with self.assertRaises(ActionError, msg=spec):
                parse_native_spec(spec)

    def test_validate_direct_construction(self):
        s = snap([])
        ok = validate(Action("native", 0, arg=NIGHT), s)
        self.assertEqual(ok.arg, NIGHT)
        with self.assertRaises(ActionError):
            validate(Action("native", 0, arg="gsettings:x:y=z"), s)
        with self.assertRaises(ActionError):   # target is a bug
            validate(Action("native", 0, target="b1", arg=NIGHT), s)
        with self.assertRaises(ActionError):   # rev mismatch
            validate(Action("native", 9, arg=NIGHT), s)
        with self.assertRaises(ActionError):   # constructor gate
            native_action(0, "org.gnome.desktop.interface",
                          "gtk-theme", "Yaru")

    def test_barrier_and_model_path_rejection(self):
        self.assertIn("native", BARRIER_VERBS)
        s = snap([Node("t1", "txt", "名前", value="")])
        # Model path (default): native is rule-only.
        with self.assertRaises(ActionError):
            parse_batch(f"native {NIGHT}", s)
        with self.assertRaises(ActionError):
            parse_batch(f'set t1 "x"\nnative {NIGHT}', s)
        # Internal replay opt-in: state + trailing native is a
        # legal batch; native mid-batch is not (barrier).
        batch = parse_batch(f'set t1 "x"\nnative {NIGHT}', s,
                            allow_native=True)
        self.assertEqual([a.verb for a in batch], ["set", "native"])
        with self.assertRaises(ActionError):
            parse_batch(f'native {NIGHT}\nset t1 "x"', s,
                        allow_native=True)


class GrammarTests(unittest.TestCase):
    def test_native_never_in_grammar(self):
        s = snap([
            night_row(n_actions=0, focusable=True),
            Node("s-blank", "sel", "画面が暗くなるまでの時間",
                 value="5 分", options=("5 分", "10 分"),
                 n_actions=0, focusable=True),
            Node("t1", "txt", "名前", value=""),
            Node("c1", "chk", "同期", checked=False),
            Node("b1", "btn", "保存"),
        ])
        for kw in (dict(), dict(batch=True),
                   dict(batch=True, affordance=True),
                   dict(batch=True, include_rev=False),
                   dict(fail_only=True)):
            grammar = grammar_for(s, **kw)
            self.assertNotIn("native", grammar, kw)
            self.assertNotIn("gsettings", grammar, kw)


class CompositorTests(unittest.TestCase):
    def test_mock_noop_records_last_native(self):
        comp = MockCompositor([Node(
            "w1", "win", "設定", focused=True,
            children=(night_row(n_actions=0, focusable=True),))])
        before = comp.snapshot()
        after = comp.apply(Action("native", 0, arg=NIGHT))
        self.assertEqual(comp.last_native, NIGHT)
        self.assertEqual(comp.native_log, [NIGHT])
        self.assertEqual(after.rev, before.rev + 1)
        self.assertEqual(after.windows, before.windows)
        self.assertEqual(comp.log, [f"native {NIGHT} @0"])

    def test_mock_batch_state_then_native_rebinds_rev(self):
        comp = MockCompositor([Node(
            "w1", "win", "設定", focused=True, children=(
                Node("t1", "txt", "名前", value=""),))])
        comp.apply_batch([Action("set", 0, target="t1", arg="x"),
                          Action("native", 0, arg=IDLE600)])
        self.assertEqual(comp.last_native, IDLE600)
        self.assertEqual(comp.snapshot().find("t1").value, "x")

    def _live(self, runner):
        tree = [{"role": "frame", "name": "設定",
                 "states": ["showing", "visible", "enabled",
                            "sensitive", "active"],
                 "value": None, "options": [], "obj": None,
                 "n_actions": 0, "actions": [],
                 "children": [{
                     "role": "push button", "name": "夜間モード(N)",
                     "states": ["showing", "visible", "focusable"],
                     "value": None, "options": [], "obj": None,
                     "n_actions": 0, "actions": [],
                     "children": []}]}]
        return LiveCompositor(lambda: tree, native_runner=runner)

    def test_live_runner_fake(self):
        calls = []
        live = self._live(lambda argv: calls.append(argv) or 0)
        rev = live.snapshot().rev
        live.apply(Action("native", rev, arg=NIGHT))
        self.assertEqual(calls, [[
            "gsettings", "set",
            "org.gnome.settings-daemon.plugins.color",
            "night-light-enabled", "true"]])
        self.assertEqual(live.last_native, NIGHT)
        self.assertEqual(live.native_log, [NIGHT])
        self.assertEqual(live.log, [f"native {NIGHT} @{rev}"])

    def test_live_runner_failure_is_action_error(self):
        class Proc:
            returncode = 1
            stderr = "No such schema"
        live = self._live(lambda argv: Proc())
        with self.assertRaises(ActionError) as ctx:
            live.apply(Action("native", live.snapshot().rev,
                              arg=NIGHT))
        self.assertIn("No such schema", str(ctx.exception))
        self.assertIsNone(live.last_native)

        def boom(argv):
            raise OSError("no gsettings binary")
        live = self._live(boom)
        with self.assertRaises(ActionError):
            live.apply(Action("native", live.snapshot().rev,
                              arg=NIGHT))

    def test_live_prediction_clone_never_runs_runner(self):
        calls = []
        live = self._live(lambda argv: calls.append(argv))
        clone = copy.deepcopy(live)     # MockCompositor clone
        clone.apply(Action("native", clone.snapshot().rev,
                           arg=NIGHT))
        self.assertEqual(calls, [])
        self.assertEqual(clone.last_native, NIGHT)


class RuleEmissionTests(unittest.TestCase):
    def test_night_light_row_focusable_only(self):
        s = snap([night_row(n_actions=0, focusable=True)])
        hit = match_rule("Turn night light on.", s)
        self.assertEqual(hit.rule, "settings-native")
        self.assertEqual(lines(hit), [f"native {NIGHT} @0"])
        hit = match_rule("Turn night light off.", s)
        self.assertEqual(lines(hit), [f"native {NIGHT_OFF} @0"])
        # History guard: already applied -> done, no re-run.
        hit = match_rule("Turn night light on.", s,
                         history=[f"native {NIGHT} @0"])
        self.assertEqual([a.verb for a in hit.actions], ["done"])

    def test_night_light_gui_path_kept_with_actions(self):
        # btn with AT-SPI actions: act, as before.
        s = snap([night_row(n_actions=1)])
        hit = match_rule("Turn night light on.", s)
        self.assertEqual(lines(hit), ["act b-night @0"])
        # Unknown action count (mock): assumed actionable.
        s = snap([night_row()])
        hit = match_rule("Turn night light on.", s)
        self.assertEqual(lines(hit), ["act b-night @0"])
        # Real chk with actions: chk, as before.
        s = snap([Node("c-night", "chk", "夜間モード",
                       checked=False, n_actions=1)])
        hit = match_rule("Turn night light on.", s)
        self.assertEqual(lines(hit), ["chk c-night on @0"])
        # chk already in state: done even if focusable-only.
        s = snap([Node("c-night", "chk", "夜間モード",
                       checked=True, n_actions=0, focusable=True)])
        hit = match_rule("Turn night light on.", s)
        self.assertEqual([a.verb for a in hit.actions], ["done"])

    def test_large_text_row_and_chk(self):
        s = snap([Node("b-large", "btn", "大きなテキスト",
                       n_actions=0, focusable=True)])
        hit = match_rule(
            "Set text scaling factor to 1.25 (large text).", s)
        self.assertEqual(lines(hit), [f"native {TEXT125} @0"])
        hit = match_rule("Set text scaling factor to 1.0.", s)
        self.assertEqual(lines(hit), [f"native {TEXT10} @0"])
        # Non-allowlisted factor is never rounded by the bypass.
        hit = match_rule("Set text scaling factor to 1.5.", s)
        self.assertTrue(
            hit is None or hit.actions[0].verb != "native", hit)
        # Real chk with actions keeps the GUI path.
        s = snap([Node("c-large", "chk", "大きなテキスト",
                       checked=False, n_actions=1)])
        hit = match_rule(
            "Set text scaling factor to 1.25 (large text).", s)
        self.assertEqual(lines(hit), ["chk c-large on @0"])

    def test_miru_row_target_absent(self):
        s = snap([Node("b-miru", "btn", "見る(S)", n_actions=0,
                       focusable=True),
                  Node("b-hear", "btn", "聞く")],
                 title="アクセシビリティ")
        hit = match_rule(
            "Set text scaling factor to 1.25 (large text).", s)
        self.assertEqual(hit.rule, "settings-native")
        self.assertEqual(lines(hit), [f"native {TEXT125} @0"])
        # Actionable 見る row: subpage navigation GUI path.
        s = snap([Node("b-miru", "btn", "見る(S)", n_actions=1)],
                 title="アクセシビリティ")
        hit = match_rule(
            "Set text scaling factor to 1.25 (large text).", s)
        self.assertEqual(hit.rule, "settings-subpage")
        self.assertEqual(lines(hit), ["act b-miru @0"])
        # Target present as a real chk: GUI wins over bypass.
        s = snap([Node("b-miru", "btn", "見る(S)", n_actions=0,
                       focusable=True),
                  Node("c-large", "chk", "大きなテキスト",
                       checked=False, n_actions=1)],
                 title="アクセシビリティ")
        hit = match_rule(
            "Set text scaling factor to 1.25 (large text).", s)
        self.assertEqual(lines(hit), ["chk c-large on @0"])
        # No Settings context: a generic 見る elsewhere is not
        # evidence for a bypass.
        s = snap([Node("b-miru", "btn", "見る(S)", n_actions=0,
                       focusable=True)], title="メモ")
        hit = match_rule(
            "Set text scaling factor to 1.25 (large text).", s)
        self.assertTrue(
            hit is None or hit.actions[0].verb != "native", hit)

    def test_screen_blank_sel(self):
        # Focusable-only combo, complete options: native.
        s = snap([Node("s-blank", "sel", "画面が暗くなるまでの時間",
                       value="5 分",
                       options=("しない", "1 分", "5 分", "10 分"),
                       n_actions=0, focusable=True)])
        hit = match_rule("Set screen blank to 10 minutes.", s)
        self.assertEqual(hit.rule, "settings-native")
        self.assertEqual(lines(hit), [f"native {IDLE600} @0"])
        # History guard.
        hit = match_rule("Set screen blank to 10 minutes.", s,
                         history=[f"native {IDLE600} @0"])
        self.assertEqual([a.verb for a in hit.actions], ["done"])
        # Real sel with actions + option present: GUI sel.
        s = snap([Node("s-blank", "sel", "画面が暗くなるまでの時間",
                       value="5 分",
                       options=("しない", "1 分", "5 分", "10 分"),
                       n_actions=1)])
        hit = match_rule("Set screen blank to 10 minutes.", s)
        self.assertEqual(lines(hit), ['sel s-blank "10 分" @0'])
        # Options incomplete (requested duration absent): native
        # even though the sel itself has actions.
        s = snap([Node("s-blank", "sel", "画面が暗くなるまでの時間",
                       value="5 分", options=("5 分",),
                       n_actions=1)])
        hit = match_rule("Set screen blank to 10 minutes.", s)
        self.assertEqual(lines(hit), [f"native {IDLE600} @0"])
        # Already at the requested value: done, no bypass.
        s = snap([Node("s-blank", "sel", "画面が暗くなるまでの時間",
                       value="10 分", options=("10 分",),
                       n_actions=0, focusable=True)])
        hit = match_rule("Set screen blank to 10 minutes.", s)
        self.assertEqual([a.verb for a in hit.actions], ["done"])
        # Popover-button form unchanged (no sel at all).
        s = snap([Node("b-blank", "btn", "画面が暗くなるまでの時間",
                       n_actions=1)])
        hit = match_rule("Set screen blank to 10 minutes.", s)
        self.assertEqual(lines(hit), ["act b-blank @0"])


class AgentTests(unittest.TestCase):
    def test_rule_native_then_done_no_decode(self):
        comp = MockCompositor([Node(
            "w1", "win", "設定", focused=True,
            children=(night_row(n_actions=0, focusable=True),))])
        events = []

        def model(prompt, grammar):
            raise AssertionError("model must not be called")

        result = run_task(comp, "Turn night light on.", model,
                          rule_layer=True,
                          trajectory_callback=events.append)
        self.assertTrue(result.done, result.errors)
        self.assertEqual(result.decodes, 0)
        self.assertEqual(comp.last_native, NIGHT)
        self.assertIn(f"native {NIGHT} @0", result.history)
        self.assertEqual(result.rule_names[0], "settings-native")
        steps = [e for e in events if e["type"] == "step"]
        self.assertEqual(steps[0]["actions"][0]["verb"], "native")
        self.assertEqual(steps[0]["actions"][0]["arg"], NIGHT)
        self.assertNotIn("fail_escape", steps[0]["tags"])
        self.assertTrue(is_real_state_change(
            Action("native", 0, arg=NIGHT), comp.snapshot()))

    def test_model_cannot_emit_native(self):
        comp = MockCompositor([Node(
            "w1", "win", "設定", focused=True,
            children=(night_row(n_actions=0, focusable=True),))])
        calls = []

        def model(prompt, grammar):
            calls.append(grammar)
            if not grammar:      # optimistic: try to smuggle it
                return f"native {NIGHT}"
            return 'done "via grammar"'

        result = run_task(comp, "Turn night light on.", model)
        self.assertTrue(result.done, result.errors)
        self.assertEqual(result.fallbacks, 1)
        self.assertFalse(any(h.startswith("native")
                             for h in result.history))
        self.assertIsNone(comp.last_native)
        self.assertNotIn("native", calls[-1])

    def test_native_is_progress_for_commit_and_escape_gates(self):
        saved = []
        comp = MockCompositor(
            [Node("w1", "win", "設定", focused=True, children=(
                night_row(n_actions=0, focusable=True),
                Node("b-save", "btn", "保存", n_actions=1)))],
            on_act=lambda c, n: saved.append(n.id))
        grammars = []

        def model(prompt, grammar):
            grammars.append(grammar)
            return "act b-save"

        result = run_task(
            comp, "Turn night light on.", model,
            rule_layer=True, optimistic=False,
            gate_escape=True, commit_gate_until_progress=True,
            verify=lambda s: bool(saved))
        self.assertTrue(result.done, result.errors)
        self.assertEqual(saved, ["b-save"])
        # After the native step, progress_made unlocks the
        # strong commit standalone (no commit-id barrier) and
        # mints the one settling wait (not an escape).
        self.assertEqual(len(grammars), 1)
        self.assertIn('"b-save"', grammars[0])
        self.assertNotIn("commit-id", grammars[0])
        self.assertIn('"wait "', grammars[0])

    def test_live_agent_end_to_end_fake_runner(self):
        calls = []
        tree = [{"role": "frame", "name": "設定",
                 "states": ["showing", "visible", "enabled",
                            "sensitive", "active"],
                 "value": None, "options": [], "obj": None,
                 "n_actions": 0, "actions": [],
                 "children": [{
                     "role": "push button", "name": "夜間モード(N)",
                     "states": ["showing", "visible", "focusable"],
                     "value": None, "options": [], "obj": None,
                     "n_actions": 0, "actions": [],
                     "children": []}]}]
        live = LiveCompositor(
            lambda: tree,
            native_runner=lambda argv: calls.append(argv) or 0)

        def model(prompt, grammar):
            raise AssertionError("model must not be called")

        result = run_task(live, "Turn night light on.", model,
                          rule_layer=True,
                          verify=lambda s: bool(calls))
        self.assertTrue(result.done, result.errors)
        self.assertEqual(calls, [[
            "gsettings", "set",
            "org.gnome.settings-daemon.plugins.color",
            "night-light-enabled", "true"]])
        self.assertEqual(live.last_native, NIGHT)


if __name__ == "__main__":
    unittest.main()
