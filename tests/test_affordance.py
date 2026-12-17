"""Affordance-product GBNF + 1-token IDs (Gemini 2026-12-16 P1).

Grammar must offer only verb x nodes-that-accept-it, with no-op
transitions undecodable; every oracle solution must still pass
contained+affordance, and short-id runs must apply/history real ids.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from aios.agent import run_task
from aios.compositor import MockCompositor
from aios.gbnf import grammar_for
from aios.model import Node
from suite import TASKS, score
from test_suite import ORACLE

AFFORD = dict(gate_escape=True, commit_gate_until_progress=True,
              affordance=True)


def snap_comp():
    return MockCompositor([Node("w-main", "win", "Settings", focused=True,
        children=(
            Node("t-name", "txt", "Name", value=""),
            Node("t-id", "txt", "ID", value="x", readonly=True),
            Node("s-theme", "sel", "Theme", value="light",
                 options=("light", "dark")),
            Node("s-only", "sel", "Only", value="a", options=("a",)),
            Node("c-wifi", "chk", "Wi-Fi", checked=False),
            Node("c-sync", "chk", "Sync", checked=True),
            Node("v-list", "scr", "List", scroll=0, scroll_max=100),
            Node("v-dead", "scr", "Dead", scroll=0, scroll_max=0),
            Node("l-note", "lbl", "note"),
            Node("b-save", "btn", "Save")))])


class AffordanceGrammarTests(unittest.TestCase):
    def test_noop_transitions_undecodable(self):
        g = grammar_for(snap_comp().snapshot(), batch=True,
                        include_rev=False, affordance=True)
        # chk only toward opposite state
        self.assertIn('chk-on-id ::= "c-wifi"', g)
        self.assertIn('chk-off-id ::= "c-sync"', g)
        # sel excludes current value; single-option sel disappears
        self.assertIn('"\\"dark\\""', g)
        self.assertNotIn('"\\"light\\""', g)
        self.assertNotIn('"s-only"', g)
        # scr only where scrolling is possible
        self.assertIn('scr-id ::= "v-list"', g)
        self.assertNotIn('"v-dead"', g)
        # set only editable txt; act only btn/lnk
        self.assertIn('txt-id ::= "t-name"', g)
        self.assertNotIn('"t-id"', g)
        self.assertIn('act-id ::= "b-save"', g)
        self.assertNotIn('"l-note"', g)

    def test_default_grammar_unchanged(self):
        g = grammar_for(snap_comp().snapshot(), batch=True,
                        include_rev=False)
        self.assertIn('"chk " chk-id " " ("on" | "off")', g)
        self.assertIn('"\\"light\\""', g)

    def test_every_oracle_still_passes_affordance(self):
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
                             verify=verify, **AFFORD)
                self.assertTrue(
                    score(task, comp, r),
                    f"{task.name}: done={r.done} failed={r.failed} "
                    f"hist={r.history} errors={r.errors}")
                self.assertGreater(r.affordance_steps, 0)


class ShortIdTests(unittest.TestCase):
    def test_alias_prompt_grammar_real_history(self):
        comp = snap_comp()
        prompts, grammars = [], []
        # Discover aliases from the prompt the model would see:
        # walk order w-main=a t-name=b t-id=c s-theme=d ...
        outputs = iter(['set b "zitta"\nchk f on\nact k', 'done "ok"'])
        def model(p, g):
            prompts.append(p); grammars.append(g)
            return next(outputs)
        r = run_task(comp, "Set name, wifi on, save.", model,
                     optimistic=False, short_ids=True, **AFFORD)
        self.assertTrue(r.done, r.errors)
        self.assertIn('txt b "Name"', prompts[0])
        self.assertNotIn("t-name", prompts[0].split("Snapshot:")[-1])
        self.assertIn('"b"', grammars[0])
        # history/applied use real ids (scoring compatibility)
        self.assertIn('set t-name "zitta" @0', r.history)
        self.assertEqual(comp.snapshot().find("t-name").value, "zitta")
        self.assertTrue(comp.snapshot().find("c-wifi").checked)


if __name__ == "__main__":
    unittest.main()
