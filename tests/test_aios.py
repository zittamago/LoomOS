import unittest

from aios import (ActionError, MockCompositor, Node, Snapshot, StaleRevError,
                  grammar_for, parse, parse_and_validate, run_task,
                  to_lines, token_ratio)
from aios.agent import SYSTEM_PROMPT
from aios.demo import build_settings, scripted_policy


def sample_snapshot(rev=3):
    win = Node("w1", "win", "Settings", focused=True, children=(
        Node("b1", "btn", "Save"),
        Node("b2", "btn", "Delete", enabled=False),
        Node("t1", "txt", "Name", value="zitta"),
        Node("s1", "sel", "Theme", value="dark", options=("light", "dark")),
        Node("c1", "chk", "Wi-Fi", checked=True),
        Node("v1", "scr", "List", scroll=0, scroll_max=100),
        Node("l1", "lbl", "Ready"),
    ))
    return Snapshot(rev=rev, windows=(win,))


class TestLineFormat(unittest.TestCase):
    def test_rev_header(self):
        self.assertTrue(to_lines(sample_snapshot()).startswith("@rev 3\n"))

    def test_node_lines(self):
        text = to_lines(sample_snapshot())
        self.assertIn('win w1 "Settings" focus', text)
        self.assertIn('  btn b1 "Save"', text)
        self.assertIn('  btn b2 "Delete" disabled', text)
        self.assertIn('  txt t1 "Name" ="zitta"', text)
        self.assertIn('  sel s1 "Theme" ="dark" ["light","dark"]', text)
        self.assertIn('  chk c1 "Wi-Fi" on', text)
        self.assertIn('  scr v1 "List" 0/100', text)

    def test_token_ratio_beats_json(self):
        self.assertLess(token_ratio(sample_snapshot()), 0.6)


class TestParse(unittest.TestCase):
    def test_parse_all_verbs(self):
        self.assertEqual(parse("act b1 @3").target, "b1")
        self.assertEqual(parse('set t1 "hello world" @3').arg, "hello world")
        self.assertEqual(parse('sel s1 "dark" @3').arg, "dark")
        self.assertEqual(parse("scr v1 +10 @3").amount, 10)
        self.assertEqual(parse("scr v1 -5 @3").amount, -5)
        abs_scr = parse("scr v1 =50 @3")
        self.assertTrue(abs_scr.absolute)
        self.assertEqual(abs_scr.amount, 50)
        self.assertEqual(parse("win w1 focus @3").arg, "focus")
        self.assertEqual(parse("wait 500 @3").amount, 500)
        self.assertEqual(parse('done "ok" @3').arg, "ok")

    def test_rev_required(self):
        with self.assertRaises(ActionError):
            parse("act b1")

    def test_garbage_rejected(self):
        with self.assertRaises(ActionError):
            parse("click b1 @3")
        with self.assertRaises(ActionError):
            parse("act @3")

    def test_round_trip(self):
        for line in ('act b1 @3', 'set t1 "a b" @3', 'sel s1 "dark" @3',
                     "scr v1 +10 @3", "scr v1 =50 @3", "win w1 close @3",
                     "wait 500 @3", 'done "ok" @3'):
            self.assertEqual(parse(line).to_line(), line)


class TestValidate(unittest.TestCase):
    def setUp(self):
        self.snap = sample_snapshot()

    def test_valid_actions_pass(self):
        for line in ("act b1 @3", "chk c1 off @3", 'set t1 "x" @3',
                     'sel s1 "light" @3', "scr v1 +1 @3", "win w1 close @3",
                     "wait 100 @3", 'done "ok" @3'):
            parse_and_validate(line, self.snap)

    def test_unknown_id(self):
        with self.assertRaises(ActionError):
            parse_and_validate("act nope @3", self.snap)

    def test_disabled_node(self):
        with self.assertRaises(ActionError):
            parse_and_validate("act b2 @3", self.snap)

    def test_kind_mismatch(self):
        for line in ("act t1 @3", "act l1 @3", 'set b1 "x" @3',
                     "sel t1 dark @3", "scr b1 +1 @3", "win b1 focus @3"):
            with self.assertRaises(ActionError, msg=line):
                parse_and_validate(line, self.snap)

    def test_bad_option(self):
        with self.assertRaises(ActionError):
            parse_and_validate('sel s1 "blue" @3', self.snap)

    def test_wait_range(self):
        with self.assertRaises(ActionError):
            parse_and_validate("wait 99999 @3", self.snap)


