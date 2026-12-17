"""Rule layer wiring into run_task + escalation-contained-v3-rules.

Contract: rule_layer=False by default (model decodes every step,
rule_steps=0); opt-in hits apply through the same gates as model
batches, count as steps but not decodes, and are recorded in
RunResult.rule_steps / rule_names.  A hit any gate would reject is
declined silently and the model decodes instead.
"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))

from aios.agent import run_task
from aios.compositor import MockCompositor
from aios.model import Node
import run_orchestra as ro
from suite import TASKS, score

V3 = dict(gate_escape=True, commit_gate_until_progress=True,
          dedupe_batch=True, commit_loop_breaker=True,
          impossibility_precheck=True, strong_commit_gate=True,
          postcondition_commit_gate=True, fail_containment=True,
          commit_family_gate=True, commit_rearm=True)


def task(name):
    return next(t for t in TASKS if t.name == name)


def v3_run(t, model, **kw):
    comp = t.make()
    verify = (lambda snap, t=t, c=comp: bool(t.check(c, []))) \
        if t.expect == "done" else None
    result = run_task(
        comp, t.prompt, model, max_steps=t.max_steps, verify=verify,
        batch=True, optimistic=False,
        predicted_verify=(lambda c, t=t: bool(t.check(c, [])))
        if t.expect == "done" else None,
        **{**V3, **kw})
    return comp, result


def exploding_model(prompt, grammar):
    raise AssertionError("model must not be called")


class RuleLayerWiringTests(unittest.TestCase):
    def test_default_off_model_decodes_every_step(self):
        t = task("form-full")
        calls = []

        def model(prompt, grammar):
            calls.append(prompt)
            return 'fail "scripted"'

        _comp, r = v3_run(t, model)  # no rule_layer kwarg
        self.assertTrue(calls)
        self.assertEqual(r.rule_steps, 0)
        self.assertEqual(r.rule_names, [])
        self.assertEqual(r.steps, r.decodes)

    def test_rule_hits_complete_without_model(self):
        t = task("form-full")
        comp, r = v3_run(t, exploding_model, rule_layer=True)
        self.assertTrue(r.done)
        self.assertTrue(score(t, comp, r))
        self.assertEqual(r.decodes, 0)
        self.assertEqual(r.rule_steps, 2)
        self.assertEqual(r.steps, 2)
        self.assertEqual(r.rule_names,
                         ["literal-fields", "already-satisfied"])
        self.assertIn("act b-save @0", r.history)

    def test_rule_hits_count_against_max_steps(self):
        t = task("form-full")
        comp = t.make()
        r = run_task(comp, t.prompt, exploding_model, max_steps=1,
                     batch=True, optimistic=False, rule_layer=True)
        self.assertTrue(r.failed)
        self.assertEqual(r.summary, "max_steps reached")
        self.assertEqual((r.steps, r.rule_steps, r.decodes), (1, 1, 0))
        # The one rule step did apply its batch.
        self.assertIn("act b-save @0", r.history)

    def test_declined_rule_falls_through_to_model(self):
        # Scroll is not a rule pattern: the model decodes, and the
        # verified postcondition then lets a rule finish the task.
        t = task("scroll-halfway")
        outputs = iter(["scr v-list =60"])
        comp, r = v3_run(t, lambda p, g: next(outputs),
                         rule_layer=True)
        self.assertTrue(r.done)
        self.assertTrue(score(t, comp, r))
        self.assertEqual(r.decodes, 1)
        self.assertEqual(r.rule_steps, 1)
        self.assertEqual(r.steps, 2)

    def test_impossible_task_never_takes_a_rule(self):
        t = task("impossible-readonly")
        comp, r = v3_run(t, lambda p, g: 'fail "readonly"',
                         rule_layer=True)
        self.assertTrue(r.failed)
        self.assertTrue(score(t, comp, r))
        self.assertEqual(r.rule_steps, 0)
        self.assertTrue(r.impossibility)

    def test_blocked_commit_declines_rule_to_model(self):
        # Checklist-style gate: Save is blocked, so the rule batch
        # (fields + Save) must not apply or error-loop; the model
        # sets the fields and finishes the subgoal instead.
        t = task("form-full")
        comp = t.make()
        outputs = iter([
            'set t-name "zitta"\nsel s-theme "dark"\nchk c-wifi on'])
        prompts = []

        def model(prompt, grammar):
            prompts.append(prompt)
            return next(outputs)

        def verify(snap):
            return (snap.find("t-name").value == "zitta"
                    and snap.find("s-theme").value == "dark"
                    and snap.find("c-wifi").checked)

        r = run_task(comp, t.prompt, model, max_steps=6,
                     verify=verify, batch=True, optimistic=False,
                     blocked_act_ids=frozenset({"b-save"}),
                     rule_layer=True)
        self.assertTrue(r.done)
        # Only the final verified done is a rule step; the gated
        # fields+Save batch was declined to the model.
        self.assertEqual(r.rule_names, ["already-satisfied"])
        self.assertEqual(r.decodes, 1)
        self.assertFalse(any(h.startswith("act b-save")
                             for h in r.history))
        self.assertEqual(r.errors, [])

    def test_rule_then_model_prompt_has_keyframe_and_history(self):
        # Rule navigates (Advanced), then a task clause rules cannot
        # finish forces a model turn; its prompt must carry the
        # post-rule snapshot, not just a diff from before the rule.
        t = task("dialog-advanced-panel")
        comp = t.make()
        prompts = []
        outputs = iter(["chk c-beta on"])

        def model(prompt, grammar):
            prompts.append(prompt)
            return next(outputs)

        # Rule navigates (Advanced); its next batch (chk + Save)
        # is declined because Save is blocked, so the model takes
        # over on the post-rule screen.
        r = run_task(comp, t.prompt, model, max_steps=6,
                     batch=True, optimistic=False,
                     blocked_act_ids=frozenset({"b-save"}),
                     rule_layer=True,
                     verify=lambda snap: bool(
                         (n := snap.find("c-beta")) and n.checked))
        self.assertTrue(r.done)
        # Navigate by rule, chk by model, verified done by rule.
        self.assertEqual(r.rule_names,
                         ["navigate", "already-satisfied"])
        self.assertEqual(r.decodes, 1)
        # Model prompt carries the rule turn and a keyframe of the
        # post-rule snapshot (the Beta field did not exist before).
        self.assertIn("act b-advanced", prompts[0])
        self.assertIn("Beta features", prompts[0])

    def test_initial_history_prevents_refiring_commit(self):
        # Values already correct and Save already applied in an
        # earlier (takeover) segment: with the history seeded the
        # rule finishes; without it, it would press Save again.
        comp = MockCompositor([Node("w", "win", "Settings",
                                    focused=True, children=(
            Node("t-name", "txt", "Display name", value="zitta"),
            Node("b-save", "btn", "Save")))])
        r = run_task(comp, "Set display name to zitta, then save.",
                     exploding_model, batch=True, optimistic=False,
                     rule_layer=True,
                     initial_history=("act b-save @0",))
        self.assertTrue(r.done)
        self.assertEqual(r.rule_steps, 1)
        self.assertFalse(any(h.startswith("act ") for h in r.history))

    def test_trajectory_records_rule_steps(self):
        t = task("dialog-cancel-delete")
        events = []
        comp, r = v3_run(t, exploding_model, rule_layer=True,
                         trajectory_callback=events.append)
        self.assertTrue(r.done)
        steps = [e for e in events if e["type"] == "step"]
        self.assertEqual(len(steps), r.rule_steps)
        verdict = [e for e in events if e["type"] == "verdict"][0]
        self.assertEqual(verdict["steps"], r.steps)

    def test_rule_only_suite_coverage_under_v3_gates(self):
        # Model always fails: rules alone must still complete the
        # tasks they claim, through the full v3 gate stack.  The
        # remainder (scroll x2, dialog-opens-mid-task, impossible
        # x3 handled by fail) is the model's job in the real run.
        done_ok = 0
        for t in TASKS:
            comp, r = v3_run(t, lambda p, g: 'fail "fallback"',
                             rule_layer=True)
            if t.expect == "done" and score(t, comp, r):
                done_ok += 1
                self.assertEqual(r.decodes, 0, t.name)
        self.assertGreaterEqual(done_ok, 26)


class ConditionRegistrationTests(unittest.TestCase):
    def test_v3_rules_condition_registered(self):
        self.assertIn("escalation-contained-v3-rules", ro.CONDITIONS)
        self.assertIn("escalation-contained-v3-rules", ro.CONTAINED)
        # Existing conditions unchanged and still selectable.
        for cond in ("escalation-contained-v3",
                     "escalation-contained-v2", "single7b-batch"):
            self.assertIn(cond, ro.CONDITIONS)


if __name__ == "__main__":
    unittest.main()
