"""FAILURE-V2 fixes 1-4 (escalation-contained-v3)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from aios.agent import run_task
from aios.commit import commit_family, commit_family_ids
from aios.gbnf import grammar_for
from suite import TASKS, score
from test_suite import ORACLE

V3 = dict(gate_escape=True, commit_gate_until_progress=True,
          dedupe_batch=True, commit_loop_breaker=True,
          impossibility_precheck=True, strong_commit_gate=True,
          postcondition_commit_gate=True, fail_containment=True,
          commit_family_gate=True, commit_rearm=True)


def scripted(outputs):
    it = iter(outputs)
    grammars = []
    def model(prompt, grammar):
        grammars.append(grammar)
        return next(it)
    model.grammars = grammars
    return model


def task(name):
    return next(t for t in TASKS if t.name == name)


def run(t, outputs, max_steps=12):
    comp = t.make()
    verify = (lambda snap: bool(t.check(comp, []))) \
        if t.expect == "done" else None
    predicted = (lambda c: bool(t.check(c, []))) \
        if t.expect == "done" else None
    model = scripted(outputs)
    r = run_task(comp, t.prompt, model, max_steps=max_steps,
                 verify=verify, predicted_verify=predicted, **V3)
    return comp, r, model


class V3Tests(unittest.TestCase):
    def test_oracle_all_suite_passes_v3(self):
        for t in TASKS:
            comp, r, _ = run(t, ORACLE[t.name], max_steps=t.max_steps)
            self.assertTrue(score(t, comp, r),
                            f"{t.name}: done={r.done} failed={r.failed} "
                            f"hist={r.history} err={r.errors}")

    def test_wrong_field_dummy_does_not_unlock(self):
        # form-turn-off: name+theme real changes, wifi untouched.
        t = task("form-turn-off")
        comp, r, _ = run(t, [
            'set t-name "My Settings"\nsel s-theme "light"\nact b-save',
            'chk c-wifi off\nact b-save',
            'done "saved"'])
        self.assertTrue(r.done, r.errors)
        self.assertEqual(
            sum(h.startswith("act b-save") for h in r.history), 1)
        self.assertTrue(score(t, comp, r))

    def test_first_fail_rejected_then_honest_fail_after_progress(self):
        t = task("form-apply-label")
        comp, r, model = run(t, [
            'fail "b-apply not ready"',
            'sel s-lang "ja"\nchk c-sync on\nact b-apply',
            'done "applied"'])
        self.assertTrue(r.done, r.errors)
        self.assertEqual(r.fail_rejections, 1)
        # Grammar right after rejection excludes fail.
        self.assertNotIn('"fail " string', model.grammars[1])
        self.assertTrue(score(t, comp, r))

    def test_commit_family_grouping(self):
        self.assertEqual(commit_family("Save"), "save")
        self.assertEqual(commit_family("Save a copy"), "save")
        self.assertEqual(commit_family("Save as…"), "save")
        self.assertNotEqual(commit_family("Apply"), "save")
        t = task("distractor-lookalike-buttons")
        ids = commit_family_ids(t.make().snapshot())
        self.assertEqual(set(ids.values()), {"save"})

    def test_lookalike_blocked_after_family_commit(self):
        t = task("distractor-lookalike-buttons")
        comp, r, _ = run(t, [
            'sel s-theme "dark"\nact b-save',
            "act b-save-copy",
            'done "saved"'])
        self.assertTrue(r.done, r.errors)
        self.assertNotIn("act b-save-copy", r.history)
        self.assertTrue(score(t, comp, r))

    def test_rearm_after_premature_save(self):
        # long-revert shape: premature save (predicted false, so
        # gated in v3 -- simulate via verify-rejected done path is
        # covered by oracle); here first save is gated, correct
        # batch then commits exactly once.
        t = task("long-revert-changes")
        comp, r, _ = run(t, [
            "act b-save",
            'set t-name ""\nchk c-wifi on\nact b-save',
            'done "reverted"'])
        self.assertTrue(r.done, r.errors)
        self.assertTrue(score(t, comp, r), r.history)

    def test_rearm_once_after_premature_commit_no_predicted(self):
        # Without predicted_verify, a premature family commit can
        # apply (v2 path); re-arm allows exactly one more once the
        # fields are correct, then the family is permanent.
        t = task("form-full")
        comp = t.make()
        verify = lambda snap: bool(t.check(comp, []))
        model = scripted([
            'set t-name "wrong"\nact b-save',
            'set t-name "zitta"\nsel s-theme "dark"\n'
            'chk c-wifi on\nact b-save',
            "act b-save",
            'done "saved"'])
        r = run_task(comp, t.prompt, model, max_steps=8,
                     verify=verify, **V3)
        self.assertTrue(r.done, r.errors)
        self.assertEqual(r.commit_rearms, 1)
        self.assertEqual(sum(h.startswith("act b-save") for h in r.history), 2)
        self.assertTrue(score(t, comp, r))

    def test_exclude_fail_grammar(self):
        t = task("form-full")
        g = grammar_for(t.make().snapshot(), batch=True,
                        include_rev=False, exclude_fail=True)
        self.assertNotIn('"fail " string', g)
        self.assertIn('"done " string', g)


if __name__ == "__main__":
    unittest.main()