class TestGrammar(unittest.TestCase):
    def setUp(self):
        self.grammar = grammar_for(sample_snapshot(rev=7))

    def test_rev_baked_in(self):
        self.assertIn('" @7"', self.grammar)

    def test_only_valid_ids(self):
        self.assertIn('"b1"', self.grammar)
        self.assertIn('"c1"', self.grammar)       # chk-id
        self.assertNotIn('"b2"', self.grammar)    # disabled excluded
        self.assertNotIn('"l1"', self.grammar)    # label not actionable

    def test_sel_options_enumerated(self):
        self.assertIn('sel-0 ::=', self.grammar)

    def test_no_grammar_branch_without_nodes(self):
        empty = grammar_for(Snapshot(rev=0, windows=()))
        self.assertNotIn("act-id", empty)
        self.assertIn('"wait "', empty)
        self.assertIn('"done "', empty)


class TestCompositor(unittest.TestCase):
    def setUp(self):
        self.comp = MockCompositor(list(sample_snapshot(rev=0).windows))

    def apply(self, line):
        return self.comp.apply(parse(line))

    def test_rev_bumps_on_mutation(self):
        snap = self.apply('set t1 "raito" @0')
        self.assertEqual(snap.rev, 1)
        self.assertEqual(snap.find("t1").value, "raito")

    def test_stale_rev_rejected(self):
        self.apply('set t1 "raito" @0')
        with self.assertRaises(StaleRevError):
            self.apply("act b1 @0")

    def test_external_mutation_invalidates_plan(self):
        self.comp.mutate(lambda wins: wins)
        with self.assertRaises(StaleRevError):
            self.apply("act b1 @0")

    def test_chk_idempotent(self):
        snap = self.apply("chk c1 on @0")   # already on: stays on
        self.assertTrue(snap.find("c1").checked)
        snap = self.apply("chk c1 off @1")
        self.assertFalse(snap.find("c1").checked)

    def test_sel_and_scr_clamp(self):
        self.assertEqual(self.apply('sel s1 "light" @0').find("s1").value,
                         "light")
        self.assertEqual(self.apply("scr v1 +999 @1").find("v1").scroll, 100)
        self.assertEqual(self.apply("scr v1 -999 @2").find("v1").scroll, 0)
        self.assertEqual(self.apply("scr v1 =42 @3").find("v1").scroll, 42)

    def test_win_close(self):
        snap = self.apply("win w1 close @0")
        self.assertEqual(snap.windows, ())

    def test_done_is_terminal_without_rev_bump(self):
        snap = self.apply('done "ok" @0')
        self.assertEqual(snap.rev, 0)
        self.assertEqual(self.comp.done_summary, "ok")


class TestAgentLoop(unittest.TestCase):
    def test_scripted_task_completes(self):
        comp = build_settings()
        result = run_task(comp, "settings task", scripted_policy)
        self.assertTrue(result.done)
        self.assertEqual(result.errors, [])
        self.assertEqual(comp.saved,
                         {"name": "zitta", "theme": "dark", "wifi": True})

    def test_bad_model_output_is_recorded_not_fatal(self):
        # v3: invalid optimistic output is recovered by the GBNF
        # fallback decode in the same turn (counted as a fallback,
        # not an error); the task still completes.
        comp = build_settings()
        outputs = iter(["act nope @0", 'done "gave up" @0'])
        result = run_task(comp, "t", lambda p, g: next(outputs))
        self.assertTrue(result.done)
        self.assertEqual(result.errors, [])
        self.assertEqual(result.fallbacks, 1)
        self.assertEqual(result.grammar_decodes, 1)


