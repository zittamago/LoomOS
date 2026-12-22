"""Unit tests for production orchestra hardening (Architect, Orchestra, CodingWorker, GuiVerifier)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from aios.architect import design_project_dag
from aios.coding_worker import MAX_FULLFILE_LINES, run_coding_task
from aios.compositor import MockCompositor
from aios.gui_verifier import GuiSmokeSpec
from aios.model import Node, Snapshot
from aios.orchestra import Subgoal, execute_gui_subgoals, plan_gui_subgoals, subgoal_blocked_ids
from aios.orchestrator import OrchestratorConfig


class TestArchitectArchRuleFiltering(unittest.TestCase):
    def test_drops_arch_rule_contradicting_starter_repo_while_keeping_valid_rules(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "domain").mkdir()
            (root / "ui").mkdir()
            (root / "domain" / "contracts.py").write_text("X = 1\n", encoding="utf-8")
            (root / "ui" / "app.py").write_text("from domain.contracts import X\n", encoding="utf-8")

            fake_json = json.dumps({
                "decisions": [{"area": "global", "summary": "keep domain pure"}],
                "arch_rules": [
                    {"kind": "forbid_import", "source_prefix": "domain/", "target_prefix": "ui/", "reason": "valid"},
                    {"kind": "forbid_import", "source_prefix": "ui/", "target_prefix": "domain/", "reason": "contradicts starter"},
                ],
                "units": [
                    {
                        "unit_id": "u1-contract", "title": "contracts", "kind": "contract",
                        "goal": "define contracts", "allowed_scope": ["domain/contracts.py"],
                        "depends_on": [], "postcondition": {"kind": "file", "target": "domain/contracts.py"},
                    },
                    {
                        "unit_id": "u2-ui", "title": "ui", "kind": "coding",
                        "goal": "build ui", "allowed_scope": ["ui/app.py"],
                        "contract_files": ["domain/contracts.py"],
                        "depends_on": ["u1-contract"], "postcondition": {"kind": "tests"},
                    },
                ],
            })
            plan = design_project_dag(
                root,
                goal="Build app",
                architect_loader=lambda: (lambda _p, _g="": fake_json),
                config=OrchestratorConfig(mode="local_only"),
            )
            self.assertEqual(len(plan.arch_rules), 1)
            self.assertEqual(plan.arch_rules[0].source_prefix, "domain/")
            self.assertEqual(len(plan.dropped_arch_rules), 1)
            self.assertIn("ui/->domain/", plan.dropped_arch_rules[0])


class TestTwoStageOrchestraPrimitives(unittest.TestCase):
    def _form_snapshot(self) -> Snapshot:
        return Snapshot(
            rev=1,
            windows=(
                Node(
                    id="w1", kind="win", label="LoomLedger", focused=True,
                    children=(
                        Node(id="t1", kind="txt", label="Description", value=""),
                        Node(id="b1", kind="btn", label="Add Expense"),
                        Node(id="b2", kind="btn", label="Export Report"),
                    ),
                ),
            ),
        )

    def test_subgoal_blocked_ids_unlocks_explicitly_named_commit_button(self):
        snap = self._form_snapshot()
        # During form entry, strong-commit "Add Expense" is auto-gated
        sg_form = Subgoal("Enter 'Stand' in Description", frozenset({"b1", "b2"}))
        self.assertIn("b1", subgoal_blocked_ids(snap, sg_form, is_final=False))
        # During commit subgoal explicitly naming "Add Expense", b1 is unlocked while b2 stays gated
        sg_add = Subgoal("Click 'Add Expense' to save", frozenset({"b1", "b2"}))
        blk = subgoal_blocked_ids(snap, sg_add, is_final=False)
        self.assertNotIn("b1", blk)
        self.assertIn("b2", blk)

    def test_plan_and_execute_gui_subgoals_unlocks_commit_only_subgoal(self):
        pressed = []
        snap = self._form_snapshot()
        comp = MockCompositor(snap.windows, on_act=lambda _c, n: pressed.append(n.id))
        snap = comp.snapshot()
        planner_out = json.dumps({
            "subgoals": [
                {"task": "Enter 'Stand' in Description", "gate": ["b1", "b2"]},
                {"task": "Click 'Add Expense'", "gate": ["b2"]},
                {"task": "Click 'Export Report'", "gate": []},
            ]
        })
        subgoals, meta = plan_gui_subgoals(snap, "Fill and export", lambda _p, _g="": planner_out)
        self.assertTrue(meta["validated"])
        self.assertFalse(meta["fallback_used"])
        self.assertEqual(len(subgoals), 3)

        script = iter([
            'set t1 "Stand"',
            'done "desc entered"',
            'act b1',
            'done "added"',
            'act b2',
            'done "exported"',
        ])
        res = execute_gui_subgoals(
            comp,
            subgoals,
            lambda _p, _g="": next(script),
            verify=lambda s: ("b1" in pressed and "b2" in pressed
                              and any(n.id == "t1" and n.value == "Stand" for n in s.windows[0].walk())),
            operator_flags={"strong_commit_gate": True, "commit_gate_until_progress": True},
        )
        self.assertTrue(res.done)
        self.assertFalse(res.failed)
        self.assertEqual(pressed, ["b1", "b2"])

    def test_execute_gui_subgoals_rejects_zero_action_premature_done_on_intermediate(self):
        pressed = []
        snap = self._form_snapshot()
        comp = MockCompositor(snap.windows, on_act=lambda _c, n: pressed.append(n.id))
        subgoals = [
            Subgoal("Enter 'Stand' in Description", frozenset({"b1", "b2"})),
            Subgoal("Click 'Add Expense'", frozenset()),
        ]
        # Operator tries premature `done` on subgoal 1 before acting -> must be rejected!
        script = iter([
            'done "skipped"',
            'set t1 "Stand"',
            'done "actually entered"',
            'act b1',
            'done "added"',
        ])
        res = execute_gui_subgoals(
            comp,
            subgoals,
            lambda _p, _g="": next(script),
            verify=lambda s: ("b1" in pressed
                              and any(n.id == "t1" and n.value == "Stand" for n in s.windows[0].walk())),
        )
        self.assertTrue(res.done)
        self.assertEqual(pressed, ["b1"])
        self.assertTrue(any('set t1 "Stand"' in h for h in res.history))


class TestCodingWorkerAndGuiVerifierSpec(unittest.TestCase):
    def test_allow_fullfile_first_succeeds_in_one_decode(self):
        self.assertGreaterEqual(MAX_FULLFILE_LINES, 200)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "mod.py").write_text("def add(a, b):\n    return 0\n", encoding="utf-8")
            (root / "test_mod.py").write_text(
                "import unittest\nfrom mod import add\n"
                "class T(unittest.TestCase):\n    def test_add(self): self.assertEqual(add(2, 3), 5)\n",
                encoding="utf-8",
            )
            reply = "FULLFILE: mod.py\n```python\ndef add(a, b):\n    return a + b\n```\n"
            res = run_coding_task(
                root,
                "Implement add(a, b)",
                lambda _p, _g=None: reply,
                allowed_files=["mod.py"],
                test_files=["test_mod.py"],
                chat_template=False,
                allow_fullfile_first=True,
            )
            self.assertTrue(res.ok)
            self.assertEqual(res.model_decodes, 1)

    def test_iterative_on_test_fail_preserves_attempt1_for_surgical_fix_and_rolls_back_on_final_fail(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "calc.py").write_text("def add(a, b):\n    raise NotImplementedError\n", encoding="utf-8")
            (root / "test_calc.py").write_text(
                "import unittest\nfrom calc import add\n"
                "class T(unittest.TestCase):\n    def test_add(self): self.assertEqual(add(2, 3), 5)\n",
                encoding="utf-8",
            )
            # Attempt 1 writes buggy `a - b`; Attempt 2 patches `a - b` -> `a + b` directly!
            replies = iter([
                "FILE: calc.py\n<<<<<<< SEARCH\n    raise NotImplementedError\n=======\n    return a - b\n>>>>>>> REPLACE\n",
                "FILE: calc.py\n<<<<<<< SEARCH\n    return a - b\n=======\n    return a + b\n>>>>>>> REPLACE\n",
            ])
            res = run_coding_task(
                root,
                "Implement add(a, b)",
                lambda _p, _g=None: next(replies),
                allowed_files=["calc.py"],
                test_files=["test_calc.py"],
                chat_template=False,
                iterative_on_test_fail=True,
            )
            self.assertTrue(res.ok)
            self.assertEqual(res.model_decodes, 2)
            self.assertEqual(res.rollbacks, 0)

        # And if all attempts still fail, repo is still rolled back cleanly to pristine!
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            orig = "def add(a, b):\n    raise NotImplementedError\n"
            (root / "calc.py").write_text(orig, encoding="utf-8")
            (root / "test_calc.py").write_text(
                "import unittest\nfrom calc import add\n"
                "class T(unittest.TestCase):\n    def test_add(self): self.assertEqual(add(2, 3), 5)\n",
                encoding="utf-8",
            )
            res2 = run_coding_task(
                root,
                "Implement add(a, b)",
                lambda _p, _g=None: "FILE: calc.py\n<<<<<<< SEARCH\n    raise NotImplementedError\n=======\n    return a - b\n>>>>>>> REPLACE\n",
                allowed_files=["calc.py"],
                test_files=["test_calc.py"],
                max_attempts=2,
                chat_template=False,
                iterative_on_test_fail=True,
            )
            self.assertFalse(res2.ok)
            self.assertEqual((root / "calc.py").read_text(encoding="utf-8"), orig)
            self.assertTrue(bool(res2.last_error_log))

    def test_gui_smoke_spec_roundtrip(self):
        spec = GuiSmokeSpec(
            command=("python3", "ui/app_gui.py", "--data-dir", "{data_dir}"),
            window_title="LoomLedger",
            app_filter=("python3", "LoomLedger"),
            required_controls=(("txt", "Description"), ("btn", "Add Expense")),
            smoke_actions=(("set", "Description", "Smoke"), ("act", "Add Expense", "")),
            expected_files={"report.csv": ("Smoke",)},
        )
        restored = GuiSmokeSpec.from_dict(spec.to_dict())
        self.assertEqual(restored, spec)


if __name__ == "__main__":
    unittest.main()
