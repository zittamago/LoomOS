"""Tests for ProjectBlackboard (DAG validation, decision log, artifacts,
git commits, REAL SIGKILL resume-after-kill, and 15-unit synthetic project)."""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from aios.blackboard import (DagValidationError, PostconditionSpec,
                             ProjectBlackboard, ProjectRunner, ProjectUnit,
                             UnitBudget, UnitExecOutcome, propose_dag,
                             validate_dag)
from aios.runtime import PracticalOrchestra


def _init_git(root: Path) -> None:
    subprocess.run(["git", "init"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)
    subprocess.run(["git", "config", "user.email", "test@local"],
                   cwd=root, check=True)
    (root / "README.md").write_text("# proj\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=root, check=True,
                   capture_output=True)


def _git_log_subjects(root: Path) -> list[str]:
    out = subprocess.run(
        ["git", "log", "--format=%s"], cwd=root, check=True,
        capture_output=True, text=True).stdout
    return [ln.strip() for ln in out.splitlines() if ln.strip()]


class DagValidationTest(unittest.TestCase):
    def test_rejects_missing_postcondition(self):
        u = ProjectUnit(
            unit_id="u1", title="No test", kind="coding",
            goal="Do something", postcondition=None)
        with self.assertRaises(DagValidationError):
            validate_dag([u])

    def test_rejects_cycles_and_unknown_deps(self):
        pc = PostconditionSpec(kind="file", target="a.txt")
        a = ProjectUnit("a", "A", "artifact", "make a", pc, depends_on=("b",))
        b = ProjectUnit("b", "B", "artifact", "make b", pc, depends_on=("a",))
        with self.assertRaises(DagValidationError):
            validate_dag([a, b])
        c = ProjectUnit("c", "C", "artifact", "make c", pc,
                        depends_on=("missing",))
        with self.assertRaises(DagValidationError):
            validate_dag([c])

    def test_rejects_unordered_scope_overlap_and_accepts_ordered(self):
        pc = PostconditionSpec(kind="file", target="app.py")
        u1 = ProjectUnit("u1", "Part 1", "coding", "edit app", pc,
                         allowed_scope=("app.py",))
        u2 = ProjectUnit("u2", "Part 2", "coding", "edit app again", pc,
                         allowed_scope=("app.py",))
        with self.assertRaises(DagValidationError):
            validate_dag([u1, u2])
        u2_ord = ProjectUnit("u2", "Part 2", "coding", "edit app again", pc,
                             allowed_scope=("app.py",), depends_on=("u1",))
        self.assertEqual(validate_dag([u1, u2_ord]), ["u1", "u2"])

    def test_propose_dag_retries_once_on_validation_error(self):
        bad = json.dumps({"units": [{
            "unit_id": "u1", "title": "Bad", "kind": "coding",
            "goal": "write mod.py", "allowed_scope": ["mod.py"],
        }]})
        good = json.dumps({"units": [{
            "unit_id": "u1", "title": "Good", "kind": "coding",
            "goal": "write mod.py", "allowed_scope": ["mod.py"],
            "postcondition": {"kind": "file", "target": "mod.py"},
        }]})
        replies = iter([bad, good])
        prompts = []

        def planner(p, g):
            prompts.append(p)
            return next(replies)

        units, topo, calls = propose_dag("Build mod", planner)
        self.assertEqual(calls, 2)
        self.assertEqual(topo, ["u1"])
        self.assertIn("missing required postcondition", prompts[1])


class BlackboardPersistenceTest(unittest.TestCase):
    def test_decision_log_redacts_secrets_and_filters_scope(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bb = ProjectBlackboard(root)
            bb.add_decision(
                "auth.py",
                "Use HMAC token=sk-supersecretvalue999 from /home/alice/key",
                tier="tier2", unit_id="u1")
            bb.add_decision(
                "billing.py", "Store prices in integer yen", tier="tier0")
            raw_jsonl = bb.decisions_path.read_text(encoding="utf-8")
            self.assertNotIn("sk-supersecretvalue999", raw_jsonl)
            self.assertNotIn("/home/alice", raw_jsonl)
            excerpt = bb.relevant_decisions(["billing.py"])
            self.assertIn("integer yen", excerpt)
            self.assertNotIn("HMAC", excerpt)

    def test_artifact_blackboard_passes_sha256_refs_to_dependents(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bb = ProjectBlackboard(root)
            u1 = ProjectUnit(
                "u1", "Gen", "artifact", "emit schema",
                PostconditionSpec(kind="file", target="out.json"),
                rollback_method="file_snapshot")
            u2 = ProjectUnit(
                "u2", "Consume", "artifact", "use schema",
                PostconditionSpec(kind="file", target="done.txt"),
                depends_on=("u1",), rollback_method="file_snapshot")
            bb.register_dag([u1, u2])
            ref = bb.store_artifact("u1", "schema.json", '{"v": 1}')
            self.assertIn("#sha256=", ref)
            deps = bb.dependency_artifacts("u2")
            self.assertEqual(deps, {"u1": [ref]})

    def test_zero_false_success_and_blocked_dependents(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _init_git(root)
            bb = ProjectBlackboard(root)
            u1 = ProjectUnit(
                "u1", "Lying executor", "artifact", "write target.txt",
                PostconditionSpec(kind="file", target="target.txt",
                                  expect="EXPECTED"),
                budget=UnitBudget(max_attempts=2))
            u2 = ProjectUnit(
                "u2", "Dependent", "artifact", "write second.txt",
                PostconditionSpec(kind="file", target="second.txt"),
                depends_on=("u1",))
            bb.register_dag([u1, u2])

            def lying_exec(unit, ctx):
                # Claims ok=True but writes wrong content!
                (ctx.project_root / "target.txt").write_text("WRONG", "utf-8")
                return UnitExecOutcome(ok=True, model_decodes=1)

            summary = ProjectRunner(bb).run_all(lying_exec)
            self.assertFalse(summary["all_verified"])
            self.assertEqual(bb.get_unit("u1").status, "failed")
            self.assertEqual(bb.get_unit("u2").status, "blocked")
            # Wrong file MUST have been rolled back cleanly!
            self.assertFalse((root / "target.txt").exists())


class RealSigkillResumeTest(unittest.TestCase):
    """Acceptance criterion (LARGE-PROJECT.md rung 2 / Handover §6.2):
    Demonstrate real SIGKILL mid-unit, clean git rollback of dirty state,
    skipping already-verified units, and full DAG completion on resume."""

    def test_real_sigkill_mid_unit_and_resume_completion(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _init_git(root)

            # Worker script run in a real child process; kills itself /
            # pauses after dirtying unit u3 so parent can SIGKILL it.
            worker_script = root / "_worker_run.py"
            marker_file = root / ".aios" / "u3_dirty_ready"
            exec_log = root / ".aios" / "exec_log.txt"

            script_code = f"""\
import sys, time
from pathlib import Path
sys.path.insert(0, {str(ROOT)!r})
from aios.blackboard import (
    PostconditionSpec, ProjectBlackboard, ProjectRunner, ProjectUnit,
    UnitExecOutcome,
)

root = Path({str(root)!r})
mode = sys.argv[1]
bb = ProjectBlackboard(root)
units = [
    ProjectUnit("u1", "Create f1", "artifact", "write f1.txt",
                PostconditionSpec(kind="file", target="f1.txt", expect="ok-1"),
                allowed_scope=("f1.txt",)),
    ProjectUnit("u2", "Create f2", "artifact", "write f2.txt",
                PostconditionSpec(kind="file", target="f2.txt", expect="ok-2"),
                allowed_scope=("f2.txt",), depends_on=("u1",)),
    ProjectUnit("u3", "Create f3", "artifact", "write f3.txt",
                PostconditionSpec(kind="file", target="f3.txt", expect="ok-3"),
                allowed_scope=("f3.txt",), depends_on=("u2",)),
    ProjectUnit("u4", "Create f4", "artifact", "write f4.txt",
                PostconditionSpec(kind="file", target="f4.txt", expect="ok-4"),
                allowed_scope=("f4.txt",), depends_on=("u3",)),
]
bb.register_dag(units)

def executor(unit, ctx):
    with Path({str(exec_log)!r}).open("a", encoding="utf-8") as lf:
        lf.write(f"{{mode}}:{{unit.unit_id}}\\n")
        lf.flush()
    if mode == "kill_at_u3" and unit.unit_id == "u3":
        # Corrupt working tree + add untracked junk before SIGKILL!
        (root / "f1.txt").write_text("CORRUPTED BY CRASH", encoding="utf-8")
        (root / "dirty_untracked.tmp").write_text("junk", encoding="utf-8")
        Path({str(marker_file)!r}).write_text("ready", encoding="utf-8")
        time.sleep(30)  # wait to be SIGKILLed
    num = unit.unit_id[1:]
    (root / f"f{{num}}.txt").write_text(f"ok-{{num}}\\n", encoding="utf-8")
    return UnitExecOutcome(ok=True, rule_steps=1)

summary = ProjectRunner(bb).run_all(executor)
print("SUMMARY:" + str(summary["all_verified"]))
"""
            worker_script.write_text(script_code, encoding="utf-8")
            # Commit worker script? No, keep it outside git rollback by
            # placing it in a separate temp dir so git clean doesn't remove it!
            with tempfile.TemporaryDirectory() as script_dir:
                script_path = Path(script_dir) / "worker_run.py"
                script_path.write_text(script_code, encoding="utf-8")
                worker_script.unlink()

                # Phase 1: launch process and SIGKILL it mid-u3!
                proc = subprocess.Popen(
                    [sys.executable, str(script_path), "kill_at_u3"],
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                deadline = time.monotonic() + 15.0
                while not marker_file.exists() and time.monotonic() < deadline:
                    time.sleep(0.05)
                self.assertTrue(marker_file.exists(), "worker did not reach u3")
                os.kill(proc.pid, signal.SIGKILL)
                proc.wait(timeout=10)
                self.assertEqual(proc.returncode, -signal.SIGKILL)

                # Confirm mid-crash dirty state & 'running' status in SQLite!
                self.assertEqual((root / "f1.txt").read_text("utf-8"),
                                 "CORRUPTED BY CRASH")
                self.assertTrue((root / "dirty_untracked.tmp").exists())
                bb_mid = ProjectBlackboard(root)
                self.assertEqual(bb_mid.get_unit("u1").status, "verified")
                self.assertEqual(bb_mid.get_unit("u2").status, "verified")
                self.assertEqual(bb_mid.get_unit("u3").status, "running")
                self.assertEqual(bb_mid.get_unit("u4").status, "pending")

                # Phase 2: resume in a brand-new process!
                proc2 = subprocess.run(
                    [sys.executable, str(script_path), "resume"],
                    capture_output=True, text=True, timeout=20, check=True)
                self.assertIn("SUMMARY:True", proc2.stdout)

                # Verify recovery + zero re-execution of u1/u2 + clean git!
                bb_done = ProjectBlackboard(root)
                s = bb_done.summary()
                self.assertTrue(s["all_verified"])
                self.assertEqual(s["counts"]["verified"], 4)
                self.assertEqual(s["recoveries"], 1)
                self.assertEqual(s["commits"], 4)
                self.assertEqual((root / "f1.txt").read_text("utf-8"), "ok-1\n")
                self.assertFalse((root / "dirty_untracked.tmp").exists())
                for i in range(1, 5):
                    self.assertEqual((root / f"f{i}.txt").read_text("utf-8"),
                                     f"ok-{i}\n")

                ran_lines = exec_log.read_text("utf-8").splitlines()
                # u1 and u2 ran ONLY in phase 1; resume ran ONLY u3 and u4!
                self.assertEqual(
                    ran_lines,
                    ["kill_at_u3:u1", "kill_at_u3:u2", "kill_at_u3:u3",
                     "resume:u3", "resume:u4"])
                subjects = _git_log_subjects(root)
                self.assertTrue(any("aios(u4):" in sub for sub in subjects))
                self.assertEqual(len(subjects), 5)  # init + 4 verified units


class SyntheticMultiUnitProjectTest(unittest.TestCase):
    """15-unit synthetic mixed coding/artifact/verify project running on
    ProjectBlackboard + PracticalOrchestra (LARGE-PROJECT.md rung 2->4)."""

    def test_15_unit_mixed_project_with_tier0_and_7b(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _init_git(root)
            bb = ProjectBlackboard(root)
            bb.add_decision("global", "All modules are stdlib-only Python 3.12",
                            tier="tier0")

            # Seed 3 small buggy modules + tests for coding units
            (root / "csv_mod.py").write_text(
                "def fmt_row(xs):\n    return ','.join(str(x) for x in xs)\n",
                encoding="utf-8")
            (root / "test_csv_mod.py").write_text(
                "import csv, io, unittest\nfrom csv_mod import fmt_row\n"
                "class T(unittest.TestCase):\n"
                "    def test_q(self):\n"
                "        self.assertEqual(next(csv.reader(io.StringIO("
                "fmt_row(['a,b', '\"c\"'])))), ['a,b', '\"c\"'])\n",
                encoding="utf-8")
            (root / "math_mod.py").write_text(
                "def add_one(x):\n    return x\n", encoding="utf-8")
            (root / "test_math_mod.py").write_text(
                "import unittest\nfrom math_mod import add_one\n"
                "class T(unittest.TestCase):\n"
                "    def test_a(self): self.assertEqual(add_one(2), 3)\n",
                encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(["git", "commit", "-m", "seed"], cwd=root,
                           check=True, capture_output=True)

            units = [
                ProjectUnit(
                    "u01-csv", "Fix CSV quoting", "coding",
                    "Fix fmt_row() CSV RFC 4180 quoting so csv.reader passes.",
                    PostconditionSpec(
                        kind="tests",
                        command=(sys.executable, "-m", "unittest",
                                 "test_csv_mod.py")),
                    allowed_scope=("csv_mod.py",)),
                ProjectUnit(
                    "u02-math", "Fix add_one", "coding",
                    "Fix add_one() to return x + 1.",
                    PostconditionSpec(
                        kind="tests",
                        command=(sys.executable, "-m", "unittest",
                                 "test_math_mod.py")),
                    allowed_scope=("math_mod.py",), depends_on=("u01-csv",)),
            ]
            # 12 artifact units + 1 final integration verify unit = 15 total
            prev = "u02-math"
            for i in range(3, 15):
                uid = f"u{i:02d}-art"
                fname = f"art_{i:02d}.txt"
                units.append(ProjectUnit(
                    uid, f"Emit {fname}", "artifact", f"Create {fname}",
                    PostconditionSpec(kind="file", target=fname,
                                      expect=f"unit-{i:02d}"),
                    allowed_scope=(fname,), depends_on=(prev,)))
                prev = uid
            units.append(ProjectUnit(
                "u15-verify", "Full test suite verify", "verify",
                "Run all unit tests across project",
                PostconditionSpec(kind="tests"),
                depends_on=(prev,)))

            bb.register_dag(units)

            def coding_model(prompt, grammar=None):
                if "math_mod.py" in prompt:
                    return ("FILE: math_mod.py\n<<<<<<< SEARCH\n"
                            "    return x\n=======\n"
                            "    return x + 1\n>>>>>>> REPLACE\n<|im_end|>")
                return ""

            orch = PracticalOrchestra(
                loader_3b=lambda: (lambda p, g=None: 'done "ok"'),
                loader_7b=lambda: coding_model,
                loader_coding7b=lambda: coding_model,
            )

            def executor(unit, ctx):
                if unit.kind == "coding":
                    return orch.run_coding(
                        name=unit.unit_id,
                        root=ctx.project_root,
                        task=unit.goal,
                        allowed_files=unit.allowed_scope,
                        verify_cmd=unit.postcondition.command,
                        tier0_templates=True,
                        decisions_context=ctx.decisions_context,
                    )
                if unit.kind == "artifact":
                    fname = unit.allowed_scope[0]
                    num = unit.unit_id[1:3]
                    (ctx.project_root / fname).write_text(
                        f"unit-{num}\n", encoding="utf-8")
                    ref = ctx.blackboard.store_artifact(
                        unit.unit_id, fname, f"unit-{num}\n")
                    return UnitExecOutcome(ok=True, rule_steps=1,
                                           artifact_ref=ref)
                return UnitExecOutcome(ok=True, rule_steps=1)

            summary = ProjectRunner(bb).run_all(executor)
            self.assertTrue(summary["all_verified"])
            self.assertEqual(summary["total_units"], 15)
            self.assertEqual(summary["counts"]["verified"], 15)
            # u01 solved by Tier-0 CSV template (0 decodes), u02 by 7B (1 decode)!
            self.assertEqual(summary["model_decodes"], 1)
            self.assertGreaterEqual(summary["rule_steps"], 14)


if __name__ == "__main__":
    unittest.main()