class TestV2(unittest.TestCase):
    def test_bad_escape_is_action_error(self):
        with self.assertRaises(ActionError):
            parse(r'set t1 "\a" @0')

    def test_duplicate_id_rejected(self):
        with self.assertRaises(ValueError):
            Snapshot(rev=0, windows=(Node("w1", "win", "W", children=(
                Node("b1", "btn", "A"), Node("b1", "btn", "B"))),))

    def test_bad_id_rejected(self):
        with self.assertRaises(ValueError):
            Node("1btn", "btn", "A")

    def test_rev_mismatch_invalid(self):
        with self.assertRaises(ActionError):
            parse_and_validate("act b1 @99", sample_snapshot(rev=3))

    def test_rev_may_be_omitted_and_bound(self):
        a = parse_and_validate("act b1", sample_snapshot(rev=3))
        self.assertEqual(a.rev, 3)

    def test_space_option(self):
        snap = Snapshot(rev=0, windows=(Node("w1", "win", "W", children=(
            Node("s_1", "sel", "Mode", value="Light Mode",
                 options=("Light Mode", "Dark Mode")),)),))
        a = parse_and_validate('sel s_1 "Dark Mode" @0', snap)
        self.assertEqual(a.arg, "Dark Mode")
        self.assertIn('["Light Mode","Dark Mode"]', to_lines(snap))
        self.assertIn("sel-0 ::=", grammar_for(snap))  # no _ in rule name

    def test_ancestor_disabled(self):
        snap = Snapshot(rev=0, windows=(Node("w1", "win", "W", children=(
            Node("g1", "grp", "G", enabled=False, children=(
                Node("b1", "btn", "Edit"),)),)),))
        with self.assertRaises(ActionError):
            parse_and_validate("act b1 @0", snap)
        self.assertNotIn('"b1"', grammar_for(snap))

    def test_secret_masked_and_destructive_gated(self):
        win = Node("w1", "win", "W", children=(
            Node("t1", "txt", "Password", value="hunter2", secret=True),
            Node("b1", "btn", "Delete", destructive=True)))
        snap = Snapshot(rev=0, windows=(win,))
        self.assertNotIn("hunter2", to_lines(snap))
        self.assertIn('"***"', to_lines(snap))
        with self.assertRaises(ActionError):
            parse_and_validate("act b1 @0", snap)
        parse_and_validate("act b1 @0", snap, allow_destructive=True)
        self.assertNotIn('"b1"', grammar_for(snap))

    def test_fail_and_key(self):
        snap = sample_snapshot(rev=0)
        comp = MockCompositor(list(snap.windows))
        result = run_task(comp, "t", lambda p, g: 'fail "disabled" @0')
        self.assertTrue(result.failed)
        self.assertFalse(result.done)
        parse_and_validate("key Enter @0", snap)
        with self.assertRaises(ActionError):
            parse_and_validate("key F13 @0", snap)

    def test_error_feedback_and_recovery(self):
        comp = build_settings()
        prompts = []
        outputs = iter(["act nope @0", 'done "ok" @0'])
        def model(prompt, grammar):
            prompts.append(prompt)
            return next(outputs)
        result = run_task(comp, "t", model)
        self.assertTrue(result.done)
        self.assertIn("unknown node id", prompts[1])

    def test_done_verifier(self):
        comp = build_settings()
        outputs = iter(['done "lying" @0', 'fail "not done" @0'])
        result = run_task(comp, "t", lambda p, g: next(outputs),
                          verify=lambda snap: False)
        self.assertTrue(result.failed)
        self.assertEqual(len(result.errors), 1)

    def test_loop_breaker(self):
        comp = build_settings()
        result = run_task(comp, "t", lambda p, g: f"wait 1 @{comp.rev}")
        self.assertTrue(result.failed)
        self.assertIn("loop breaker", result.summary)

    def test_demo_repeatable(self):
        for _ in range(2):
            comp = build_settings()
            result = run_task(comp, "settings", scripted_policy)
            self.assertTrue(result.done)
            self.assertEqual(comp.saved.get("name"), "zitta")


