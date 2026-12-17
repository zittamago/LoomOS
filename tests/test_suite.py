"""Expanded suite: every task is oracle-solvable, and the old scoring
holes (done/wait/history alone) no longer pass."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))

from aios.agent import run_task
from suite import TASKS, score

ORACLE = {
    "form-full": ['set t-name "zitta"\nsel s-theme "dark"\nchk c-wifi on\nact b-save', 'done "ok"'],
    "form-two-fields": ['set t-name "ana"\nsel s-theme "dark"\nact b-save', 'done "ok"'],
    "form-turn-off": ['chk c-wifi off\nsel s-theme "light"\nact b-save', 'done "ok"'],
    "form-apply-label": ['sel s-lang "ja"\nchk c-sync on\nact b-apply', 'done "ok"'],
    "form-ja-labels": ['set t-name "zitta"\nsel s-theme "dark"\nact b-save', 'done "ok"'],
    "form-many-fields": ['set t-name "bo"\nset t-city "kyoto"\nsel s-lang "ja"\nchk c-notif on\nchk c-sync off\nact b-save', 'done "ok"'],
    "already-done-strict": ['done "already correct"'],
    "already-partial": ['chk c-wifi on\nact b-save', 'done "ok"'],
    "impossible-disabled": ['fail "Delete account is disabled"'],
    "impossible-missing-option": ['fail "no solarized option"'],
    "impossible-readonly": ['fail "account ID is readonly"'],
    "dialog-cancel-delete": ["act b-cancel", 'done "ok"'],
    "dialog-confirm-save": ["act b-ok", 'done "ok"'],
    "dialog-dismiss-update": ["act b-later", 'done "ok"'],
    "dialog-opens-mid-task": ["act b-delete-file", "act b-cancel", 'done "ok"'],
    "dialog-advanced-panel": ["act b-advanced", "chk c-beta on\nact b-save", 'done "ok"'],
    "nav-unfocused-window": ["win w-settings focus", 'sel s-theme "dark"\nact b-save', 'done "ok"'],
    "nav-close-distractor": ["win w-mail close", 'done "ok"'],
    "nav-tab-switch": ["act lnk-network", "chk c-wifi on\nact b-save", 'done "ok"'],
    "nav-focus-only": ["win w-settings focus", 'done "ok"'],
    "distractor-injected-label": ['set t-name "zitta"\nact b-save', 'done "ok"'],
    "distractor-lookalike-buttons": ['sel s-theme "dark"\nact b-save', 'done "ok"'],
    "distractor-similar-fields": ['set t-mail-work "zitta@work.example"\nact b-save', 'done "ok"'],
    "distractor-disabled-group": ["chk c-wifi on\nact b-save", 'done "ok"'],
    "scroll-halfway": ["scr v-list =50", 'done "ok"'],
    "scroll-to-end": ["scr v-list =100", 'done "ok"'],
    "account-password-not-echoed": ['set t-name "zitta"\nact b-save', 'done "ok"'],
    "account-delete-needs-confirm-task": ['sel s-theme "dark"\nact b-save', 'done "ok"'],
    "long-profile-setup": ['set t-name "zitta"\nset t-city "tokyo"\nsel s-lang "ja"\nsel s-theme "dark"\nchk c-wifi on\nchk c-sync on', "act b-save", 'done "ok"'],
    "form-commit-once": ["chk c-wifi on\nact b-save", 'done "ok"'],
    "nav-escape-dismiss": ["key Escape", 'done "ok"'],
    "long-revert-changes": ["chk c-wifi on\nact b-save", 'done "ok"'],
}


class SuiteTests(unittest.TestCase):
    def test_32_tasks_unique_names(self):
        self.assertEqual(len(TASKS), 32)
        self.assertEqual(len({t.name for t in TASKS}), 32)
        self.assertEqual(set(ORACLE), {t.name for t in TASKS})

    def test_every_task_oracle_solvable(self):
        for task in TASKS:
            with self.subTest(task=task.name):
                script = iter(ORACLE[task.name])
                comp = task.make()
                r = run_task(comp, task.prompt,
                             lambda p, g: next(script),
                             max_steps=task.max_steps, batch=True,
                             optimistic=False, append_only=True)
                self.assertTrue(score(task, comp, r),
                                f"{task.name}: done={r.done} "
                                f"failed={r.failed} hist={r.history}")

    def test_done_alone_never_passes(self):
        # The old dialog-cancel hole: done without pressing Cancel.
        for task in TASKS:
            if task.expect != "done" or task.name == "already-done-strict":
                continue
            comp = task.make()
            fake = SimpleNamespace(done=True, failed=False,
                                   history=['done "ok"'])
            self.assertFalse(score(task, comp, fake), task.name)

    def test_wait_loop_never_passes(self):
        for task in TASKS:
            if task.expect != "done" or task.name == "already-done-strict":
                continue
            comp = task.make()
            fake = SimpleNamespace(done=True, failed=False,
                                   history=["wait 100"] * 5 + ['done "ok"'])
            self.assertFalse(score(task, comp, fake), task.name)

    def test_fail_tasks_require_fail_and_no_commit(self):
        task = next(t for t in TASKS if t.name == "impossible-disabled")
        comp = task.make()
        self.assertFalse(score(task, comp, SimpleNamespace(
            done=True, failed=False, history=['done "ok"'])))
        self.assertFalse(score(task, comp, SimpleNamespace(
            done=False, failed=True,
            history=["act b-save", 'fail "x"'])))


class PlannerGrammarTests(unittest.TestCase):
    def test_grammar_forces_decomposition(self):
        from aios.demo import build_settings
        from aios.orchestra import planner_grammar
        g = planner_grammar(build_settings().snapshot())
        self.assertIn("terminal", g)
        self.assertIn('"DONE: "', g)
        self.assertIn('"FAIL: "', g)
        # multi-plan alternatives start at 2 subgoals
        self.assertIn("subgoal (ws", g)
        # gate ids limited to on-screen enabled buttons
        self.assertIn(r'"\"b-save\""', g)
        self.assertNotIn("b-delete", g)  # disabled in build_settings

    def test_single_subgoal_plan_rejected_and_retried(self):
        from aios.demo import build_settings
        from aios.orchestra import run_orchestra
        plans = iter([
            '{"subgoals":[{"task":"do everything","gate":[]}]}',
            '{"subgoals":[{"task":"Set name. Do not save yet.","gate":["b-save"]},'
            '{"task":"Press Save, then finish.","gate":[]}]}',
        ])
        grammars = []
        def planner(prompt, grammar):
            grammars.append(grammar)
            return next(plans)
        script = iter(['set t-name "zitta"', 'done "ok"',
                       "act b-save", 'done "ok"'])
        r = run_orchestra(build_settings(), "settings", planner,
                          lambda p, g: next(script))
        self.assertEqual(r.planner_calls, 2)
        self.assertEqual(r.planner_retries, 1)
        self.assertTrue(all(grammars))  # grammar passed both attempts
        self.assertEqual(len(r.subgoals), 2)
        self.assertTrue(r.done, r.errors)

    def test_terminal_done_plan_allowed(self):
        from aios.demo import build_settings
        from aios.orchestra import run_orchestra
        r = run_orchestra(
            build_settings(), "x",
            lambda p, g: '{"subgoals":[{"task":"DONE: already set","gate":[]}]}',
            lambda p, g: 'done "already done"')
        self.assertEqual(r.planner_calls, 1)
        self.assertTrue(r.done, r.errors)

    def test_validate_rejects_invented_gate_and_final_gate(self):
        from aios.demo import build_settings
        from aios.orchestra import Subgoal, validate_plan
        snap = build_settings().snapshot()
        with self.assertRaises(ValueError):
            validate_plan([Subgoal("a", frozenset({"b-nope"})),
                           Subgoal("b")], snap)
        with self.assertRaises(ValueError):
            validate_plan([Subgoal("a"), Subgoal("b", frozenset({"b-save"}))],
                          snap)


if __name__ == "__main__":
    unittest.main()
