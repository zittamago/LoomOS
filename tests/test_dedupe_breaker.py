"""Failure-classification fixes 4+6 (contained run, 2026-12-16).

Fix 4: duplicate batch target burned 43-52s in an error loop
(account-delete) -> opt-in dedupe keeps the last action.
Fix 6: Save x3 with zero state change -> opt-in commit-repeat loop
breaker removes the commit id from the grammar after the 2nd
no-change press.  Both default off: measured conditions must stay
comparable, so the default-behaviour tests pin the old semantics.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aios.actions import ActionError, parse_batch
from aios.agent import run_task
from aios.demo import build_settings


def saves(result):
    return [h for h in result.history if h.startswith("act b-save")]


class DedupeBatchTests(unittest.TestCase):
    def test_default_duplicate_still_rejected(self):
        comp = build_settings()
        with self.assertRaises(ActionError):
            parse_batch('set t-name "a"\nset t-name "b"',
                        comp.snapshot())

    def test_dedupe_keeps_last_in_last_position(self):
        comp = build_settings()
        batch = parse_batch(
            'set t-name "first"\nsel s-theme "dark"\n'
            'set t-name "last"\nact b-save',
            comp.snapshot(), dedupe_batch=True)
        self.assertEqual([a.to_line() for a in batch],
                         ['sel s-theme "dark" @0',
                          'set t-name "last" @0',
                          'act b-save @0'])
        comp.apply_batch(batch)
        self.assertEqual(comp.saved["name"], "last")

    def test_dedupe_still_validates_dropped_line(self):
        comp = build_settings()
        with self.assertRaises(ActionError):
            parse_batch('sel s-theme "blue"\nsel s-theme "dark"',
                        comp.snapshot(), dedupe_batch=True)

    def test_run_task_dedupe_flag(self):
        comp = build_settings()
        outputs = iter(['set t-name "first"\nset t-name "zitta"\n'
                        'act b-save', 'done "saved"'])
        r = run_task(comp, "Set name to zitta, then save.",
                     lambda p, g: next(outputs), dedupe_batch=True)
        self.assertTrue(r.done, r.errors)
        self.assertEqual(r.errors, [])
        self.assertEqual(comp.saved["name"], "zitta")

    def test_run_task_default_duplicate_errors(self):
        comp = build_settings()
        outputs = iter(['set t-name "a"\nset t-name "b"',
                        'fail "giving up"'])
        # optimistic=False: with optimistic on, the fallback re-decode
        # would consume the fail line and record no error.
        r = run_task(comp, "Set name, then save.",
                     lambda p, g: next(outputs), optimistic=False)
        self.assertTrue(r.failed)
        self.assertEqual(len(r.errors), 1)
        self.assertIn("duplicate batch target", r.errors[0])
        self.assertEqual(comp.saved, {})


class CommitLoopBreakerTests(unittest.TestCase):
    def test_breaker_fires_after_two_no_change_saves(self):
        comp = build_settings()
        grammars = []
        outputs = iter(["act b-save", "act b-save", "act b-save",
                        'done "saved"'])
        def model(p, g):
            grammars.append(g)
            return next(outputs)
        r = run_task(comp, "Save the settings.", model,
                     optimistic=False, commit_loop_breaker=True)
        self.assertTrue(r.done, r.errors)
        # First two Saves applied; the third is grammar-excluded and
        # rejected at apply time (scripted model ignores grammar).
        self.assertEqual(len(saves(r)), 2)
        self.assertEqual(len(r.errors), 1)
        self.assertIn("loop breaker", r.errors[0])
        self.assertEqual(r.commit_loop_breaker_blocked, ["b-save"])
        self.assertIn('"b-save"', grammars[1])     # not yet blocked
        self.assertNotIn('"b-save"', grammars[2])  # excluded from now
        self.assertGreater(r.commit_loop_breaker_steps, 0)

    def test_breaker_default_off_saves_unlimited(self):
        comp = build_settings()
        outputs = iter(["act b-save"] * 3 + ['done "saved"'])
        r = run_task(comp, "Save the settings.",
                     lambda p, g: next(outputs), optimistic=False,
                     max_repeat_action=99)
        self.assertTrue(r.done, r.errors)
        self.assertEqual(len(saves(r)), 3)
        self.assertEqual(r.errors, [])
        self.assertEqual(r.commit_loop_breaker_blocked, [])

    def test_state_change_between_saves_never_fires(self):
        comp = build_settings()
        grammars = []
        outputs = iter(['set t-name "a"\nact b-save',
                        'set t-name "b"\nact b-save',
                        'chk c-wifi on\nact b-save',
                        'done "saved"'])
        def model(p, g):
            grammars.append(g)
            return next(outputs)
        r = run_task(comp, "Edit and save repeatedly.", model,
                     optimistic=False, commit_loop_breaker=True)
        self.assertTrue(r.done, r.errors)
        self.assertEqual(len(saves(r)), 3)
        self.assertEqual(r.errors, [])
        self.assertEqual(r.commit_loop_breaker_blocked, [])
        self.assertIn('"b-save"', grammars[-1])

    def test_intervening_turn_state_change_resets(self):
        comp = build_settings()
        outputs = iter(["act b-save", 'set t-name "x"',
                        "act b-save", 'set t-name "y"',
                        "act b-save", 'done "saved"'])
        r = run_task(comp, "Save the settings.",
                     lambda p, g: next(outputs), optimistic=False,
                     commit_loop_breaker=True)
        self.assertTrue(r.done, r.errors)
        self.assertEqual(len(saves(r)), 3)
        self.assertEqual(r.commit_loop_breaker_blocked, [])

    def test_noop_set_does_not_reset_streak(self):
        # set to the value already present is not a state change
        # (snapshot windows identical), so the breaker still fires.
        comp = build_settings()
        outputs = iter(['set t-name "a"\nact b-save',
                        'set t-name "a"\nact b-save',
                        "act b-save", 'done "saved"'])
        r = run_task(comp, "Save the settings.",
                     lambda p, g: next(outputs), optimistic=False,
                     commit_loop_breaker=True)
        self.assertTrue(r.done, r.errors)
        self.assertEqual(len(saves(r)), 2)
        self.assertEqual(r.commit_loop_breaker_blocked, ["b-save"])

    def test_breaker_excludes_aliased_id_under_short_ids(self):
        # The dedupe-breaker eval condition runs with short_ids, so
        # the blocked real id must be aliased before grammar build.
        # build_settings walk order aliases b-save to "f".
        comp = build_settings()
        grammars = []
        outputs = iter(["act f", "act f", 'done "saved"'])
        def model(p, g):
            grammars.append(g)
            return next(outputs)
        r = run_task(comp, "Save the settings.", model,
                     optimistic=False, short_ids=True,
                     commit_loop_breaker=True)
        self.assertTrue(r.done, r.errors)
        self.assertEqual(len(saves(r)), 2)  # history uses real ids
        self.assertEqual(r.commit_loop_breaker_blocked, ["b-save"])
        self.assertIn('"f"', grammars[1])
        self.assertNotIn('"f"', grammars[2])


if __name__ == "__main__":
    unittest.main()