class TestFingerprintRebase(unittest.TestCase):
    """Gemini-authored tests (2026-12-15), integrated verbatim in spirit."""
    def _comp(self):
        w1 = Node("w1", "win", "Settings", focused=True, children=(
            Node("g1", "grp", "Form", children=(
                Node("b1", "btn", "Save"),
                Node("t1", "txt", "Name", value="zitta"),
                Node("t-pw", "txt", "Password", value="hunter2", secret=True),
            )),
            Node("l-clock", "lbl", "12:00"),
        ))
        w2 = Node("w2", "win", "Status", children=(
            Node("l-note", "lbl", "Idle"),))
        return MockCompositor([w1, w2])

    def _mutate_label(self, comp, node_id, label):
        comp.mutate(lambda wins: tuple(
            w.map(lambda n: Node(n.id, n.kind, label,
                                 children=n.children)
                  if n.id == node_id else n) for w in wins))

    def test_rebase_unrelated_changes(self):
        comp = self._comp()
        action = parse_and_validate("act b1 @0", comp.snapshot())
        self._mutate_label(comp, "l-note", "New mail")
        self._mutate_label(comp, "l-clock", "12:01")
        snap = comp.apply(action)
        self.assertEqual(comp.rebased_count, 1)
        self.assertEqual(comp.log[-1], "act b1 @2")
        self.assertEqual(snap.rev, 3)

    def test_rebase_rejected_target_changed(self):
        comp = self._comp()
        action = parse_and_validate("act b1 @0", comp.snapshot())
        self._mutate_label(comp, "b1", "Delete")
        with self.assertRaises(StaleRevError) as cm:
            comp.apply(action)
        self.assertIn("label", str(cm.exception))

    def test_rebase_rejected_target_gone(self):
        comp = self._comp()
        action = parse_and_validate("act b1 @0", comp.snapshot())
        comp.mutate(lambda wins: tuple(
            w.map(lambda n: Node(n.id, n.kind, n.label, children=tuple(
                c for c in n.children if c.id != "b1"))
                if n.id == "g1" else n) for w in wins))
        with self.assertRaises(StaleRevError) as cm:
            comp.apply(action)
        self.assertIn("disappeared", str(cm.exception))

    def test_rebase_rejected_ancestor_disabled(self):
        comp = self._comp()
        action = parse_and_validate("act b1 @0", comp.snapshot())
        comp.mutate(lambda wins: tuple(
            w.map(lambda n: Node(n.id, n.kind, n.label, enabled=False,
                                 children=n.children)
                  if n.id == "g1" else n) for w in wins))
        with self.assertRaises(StaleRevError) as cm:
            comp.apply(action)
        self.assertIn("disabled", str(cm.exception))

    def test_secret_change_rejected_without_leak(self):
        comp = self._comp()
        action = parse_and_validate('set t-pw "newpass" @0', comp.snapshot())
        comp.mutate(lambda wins: tuple(
            w.map(lambda n: Node(n.id, n.kind, n.label,
                                 value="topsecret99", secret=True)
                  if n.id == "t-pw" else n) for w in wins))
        with self.assertRaises(StaleRevError) as cm:
            comp.apply(action)
        self.assertNotIn("hunter2", str(cm.exception))
        self.assertNotIn("topsecret99", str(cm.exception))

    def test_agent_survives_clock_ticks(self):
        comp = build_settings()
        comp.mutate(lambda wins: wins + (
            Node("w-clock", "win", "Clock", children=(
                Node("l-time", "lbl", "12:00:00"),)),))
        tick = 0
        def policy(prompt, grammar):
            nonlocal tick
            out = scripted_policy(prompt, grammar)
            if not out.startswith("done "):
                tick += 1
                self._mutate_label(comp, "l-time", f"12:00:{tick:02d}")
            return out
        result = run_task(comp, "settings task", policy)
        self.assertTrue(result.done)
        self.assertEqual(result.errors, [])
        self.assertGreaterEqual(comp.rebased_count, 4)

