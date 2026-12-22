"""editor-report regression (2026-12-17 practical-v2 10/12).

Shape: fields filled in an earlier turn, then the model
re-sets the same values + Save in one reply.  The strong
commit gate saw no value change in that reply and gated
Save forever (artifact tasks have no predicted_verify, so
no other unlock path existed).  Fix: a same-value re-assert
unlocks only after an earlier *actual* value change; a
dummy same-value set in an earlier turn mints no credit.
The deterministic commit-only rule (values verified against
task literals) is likewise exempt from the gate.
"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_practical as rp
from aios.agent import run_task
from aios.compositor import MockCompositor
from aios.model import Node
from suite import TASKS, score


def scripted(outputs):
    it = iter(outputs)
    return lambda prompt, grammar=None: next(it)


class EditorReportRegressionTests(unittest.TestCase):
    def test_same_value_reassert_after_real_change_saves(self):
        t = next(x for x in rp.TASKS
                 if x.name == "artifact-editor-report")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            comp = t.make(root)
            model = scripted([
                'set t-file "report.md"\n'
                'set t-body "Weekly report. Status: green."',
                'set t-file "report.md"\n'
                'set t-body "Weekly report. Status: green."\n'
                "act b-save",
                'done "ok"'])
            r = run_task(
                comp, t.prompt, model, max_steps=8,
                rule_layer=True,
                verify=lambda snap: bool(t.check(comp, root, [])),
                **rp.V3_GATES)
            self.assertTrue(r.done, r.errors)
            self.assertTrue(t.check(comp, root, []))
            self.assertEqual(
                sum(h.startswith("act b-save") for h in r.history), 1)

    def test_anchored_rule_keeps_sentence_value_whole(self):
        # Actual 7820 failure shape: model set Body to
        # "Weekly report" (truncated at the period) and Saved;
        # the anchored-fields rule must set the full sentence.
        t = next(x for x in rp.TASKS
                 if x.name == "artifact-editor-report")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            comp = t.make(root)
            r = run_task(
                comp, t.prompt,
                scripted(['fail "model must not run"']),
                max_steps=4, rule_layer=True,
                verify=lambda snap: bool(t.check(comp, root, [])),
                **rp.V3_GATES)
            self.assertTrue(t.check(comp, root, []), r.errors)
            self.assertIn("anchored-fields", r.rule_names)
            self.assertEqual(r.decodes, 0)

    def test_dummy_same_value_earlier_turn_mints_no_credit(self):
        t = next(x for x in TASKS if x.name == "form-full")
        comp = t.make()
        model = scripted([
            'sel s-theme "light"',               # same value: dummy
            'sel s-theme "light"\nact b-save',   # still gated
            'set t-name "zitta"\nsel s-theme "dark"\n'
            "chk c-wifi on\nact b-save",
            'done "saved"'])
        r = run_task(
            comp, t.prompt, model, max_steps=8,
            verify=lambda snap: bool(t.check(comp, [])),
            predicted_verify=lambda c: bool(t.check(c, [])),
            **rp.V3_GATES)
        self.assertTrue(r.done, r.errors)
        self.assertEqual(
            sum(h.startswith("act b-save") for h in r.history), 1)
        self.assertTrue(score(t, comp, r))

    def test_commit_only_rule_not_gated(self):
        saved = []

        def on_act(comp, node):
            if node.id == "b-save":
                saved.append(comp.snapshot().find("t-name").value)

        comp = MockCompositor([Node(
            "w", "win", "Editor", focused=True, children=(
                Node("t-name", "txt", "Name", value="zitta"),
                Node("b-save", "btn", "Save")))], on_act=on_act)
        r = run_task(
            comp, 'Set Name to "zitta" then Save.',
            scripted(['fail "model must not run"']),
            max_steps=4, rule_layer=True,
            verify=lambda snap: bool(saved), **rp.V3_GATES)
        self.assertEqual(saved, ["zitta"], r.errors)
        self.assertIn("commit-only", r.rule_names)


if __name__ == "__main__":
    unittest.main()
