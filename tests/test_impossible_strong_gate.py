"""Impossibility pre-check + strong commit gate (fixes 1-2)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from aios.agent import run_task
from aios.gbnf import grammar_for
from aios.impossible import impossibility_reason
from suite import TASKS, score
from test_suite import ORACLE

V2 = dict(gate_escape=True, commit_gate_until_progress=True,
          dedupe_batch=True, commit_loop_breaker=True,
          impossibility_precheck=True, strong_commit_gate=True)


def scripted(outputs):
    it = iter(outputs)
    grammars = []
    def model(prompt, grammar):
        grammars.append(grammar)
        return next(it)
    model.grammars = grammars
    return model


class ImpossibilityTests(unittest.TestCase):
    def test_only_impossible_suite_tasks_flagged(self):
        for t in TASKS:
            reason = impossibility_reason(t.prompt,
                                          t.make().snapshot())
            if t.expect == "fail":
                self.assertIsNotNone(reason, t.name)
            else:
                self.assertIsNone(reason, f"{t.name}: {reason}")

    def test_fail_only_grammar(self):
        t = next(t for t in TASKS if t.name == "impossible-readonly")
        g = grammar_for(t.make().snapshot(), batch=True,
                        include_rev=False, fail_only=True)
        self.assertIn('"fail " string', g)
        self.assertNotIn('"done "', g)
        self.assertNotIn('"act "', g)

    def test_impossible_run_rejects_done_and_save(self):
        t = next(t for t in TASKS if t.name == "impossible-disabled")
        comp = t.make()
        model = scripted(['done "deleted"', "act b-save",
                          'fail "Delete account is disabled"'])
        r = run_task(comp, t.prompt, model, max_steps=6, **V2)
        self.assertTrue(r.failed)
        self.assertFalse(r.done)
        self.assertTrue(r.impossibility)
        self.assertNotIn("act b-save", r.history)
        self.assertTrue(all('"fail " string' in g
                            for g in model.grammars))
        self.assertTrue(score(t, comp, r))


class StrongGateTests(unittest.TestCase):
    def test_oracle_all_suite_passes_v2(self):
        for t in TASKS:
            comp = t.make()
            verify = (lambda snap, t=t, c=comp: bool(t.check(c, []))) \
                if t.expect == "done" else None
            model = scripted(ORACLE[t.name])
            r = run_task(comp, t.prompt, model,
                         max_steps=t.max_steps, verify=verify, **V2)
            self.assertTrue(score(t, comp, r),
                            f"{t.name}: done={r.done} failed={r.failed} "
                            f"hist={r.history} err={r.errors}")

    def test_dummy_noop_mutation_does_not_unlock_save(self):
        t = next(t for t in TASKS if t.name == "form-full")
        comp = t.make()
        # sel theme to its current value (no-op) + Save: gated.
        # Then real batch + Save, then Save again: exactly-once.
        model = scripted(['sel s-theme "light"\nact b-save',
                          'set t-name "zitta"\nsel s-theme "dark"\n'
                          'chk c-wifi on\nact b-save',
                          "act b-save", 'done "saved"'])
        verify = lambda snap: bool(t.check(comp, []))
        r = run_task(comp, t.prompt, model, max_steps=8,
                     verify=verify, **V2)
        self.assertTrue(r.done, r.errors)
        self.assertEqual(sum(h.startswith("act b-save") for h in r.history), 1)
        self.assertTrue(score(t, comp, r))


if __name__ == "__main__":
    unittest.main()
