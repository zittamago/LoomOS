"""Tests for multi-file large-project architecture modules:
aios/repo_map.py, TransactionRunner in aios/blackboard.py, and aios/architect.py."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from aios.architect import (design_project_dag, validate_contract_first_plan)
from aios.blackboard import (DagValidationError, PostconditionSpec,
                             ProjectBlackboard, ProjectRunner, ProjectUnit,
                             TransactionRunner, UnitBudget, UnitExecOutcome)
from aios.coding_worker import apply_patches, build_coding_prompt
from aios.orchestrator import ApiGuard, OrchestratorConfig, config_from_dict
from aios.repo_map import (ArchRule, assemble_unit_context, build_repo_map,
                           detect_signature_breaks, verify_arch_rules)
from aios.runtime import SwapSlot


def _init_git(root: Path) -> None:
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "t@t"], cwd=root, check=True)
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=root, check=True,
                   capture_output=True)


class RepoMapAndImpactTest(unittest.TestCase):
    def test_python_and_csharp_indexing_context_and_oversize_split(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "contracts.py").write_text(
                "from dataclasses import dataclass\n\n"
                "@dataclass\nclass Item:\n    sku: str\n    price: int\n",
                encoding="utf-8")
            (root / "tax.py").write_text(
                "from contracts import Item\n\n"
                "def calc_tax(item: Item, rate: float = 0.1) -> int:\n"
                "    SECRET_BODY_LINE = 12345\n"
                "    return int(item.price * rate)\n",
                encoding="utf-8")
            (root / "service.py").write_text(
                "from contracts import Item\nfrom tax import calc_tax\n\n"
                "def total(item: Item) -> int:\n"
                "    return item.price + calc_tax(item)\n",
                encoding="utf-8")
            (root / "tests").mkdir()
            (root / "tests" / "test_service.py").write_text(
                "import unittest\nfrom service import total\n"
                "class T(unittest.TestCase):\n    pass\n",
                encoding="utf-8")
            (root / "Hero.cs").write_text(
                "using UnityEngine;\n"
                "public class Hero : MonoBehaviour {\n"
                "    public void Move(float dx) {}\n"
                "}\n", encoding="utf-8")
            (root / "GameLoop.cs").write_text(
                "using UnityEngine;\n"
                "public class GameLoop : MonoBehaviour {\n"
                "    public Hero hero;\n"
                "}\n", encoding="utf-8")

            rm = build_repo_map(root)
            self.assertIn("tax.py", rm.deps_of("service.py"))
            self.assertIn("service.py", rm.callers_of("tax.py"))
            self.assertIn("Hero.cs", rm.deps_of("GameLoop.cs"))

            # Context for service.py includes contracts.py full + tax.py signatures ONLY!
            ctx = assemble_unit_context(
                rm, ["service.py"], contract_files=["contracts.py"],
                decisions_context="- prices are integer yen",
                budget_tokens=2000)
            self.assertFalse(ctx.oversized)
            self.assertIn("def calc_tax(item: Item, rate: float=0.1) -> int",
                          ctx.text)
            self.assertNotIn("SECRET_BODY_LINE", ctx.text)
            self.assertIn("class Item", ctx.text)
            # Test callers must NOT leak into dep_sigs or readonly_context!
            self.assertNotIn("tests/test_service.py", ctx.included_dep_sigs)
            self.assertNotIn("test_service.py", ctx.readonly_context)
            self.assertNotIn("TARGET SOURCE", ctx.readonly_context)
            self.assertNotIn("PROJECT DECISIONS", ctx.readonly_context)
            self.assertIn("def calc_tax", ctx.readonly_context)
            self.assertIn("class Item", ctx.readonly_context)

            # Tight budget flags oversized + split hint (never lossy summary!)
            ctx_small = assemble_unit_context(
                rm, ["service.py", "tax.py"], budget_tokens=20)
            self.assertTrue(ctx_small.oversized)
            self.assertIn("split", ctx_small.split_hint)

            # build_coding_prompt must NEVER append advisor's "No code, no patch"
            prompt = build_coding_prompt(
                root, task="Fix total", issue="",
                source_files=["service.py"],
                test_files=["tests/test_service.py"],
                error_log="AssertionError: 1 != 2",
                repo_context=ctx.readonly_context,
                compressed=True)
            self.assertNotIn("No code, no patch", prompt)
            self.assertIn("READ-ONLY REPO CONTEXT", prompt)
            self.assertIn("Only edit: service.py.", prompt)

            # Tolerant anchor trims stray outer blank lines ONLY if unique
            apply_patches(
                root,
                [("service.py",
                  "\ndef total(item: Item) -> int:\n"
                  "    return item.price + calc_tax(item)\n\n\n",
                  "def total(item: Item) -> int:\n"
                  "    return item.price + calc_tax(item) + 1")],
                ["service.py"],
                tolerant_anchor=True)
            self.assertIn("+ 1", (root / "service.py").read_text("utf-8"))

    def test_signature_impact_gate_and_arch_rules(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "domain").mkdir()
            (root / "ui").mkdir()
            (root / "domain" / "core.py").write_text(
                "def compute(x: int) -> int:\n    return x * 2\n",
                encoding="utf-8")
            (root / "ui" / "view.py").write_text(
                "from domain.core import compute\n\n"
                "def render(x: int) -> str:\n    return str(compute(x))\n",
                encoding="utf-8")
            before = build_repo_map(root)

            # Breaking signature change without updating ui/view.py -> caught!
            (root / "domain" / "core.py").write_text(
                "def compute(x: int, factor: int) -> int:\n"
                "    return x * factor\n", encoding="utf-8")
            after = build_repo_map(root)
            imp_fail = detect_signature_breaks(before, after, ["domain/core.py"])
            self.assertFalse(imp_fail.safe)
            self.assertIn("ui/view.py", imp_fail.affected_callers)

            # Updating both in the same transaction -> safe!
            imp_ok = detect_signature_breaks(
                before, after, ["domain/core.py", "ui/view.py"])
            self.assertTrue(imp_ok.safe)

            # Forbidden reverse dependency domain -> ui caught by ArchRule!
            (root / "domain" / "core.py").write_text(
                "from ui.view import render\n"
                "def compute(x: int) -> int:\n    return len(render(x))\n",
                encoding="utf-8")
            v = verify_arch_rules(root, [
                ArchRule(kind="forbid_import", source_prefix="domain/",
                         target_prefix="ui/", reason="clean architecture"),
                ArchRule(kind="py_syntax_all"),
            ])
            self.assertFalse(v.ok)
            self.assertIn("forbidden dependency", v.reason)


class TransactionRunnerTest(unittest.TestCase):
    def test_atomic_commit_and_atomic_rollback_on_failure(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "domain").mkdir()
            (root / "ui").mkdir()
            (root / "domain" / "calc.py").write_text(
                "def calc(x):\n    return x\n", encoding="utf-8")
            (root / "ui" / "app.py").write_text(
                "from domain.calc import calc\n"
                "def run(x):\n    return calc(x)\n", encoding="utf-8")
            _init_git(root)
            base_sha = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=root, check=True,
                capture_output=True, text=True).stdout.strip()

            bb = ProjectBlackboard(root)
            rules = [
                ArchRule(kind="forbid_import", source_prefix="domain/",
                         target_prefix="ui/"),
                ArchRule(kind="py_syntax_all"),
            ]

            # 1. Failing transaction: unit 1 mutates domain/calc.py (changing
            #    signature!), unit 2 FAILS -> master must roll back to base_sha!
            u1 = ProjectUnit(
                "tx1-u1", "Change calc sig", "coding", "add multiplier arg",
                PostconditionSpec(kind="file", target="domain/calc.py",
                                  expect="def calc(x, m):"),
                allowed_scope=("domain/calc.py",))
            u2 = ProjectUnit(
                "tx1-u2", "Broken caller update", "coding", "update ui/app.py",
                PostconditionSpec(kind="file", target="ui/app.py",
                                  expect="WILL_NEVER_EXIST"),
                allowed_scope=("ui/app.py",), depends_on=("tx1-u1",),
                budget=UnitBudget(max_attempts=1))

            def fail_exec(unit, ctx):
                if unit.unit_id == "tx1-u1":
                    (root / "domain" / "calc.py").write_text(
                        "def calc(x, m):\n    return x * m\n", encoding="utf-8")
                    return UnitExecOutcome(ok=True, rule_steps=1)
                return UnitExecOutcome(ok=False, error="simulated failure")

            res_fail = TransactionRunner(bb, arch_rules=rules).run_transaction(
                "epic-fail", [u1, u2], fail_exec)
            self.assertFalse(res_fail["all_verified"])
            self.assertEqual(res_fail["transaction"]["status"], "rolled_back")
            # Failed unit must be marked 'failed' (NEVER stuck 'running'!)
            self.assertEqual(bb.get_unit("tx1-u2").status, "failed")
            head_after = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=root, check=True,
                capture_output=True, text=True).stdout.strip()
            self.assertEqual(head_after, base_sha)
            self.assertIn("def calc(x):",
                          (root / "domain" / "calc.py").read_text("utf-8"))

            # 2. Successful coupled multi-file transaction: updates BOTH files
            #    atomically, passes impact gate + ArchRule, merges to master!
            u_a = ProjectUnit(
                "tx2-u1", "Change calc sig", "coding", "add m arg",
                PostconditionSpec(kind="file", target="domain/calc.py",
                                  expect="def calc(x, m):"),
                allowed_scope=("domain/calc.py",))
            u_b = ProjectUnit(
                "tx2-u2", "Update caller", "coding", "pass m=2 in ui/app.py",
                PostconditionSpec(kind="file", target="ui/app.py",
                                  expect="calc(x, 2)"),
                allowed_scope=("ui/app.py",), depends_on=("tx2-u1",))

            def ok_exec(unit, ctx):
                self.assertIsNotNone(ctx.assembled_context)
                if unit.unit_id == "tx2-u1":
                    (root / "domain" / "calc.py").write_text(
                        "def calc(x, m):\n    return x * m\n", encoding="utf-8")
                else:
                    (root / "ui" / "app.py").write_text(
                        "from domain.calc import calc\n"
                        "def run(x):\n    return calc(x, 2)\n",
                        encoding="utf-8")
                return UnitExecOutcome(ok=True, rule_steps=1)

            res_ok = TransactionRunner(bb, arch_rules=rules).run_transaction(
                "epic-ok", [u_a, u_b], ok_exec)
            self.assertTrue(res_ok["tx_all_verified"])
            self.assertEqual(res_ok["transaction"]["status"], "committed")
            self.assertIn("calc(x, 2)",
                          (root / "ui" / "app.py").read_text("utf-8"))


class ArchitectPlannerTest(unittest.TestCase):
    def test_contract_first_validation_rejects_oversized_and_missing_verify(self):
        pc = PostconditionSpec(kind="tests")
        # >2 files in one coding unit -> rejected
        big = ProjectUnit("u1", "Big", "coding", "do all", pc,
                          allowed_scope=("a.py", "b.py", "c.py"))
        with self.assertRaises(DagValidationError):
            validate_contract_first_plan([big])

        # 2 coding units without final verify -> rejected
        c1 = ProjectUnit("c1", "A", "coding", "a", pc, allowed_scope=("a.py",))
        c2 = ProjectUnit("c2", "B", "coding", "b", pc, allowed_scope=("b.py",))
        with self.assertRaises(DagValidationError):
            validate_contract_first_plan([c1, c2])

        # Contract dependency missing -> rejected
        ct = ProjectUnit("ct", "Contract", "contract", "iface",
                         PostconditionSpec(kind="file", target="iface.py"),
                         allowed_scope=("iface.py",))
        bad_impl = ProjectUnit("i1", "Impl", "coding", "impl", pc,
                               allowed_scope=("a.py",),
                               contract_files=("iface.py",))
        with self.assertRaises(DagValidationError):
            validate_contract_first_plan([ct, bad_impl])

    def test_one_shot_architect_yields_7b_unloads_self_and_blocks_api_in_local(self):
        events = []

        class _Closeable:
            def __init__(self, tag, fn):
                self.tag = tag
                self.fn = fn

            def __call__(self, p, g=""):
                return self.fn(p, g)

            def close(self):
                events.append(f"close:{self.tag}")

        slot7 = SwapSlot({"7b": lambda: _Closeable("7b", lambda p, g="": "")})
        slot7.model("7b")("warmup")
        self.assertEqual(slot7.active, "7b")

        good_dag = json.dumps({
            "decisions": [{"area": "global", "summary": "stdlib only"}],
            "arch_rules": [{"kind": "py_syntax_all"}],
            "units": [
                {"unit_id": "u1-ct", "title": "Contract", "kind": "contract",
                 "goal": "define contracts.py", "allowed_scope": ["contracts.py"],
                 "depends_on": [],
                 "postcondition": {"kind": "file", "target": "contracts.py"}},
                {"unit_id": "u2-a", "title": "Impl A", "kind": "coding",
                 "goal": "implement a.py", "allowed_scope": ["a.py"],
                 "contract_files": ["contracts.py"], "depends_on": ["u1-ct"],
                 "postcondition": {"kind": "tests"}},
                {"unit_id": "u3-b", "title": "Impl B", "kind": "coding",
                 "goal": "implement b.py", "allowed_scope": ["b.py"],
                 "contract_files": ["contracts.py"], "depends_on": ["u1-ct"],
                 "postcondition": {"kind": "tests"}},
                {"unit_id": "u4-ver", "title": "Verify", "kind": "verify",
                 "goal": "integration tests", "allowed_scope": [],
                 "depends_on": ["u2-a", "u3-b"],
                 "postcondition": {"kind": "tests"}},
            ],
        })

        def load_14b():
            events.append("load:14b")
            return _Closeable("14b", lambda p, g="": good_dag)

        api_called = []
        with tempfile.TemporaryDirectory() as td:
            plan = design_project_dag(
                Path(td), "Build multi-file app", load_14b,
                yield_slots=[slot7],
                config=OrchestratorConfig(mode="local_only"),
                advisor_callable=lambda t: api_called.append(t) or "",
                is_14b_swap=True,
            )
        self.assertEqual(plan.source, "local_14b_swap")
        self.assertEqual(plan.topo_order, ["u1-ct", "u2-a", "u3-b", "u4-ver"])
        self.assertEqual(api_called, [])
        # 7B yielded BEFORE 14B loaded, AND 14B unloaded immediately after!
        self.assertEqual(events, ["close:7b", "load:14b", "close:14b"])


if __name__ == "__main__":
    unittest.main()