class TestDiffSnapshot(unittest.TestCase):
    def test_diff_only_changed(self):
        from aios.serialize import to_diff_lines
        kids=tuple(Node(f"b{i}","btn",f"Button {i}") for i in range(60))
        a=Snapshot(0,(Node("w","win","Big",focused=True,children=kids),))
        kids2=kids[:58]+(Node("b58","btn","Renamed"),Node("b-new","btn","New"))
        b=Snapshot(1,(Node("w","win","Big",focused=True,children=kids2),))
        diff=to_diff_lines(a,b)
        self.assertIn('~ btn b58 "Renamed"',diff)
        self.assertIn('+ btn b-new "New"',diff)
        self.assertIn("- b59",diff)
        self.assertNotIn("Button 0",diff)
        self.assertLess(len(diff),len(to_lines(a))//4)

class TestBatch(unittest.TestCase):
    def test_batch_settings_one_decode(self):
        from aios.actions import parse_batch
        comp=build_settings()
        batch=parse_batch('set t-name "zitta"\nsel s-theme "dark"\n'
                          'chk c-wifi on\nact b-save', comp.snapshot())
        comp.apply_batch(batch)
        self.assertEqual(comp.saved,{"name":"zitta","theme":"dark","wifi":True})
    def test_barrier_must_be_last(self):
        from aios.actions import parse_batch
        comp=build_settings()
        with self.assertRaises(ActionError):
            parse_batch('act b-save\nset t-name "x"', comp.snapshot())
    def test_duplicate_target_rejected(self):
        from aios.actions import parse_batch
        comp=build_settings()
        with self.assertRaises(ActionError):
            parse_batch('set t-name "a"\nset t-name "b"', comp.snapshot())


class TestLatencyLoopV3(unittest.TestCase):
    """Append-only prompt + batching + optimistic decode in the loop."""

    def test_batch_and_append_only_one_decode(self):
        comp = build_settings()
        prompts = []
        def model(prompt, grammar):
            prompts.append(prompt)
            return scripted_policy(prompt, grammar)
        result = run_task(comp, "settings task", model)
        self.assertTrue(result.done)
        self.assertEqual(comp.saved,
                         {"name": "zitta", "theme": "dark", "wifi": True})
        # set+sel+chk+act in one decode, then done: 2 decodes total,
        # no grammar needed (optimistic hits), 5 actions applied.
        self.assertEqual(result.decodes, 2)
        self.assertEqual(result.grammar_decodes, 0)
        self.assertEqual(result.optimistic_hits, 2)
        self.assertEqual(result.actions_applied, 5)
        self.assertEqual(result.batch_sizes, [4, 1])
        # Append-only: each prompt extends the previous one, so a KV
        # prefix cache only prefills the delta.
        self.assertTrue(prompts[1].startswith(prompts[0]))
        self.assertLess(result.new_chars, result.prompt_chars)

    def test_optimistic_fallback_uses_batch_grammar_without_rev(self):
        comp = build_settings()
        grammars = []
        outputs = iter(["act nope", 'done "ok"'])
        def model(prompt, grammar):
            grammars.append(grammar)
            return next(outputs)
        result = run_task(comp, "t", model)
        self.assertTrue(result.done)
        self.assertEqual(grammars[0], "")          # optimistic: no GBNF
        self.assertIn("state ::=", grammars[1])    # batch grammar
        self.assertIn("barrier ::=", grammars[1])
        self.assertNotIn("@0", grammars[1])        # rev bound by runtime

    def test_done_verified_after_batch_body(self):
        comp = build_settings()
        outputs = iter(['set t-name "zitta"\ndone "early"',
                        'fail "not verified"'])
        result = run_task(comp, "t", lambda p, g: next(outputs),
                          verify=lambda snap: False)
        self.assertTrue(result.failed)
        # Body was applied and recorded before done was rejected.
        self.assertEqual(comp.snapshot().find("t-name").value, "zitta")
        self.assertIn('set t-name "zitta" @0', result.history)
        self.assertEqual(len(result.errors), 1)

    def test_transcript_compaction_keyframe(self):
        comp = build_settings()
        outputs = iter(["wait 1", "key Tab"] * 4)
        result = run_task(comp, "t", lambda p, g: next(outputs),
                          max_steps=6, compact_chars=900)
        self.assertGreaterEqual(result.compactions, 1)

    def test_batch_grammar_single_action_compat(self):
        snap = build_settings().snapshot()
        g = grammar_for(snap)
        self.assertIn('"act " act-id" @0"', g)
        g2 = grammar_for(snap, batch=True, include_rev=False)
        self.assertIn('state "\\n" barrier', g2)
        self.assertNotIn("@0", g2)

    def test_commit_gate_grammar_excludes_save(self):
        snap = build_settings().snapshot()
        g = grammar_for(snap, batch=True, include_rev=False,
                        exclude_act_ids=frozenset({"b-save"}))
        self.assertNotIn('"b-save"', g)
        # b-delete is disabled+destructive, so no act is decodable
        # at all in this subgoal; state/done/fail remain.
        self.assertNotIn("act-id", g)
        self.assertIn('"done " string', g)

    def test_commit_gate_blocks_early_save_keeps_state(self):
        # Observed fullex failure: set+Save (or Save alone) before
        # the other changes.  Gate keeps the state action, rejects
        # the commit, and never calls the Save handler.
        comp = build_settings()
        outputs = iter(['set t-name "zitta"\nact b-save',
                        'done "name set"'])
        result = run_task(comp, "set name, do not save yet",
                          lambda p, g: next(outputs),
                          blocked_act_ids=frozenset({"b-save"}))
        self.assertTrue(result.done)
        self.assertEqual(comp.snapshot().find("t-name").value, "zitta")
        self.assertEqual(comp.saved, {})  # Save handler never ran
        self.assertTrue(any("gated" in e for e in result.errors))
        self.assertNotIn("act b-save @0", result.history)

    def test_done_gate_grammar_and_focused_window(self):
        snap = build_settings().snapshot()
        g = grammar_for(snap, batch=True, include_rev=False,
                        exclude_done=True)
        self.assertNotIn('"done " string', g)
        self.assertIn('"fail " string', g)  # honest exit stays open
        # w-settings is already focused: refocus is a no-op loop
        # (dialog-cancel), so only close is decodable for it.
        self.assertNotIn('"focus"', g)
        self.assertIn('" close"', g)

    def test_adaptive_done_gate_breaks_done_repeat(self):
        # 7820 gate-verify failure: theme unset, model repeats done
        # until the error budget kills the subgoal.  After the first
        # rejection done must leave the grammar; a grammar-obeying
        # model then has to act, and done returns once verify holds.
        comp = build_settings()
        grammars = []
        def model(prompt, grammar):
            grammars.append(grammar)
            if '"done " string' not in grammar:
                return 'sel s-theme "dark"'
            if comp.snapshot().find("s-theme").value == "dark":
                return 'done "theme set"'
            return 'done "premature"'
        result = run_task(
            comp, 'Set theme to dark. Do not save yet.', model,
            optimistic=False,
            verify=lambda snap: snap.find("s-theme").value == "dark")
        self.assertTrue(result.done, result.errors)
        self.assertEqual(result.done_gate_steps, 1)
        self.assertEqual(len(result.errors), 1)  # only the first done
        # A/B switch: gate off reproduces the repeat-until-death loop.
        comp2 = build_settings()
        result2 = run_task(
            comp2, 'Set theme to dark. Do not save yet.',
            lambda p, g: 'done "premature"', optimistic=False,
            adaptive_done_gate=False,
            verify=lambda snap: snap.find("s-theme").value == "dark")
        self.assertTrue(result2.failed)
        self.assertIn("too many consecutive errors", result2.summary)

    def test_system_prompt_has_complete_batch_example(self):
        # The worked example must show the batch as consecutive lines
        # (not slash-joined prose) with the barrier button last, plus
        # the rule that Save/Apply never precedes the changes.
        self.assertIn(
            'set t-user "ana"\nsel s-lang "ja"\nchk c-sync on\n'
            'act b-apply', SYSTEM_PROMPT)
        self.assertIn("never press it before making those changes",
                      SYSTEM_PROMPT)


if __name__ == "__main__":
    unittest.main()


class OrchestraTests(unittest.TestCase):
    def test_parse_plan_and_gate_execution(self):
        from aios.orchestra import parse_plan, run_orchestra
        plan = parse_plan('```json {"subgoals":[{"task":"Set name","gate":["b-save"]},{"task":"Save"}]} ```')
        self.assertEqual(len(plan), 2)
        self.assertEqual(plan[0].gate, frozenset({"b-save"}))

        def planner(prompt, grammar):
            return ('{"subgoals":['
                    '{"task":"Set display name to zitta. Do not save yet.","gate":["b-save"]},'
                    '{"task":"Set theme to dark. Do not save yet.","gate":["b-save"]},'
                    '{"task":"Turn Wi-Fi on. Do not save yet.","gate":["b-save"]},'
                    '{"task":"Press Save, then finish.","gate":[]}]}')
        comp = build_settings()
        # Adversarial operator: tries Save first in every subgoal.
        script = iter(["act b-save", 'set t-name "zitta"', 'done "ok"',
                       "act b-save", 'sel s-theme "dark"', 'done "ok"',
                       "act b-save", "chk c-wifi on", 'done "ok"',
                       "act b-save", 'done "ok"'])
        def operator(prompt, grammar):
            return next(script)
        def verify(snap):
            n, t, w = snap.find("t-name"), snap.find("s-theme"), snap.find("c-wifi")
            return bool(n and n.value == "zitta" and t and t.value == "dark"
                        and w and w.checked)
        r = run_orchestra(comp, "settings", planner, operator, verify=verify)
        self.assertTrue(r.done, r.errors)
        self.assertEqual(r.planner_calls, 1)
        self.assertEqual(len(r.subgoals), 4)

    def test_planner_parse_failure_falls_back(self):
        from aios.orchestra import run_orchestra
        comp = build_settings()
        r = run_orchestra(comp, "x", lambda p, g: "no json",
                          lambda p, g: "fail \"no\"")
        self.assertTrue(r.failed)
        self.assertEqual(len(r.subgoals), 1)


class AtspiPruningTest(unittest.TestCase):
    def test_focus_only_fold_labels_short_ids(self):
        from aios.atspi import convert
        from aios.serialize import to_lines
        raw = [
            {"role": "frame", "name": "GNOME Shell", "states": ["showing"],
             "children": [{"role": "push button", "name": "Activities",
                           "states": ["showing", "enabled"], "children": []}]},
            {"role": "frame", "name": "設定",
             "states": ["showing", "active"],
             "children": [
                 {"role": "push button", "name": "Wi-Fi",
                  "states": ["showing", "enabled"],
                  "children": [{"role": "label", "name": "Wi-Fi",
                                "states": ["showing"], "children": []}]},
                 {"role": "text", "name": "", "states": ["showing"],
                  "value": "", "children": []},
             ]},
        ]
        snap, stats = convert(raw)
        lines = to_lines(snap)
        self.assertEqual(len(snap.windows), 1)
        self.assertIn('btn b1 "Wi-Fi"', lines)
        self.assertNotIn("Activities", lines)
        self.assertEqual(lines.count("Wi-Fi"), 1)
