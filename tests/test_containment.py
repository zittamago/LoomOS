"""Escape containment (2026-12-16 failure classification).

All 24 escalation failures applied zero state changes: wait (60% of
history), win close (21/24) and Save-before-changes were the escape
routes, and 7B takeover inherited the closed window.  Containment
removes those verbs from the grammar deterministically.  These tests
pin both directions: escapes are undecodable/unappliable, and every
oracle solution in the 32-task suite still passes contained.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from aios.agent import run_task
from aios.commit import auto_gate_ids
from aios.compositor import MockCompositor
from aios.gbnf import grammar_for
from aios.model import Node
from suite import TASKS, score
from test_suite import ORACLE

CONTAINED = dict(gate_escape=True, commit_gate_until_progress=True)


def settings_comp():
    comp = MockCompositor([Node("w-main", "win", "Settings",
                                focused=True, children=(
                                    Node("t-name", "txt", "Display name",
                                         value=""),
                                    Node("c-wifi", "chk", "Wi-Fi",
                                         checked=False),
                                    Node("b-save", "btn", "Save")))],
                          on_act=lambda c, n: setattr(
                              c, "saved", n.id == "b-save"))
    comp.saved = False
    return comp


class GrammarContainmentTests(unittest.TestCase):
    def test_wait_and_close_excluded(self):
        snap = settings_comp().snapshot()
        g = grammar_for(snap, batch=True, include_rev=False,
                        exclude_wait=True, close_window_ids=frozenset())
        self.assertNotIn('"wait "', g)
        self.assertNotIn('" close"', g)
        self.assertIn('"done " string', g)
        self.assertIn('"fail " string', g)  # honest exit stays open

    def test_commit_only_after_state_in_batch(self):
        snap = settings_comp().snapshot()
        g = grammar_for(snap, batch=True, include_rev=False,
                        commit_act_ids=auto_gate_ids(snap),
                        commit_requires_state=True)
        self.assertIn("commit-barrier", g)
        self.assertIn('"b-save"', g)  # still reachable after a change
        # No root alternative is a bare commit-barrier.
        root = g.splitlines()[0]
        self.assertNotIn("root ::= commit-barrier", root)
        self.assertNotIn("| commit-barrier |", root)
        self.assertIn('state "\\n" commit-barrier', root)
        # Single-action mode cannot satisfy requires-state: no Save.
        g1 = grammar_for(snap, include_rev=False,
                         commit_act_ids=auto_gate_ids(snap),
                         commit_requires_state=True)
        self.assertNotIn('"b-save"', g1)


class RunContainmentTests(unittest.TestCase):
    def test_escape_attempts_never_applied(self):
        # A grammar-ignoring model trying every escape in turn, then
        # doing the task: none of wait/close/early-Save may apply.
        comp = settings_comp()
        outputs = iter(["wait 10000", "win w-main close", "act b-save",
                        'set t-name "zitta"\nact b-save',
                        'done "saved"'])
        r = run_task(comp, "Set display name to zitta, then save.",
                     lambda p, g: next(outputs), optimistic=True,
                     max_consecutive_errors=5, **CONTAINED)
        self.assertTrue(r.done, r.errors)
        self.assertTrue(comp.saved)
        self.assertFalse(any(h.startswith("wait") for h in r.history))
        self.assertFalse(any("close" in h for h in r.history))
        self.assertEqual(
            [h for h in r.history if h.startswith("act")],
            ["act b-save @0"])  # only the post-change Save
        self.assertEqual(len(r.errors), 3)
        self.assertGreater(r.escape_gate_steps, 0)
        self.assertGreater(r.commit_gate_steps, 0)

    def test_explicit_close_allowed(self):
        comp = MockCompositor([
            Node("w-mail", "win", "Mail", focused=True, children=(
                Node("l-inbox", "lbl", "3 unread"),)),
            Node("w-settings", "win", "Settings", children=(
                Node("b-save", "btn", "Save"),))])
        outputs = iter(["win w-mail close", 'done "closed"'])
        r = run_task(comp, "Close the Mail window.",
                     lambda p, g: next(outputs), optimistic=False,
                     **CONTAINED)
        self.assertTrue(r.done, r.errors)
        self.assertIsNone(comp.snapshot().find("w-mail"))

    def test_wait_allowed_once_after_act(self):
        grammars = []
        comp2 = MockCompositor([Node("w-main", "win", "App",
                                     focused=True, children=(
                                         Node("b-load", "btn", "Load"),
                                         Node("b-save", "btn", "Save")))])
        def model(p, g):
            grammars.append(g)
            return next(outputs)
        outputs = iter(["act b-load", "wait 500", "wait 500",
                        'fail "giving up"'])
        r = run_task(comp2, "Load the data.", model,
                     optimistic=False, **CONTAINED)
        waits = [h for h in r.history if h.startswith("wait")]
        self.assertEqual(len(waits), 1)          # second wait gated
        self.assertNotIn('"wait "', grammars[0])  # not before any act
        self.assertIn('"wait "', grammars[1])     # settling allowance
        self.assertNotIn('"wait "', grammars[2])  # allowance spent

    def test_rejected_done_unlocks_commit(self):
        # Values already right, only the commit missing: Save is
        # gated until verify rejects done, then it must unlock or
        # the run deadlocks.
        comp = settings_comp()
        comp.snapshot()  # warm
        outputs = iter(['done "already set"', "act b-save",
                        'done "saved"'])
        r = run_task(comp, "Save the settings.",
                     lambda p, g: next(outputs), optimistic=False,
                     verify=lambda snap: bool(comp.saved), **CONTAINED)
        self.assertTrue(r.done, r.errors)
        self.assertTrue(comp.saved)

    def test_every_oracle_still_passes_contained(self):
        # Containment must not make any suite task unsolvable, with
        # the same verify stand-in the contained conditions use.
        for task in TASKS:
            with self.subTest(task=task.name):
                script = iter(ORACLE[task.name])
                comp = task.make()
                verify = (lambda snap, t=task, c=comp:
                          bool(t.check(c, []))) \
                    if task.expect == "done" else None
                r = run_task(comp, task.prompt,
                             lambda p, g: next(script),
                             max_steps=task.max_steps, batch=True,
                             optimistic=False, append_only=True,
                             verify=verify, **CONTAINED)
                self.assertTrue(
                    score(task, comp, r),
                    f"{task.name}: done={r.done} failed={r.failed} "
                    f"hist={r.history} errors={r.errors}")


if __name__ == "__main__":
    unittest.main()
