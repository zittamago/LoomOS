"""Tests for production PracticalOrchestra (aios/runtime.py) and
production CodingWorker (aios/coding_worker.py)."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "eval"))

try:
    import practical_holdout as ph
except ImportError:  # first-wave merge: holdout suite not included
    ph = None
import run_practical as rp
from aios.coding_worker import (FileSnapshotRollback, GitRollback,
                                apply_patches, match_tier0_template,
                                parse_patches, run_coding_task, verify_repo)
from aios.compositor import MockCompositor
from aios.model import Node
from aios.orchestrator import ApiGuard, OrchestratorConfig, config_from_dict
from aios.runtime import (CallableReset, CompositeReset, FileScopeReset,
                          GsettingsReset, GuiTaskSpec, PROFILE_16GB_IGPU,
                          PROFILE_8GB_SINGLE, PracticalOrchestra, SwapSlot,
                          ban_summary, classify_task, clear_directory)
from aios.verifier import Verdict


class AsymmetricClassifierTest(unittest.TestCase):
    def test_practical_12_tasks_asymmetric_safety(self):
        """Every compound task MUST classify as compound (never simple)."""
        for t in rp.TASKS:
            clf = classify_task(
                t.prompt,
                has_repo=(t.coding is not None),
                has_stage_gate=(t.predicted_check is not None
                                or bool(t.stage_gate_ids)),
            )
            if t.category == "compound":
                self.assertEqual(clf.category, "compound",
                                 f"{t.name} misclassified as {clf.category}")
            elif t.category == "coding":
                self.assertEqual(clf.category, "coding", t.name)
            else:
                self.assertIn(clf.category, ("artifact", "compound"), t.name)

    @unittest.skipUnless(ph is not None, "practical_holdout not in first wave")
    def test_holdout_12_tasks_exact_without_stage_hint(self):
        """Prompt-only classification on unseen holdout tasks."""
        for t in ph.TASKS:
            clf = classify_task(t.prompt, has_repo=(t.coding is not None))
            self.assertEqual(clf.category, t.category,
                             f"{t.name}: got {clf}")

    def test_ambiguous_fails_safe_to_compound(self):
        clf = classify_task("Do the thing in the app.")
        self.assertEqual(clf.category, "compound")
        self.assertEqual(clf.confidence, "failsafe")
        self.assertEqual(clf.router_decodes, 0)

    def test_router_3b_used_only_when_ambiguous_and_unparseable_fails_safe(self):
        calls = []

        def good_router(prompt, grammar=None):
            calls.append(prompt)
            return "simple"

        clf = classify_task("Handle the dialog.", router_model=good_router)
        self.assertEqual(clf.category, "simple")
        self.assertEqual(clf.router_decodes, 1)
        self.assertEqual(len(calls), 1)

        clf_bad = classify_task(
            "Handle the dialog.",
            router_model=lambda p, g=None: "I think maybe forms?")
        self.assertEqual(clf_bad.category, "compound")
        self.assertEqual(clf_bad.confidence, "failsafe")
        self.assertEqual(clf_bad.router_decodes, 1)


class CleanSlateResetTest(unittest.TestCase):
    def test_file_scope_reset_restores_and_cleans_untracked(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.txt").write_text("orig\n", encoding="utf-8")
            reset = FileScopeReset(root)
            (root / "a.txt").write_text("corrupted\n", encoding="utf-8")
            (root / "junk.tmp").write_text("garbage", encoding="utf-8")
            rep = reset.reset()
            self.assertTrue(rep["ok"])
            self.assertEqual((root / "a.txt").read_text("utf-8"), "orig\n")
            self.assertFalse((root / "junk.tmp").exists())

    def test_gsettings_reset_restores_baseline(self):
        store = {("org.gnome.desktop.interface", "color-scheme"): "'default'"}

        class _Proc:
            def __init__(self, rc, out=""):
                self.returncode = rc
                self.stdout = out

        def runner(argv):
            if argv[:2] == ["gsettings", "get"]:
                return _Proc(0, store[(argv[2], argv[3])] + "\n")
            if argv[:2] == ["gsettings", "set"]:
                store[(argv[2], argv[3])] = argv[4]
                return _Proc(0)
            return _Proc(1)

        gs = GsettingsReset(
            [("org.gnome.desktop.interface", "color-scheme")], runner=runner)
        store[("org.gnome.desktop.interface", "color-scheme")] = "'prefer-dark'"
        rep = gs.reset()
        self.assertTrue(rep["ok"])
        self.assertEqual(
            store[("org.gnome.desktop.interface", "color-scheme")],
            "'default'")

    def test_composite_reset_runs_in_order(self):
        order = []
        comp = CompositeReset(
            CallableReset("app", lambda: order.append("app")),
            CallableReset("files", lambda: order.append("files")),
        )
        rep = comp.reset()
        self.assertTrue(rep["ok"])
        self.assertEqual(order, ["app", "files"])


class PracticalOrchestraRuntimeTest(unittest.TestCase):
    def test_compound_routes_7b_first_and_never_loads_3b(self):
        t = next(x for x in rp.TASKS if x.name == "compound-mail-attach-send")
        loads = []
        acts = iter(t.oracle_actions)

        def load_3b():
            loads.append("3b")
            return lambda p, g=None: 'fail "3b must not run on compound"'

        def load_7b():
            loads.append("7b")
            return lambda p, g=None: next(acts)

        orch = PracticalOrchestra(loader_3b=load_3b, loader_7b=load_7b)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            spec = GuiTaskSpec(
                name=t.name,
                prompt=t.prompt,
                make_compositor=lambda: t.make(root),
                verify=lambda c: Verdict(bool(t.check(c, root, [])), "mail"),
                predicted_check=lambda c: bool(t.predicted_check(c, root)),
                stage_gate_ids=t.stage_gate_ids,
            )
            res = orch.run_gui(spec)
        self.assertTrue(res.ok)
        self.assertEqual(loads, ["7b"])
        self.assertEqual(res.segments[0]["label"], "v2-compound7b")
        self.assertEqual(res.segments[0]["model"], "7b")

    def test_artifact_3b_fails_clean_slate_7b_recovers_no_trajectory(self):
        t = next(x for x in rp.TASKS if x.name == "artifact-editor-report")
        seen_7b_prompts = []
        acts_7b = iter(t.oracle_actions)

        def m3b(prompt, grammar=None):
            return 'set t-file "wrong_secret_name.md"\nact b-save'

        def m7b(prompt, grammar=None):
            seen_7b_prompts.append(prompt)
            return next(acts_7b)

        orch = PracticalOrchestra(
            loader_3b=lambda: m3b, loader_7b=lambda: m7b)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            spec = GuiTaskSpec(
                name=t.name,
                prompt=t.prompt,
                make_compositor=lambda: t.make(root),
                verify=lambda c: Verdict(bool(t.check(c, root, [])), "editor"),
                reset_strategy=CallableReset(
                    "clear", lambda: clear_directory(root)),
                rule_layer=False,  # force model path to test retry
            )
            res = orch.run_gui(spec)
            self.assertTrue(res.ok)
            self.assertEqual(res.retries, 1)
            self.assertEqual(res.rollbacks, 1)
            # Corrupt file from 3B must have been cleared on clean-slate!
            self.assertFalse((root / "wrong_secret_name.md").exists())
            self.assertTrue((root / "report.md").exists())
        # Ban summary must NOT leak the failed value!
        self.assertTrue(seen_7b_prompts)
        self.assertIn("Note: a previous attempt from scratch failed",
                      seen_7b_prompts[0])
        self.assertNotIn("wrong_secret_name.md", seen_7b_prompts[0])

    def test_zero_false_success_on_premature_done(self):
        def make():
            return MockCompositor([Node(
                "w", "win", "App", focused=True,
                children=(Node("t1", "txt", "Name", value=""),
                          Node("b1", "btn", "Save")))])

        orch = PracticalOrchestra(
            loader_3b=lambda: (lambda p, g=None: 'done "all good"'),
            loader_7b=lambda: (lambda p, g=None: 'done "all good"'),
        )
        spec = GuiTaskSpec(
            name="false-done-test",
            prompt="Set Name to alice and Save.",
            make_compositor=make,
            verify=lambda c: Verdict(
                c.snapshot().find("t1").value == "alice",
                "gui:t1", "Name not set to alice"),
            max_steps=3,
            rule_layer=False,
        )
        res = orch.run_gui(spec)
        self.assertFalse(res.ok)
        self.assertFalse(res.verdict.ok)
        self.assertIn("Name not set", res.failure_reason)

    def test_swap_slot_tracks_swaps_and_enforces_single_resident(self):
        events = []
        slot = SwapSlot({
            "7b": lambda: (events.append("load-7b") or (lambda p, g=None: "a")),
            "coding7b": lambda: (events.append("load-c7b") or (lambda p, g=None: "b")),
        })
        m7 = slot.model("7b")
        mc = slot.model("coding7b")
        self.assertEqual(events, [])
        m7("p1")
        self.assertEqual(slot.active, "7b")
        self.assertEqual(slot.swap_count, 0)
        mc("p2")
        self.assertEqual(slot.active, "coding7b")
        self.assertEqual(slot.swap_count, 1)
        self.assertEqual(slot.load_counts, {"7b": 1, "coding7b": 1})

    def test_8gb_single_profile_never_loads_7b(self):
        called_7b = []
        t = next(x for x in rp.TASKS if x.name == "artifact-settings-json")
        acts = iter(t.oracle_actions)
        orch = PracticalOrchestra(
            loader_3b=lambda: (lambda p, g=None: next(acts)),
            loader_7b=lambda: (called_7b.append(1) or (lambda p, g=None: "")),
            profile=PROFILE_8GB_SINGLE,
        )
        self.assertIsNone(orch.slot_7b)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            spec = GuiTaskSpec(
                name=t.name, prompt=t.prompt,
                make_compositor=lambda: t.make(root),
                verify=lambda c: Verdict(bool(t.check(c, root, [])), "json"),
            )
            res = orch.run_gui(spec)
        self.assertTrue(res.ok)
        self.assertEqual(called_7b, [])


class CodingWorkerTest(unittest.TestCase):
    def test_apply_patches_forbids_test_files_and_path_traversal(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "app.py").write_text("x = 1\n", encoding="utf-8")
            (root / "test_app.py").write_text("assert True\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                apply_patches(root, [("test_app.py", "True", "False")],
                              {"app.py", "test_app.py"}, forbid_tests=True)
            with self.assertRaises(ValueError):
                apply_patches(root, [("../escape.py", "a", "b")],
                              {"../escape.py"})

    @unittest.skipUnless(ph is not None, "practical_holdout not in first wave")
    def test_tier0_templates_solve_csv_quoting_and_holdouts_zero_decodes(self):
        """Generalizable Tier-0 AST templates solve BOTH original
        csv-quoting/mutable-default AND unseen holdout csv/list-default
        at 0 model decodes, verified by real unittest."""
        targets = [
            next(t for t in rp.TASKS if t.name == "coding-csv-quoting"),
            next(t for t in rp.TASKS if t.name == "coding-mutable-default-cache"),
            next(t for t in ph.TASKS if t.name == "holdout-coding-multi-csv-export"),
            next(t for t in ph.TASKS if t.name == "holdout-coding-mutable-tag-list"),
        ]
        for t in targets:
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                for rel, content in t.coding.files.items():
                    (root / rel).write_text(content, encoding="utf-8")

                def must_not_call(prompt, grammar=None):
                    raise AssertionError(f"model called on {t.name}")

                res = run_coding_task(
                    root, t.prompt, must_not_call,
                    task_id=t.name, issue=t.coding.issue,
                    require_initial_fail=True, tier0_templates=True)
                self.assertTrue(res.ok, f"{t.name} failed: {res.failure_reason}")
                self.assertEqual(res.model_decodes, 0, t.name)
                self.assertEqual(res.rule_steps, 1, t.name)
                ok_v, _, _ = verify_repo(root)
                self.assertTrue(ok_v, t.name)

    @unittest.skipUnless(ph is not None, "practical_holdout not in first wave")
    def test_tier0_does_not_falsely_fire_on_logic_bugs(self):
        for name in ("holdout-coding-rate-window-boundary",
                     "holdout-coding-duration-parse"):
            t = next(x for x in ph.TASKS if x.name == name)
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                for rel, content in t.coding.files.items():
                    (root / rel).write_text(content, encoding="utf-8")
                hit = match_tier0_template(
                    root, [f for f in t.coding.files
                           if not f.startswith("test_")],
                    t.prompt, t.coding.issue, "AssertionError")
                self.assertIsNone(hit, f"unexpected tier0 hit on {name}")

    @unittest.skipUnless(ph is not None, "practical_holdout not in first wave")
    def test_local_only_never_calls_advisor_while_hybrid_rescues(self):
        t = next(x for x in ph.TASKS
                 if x.name == "holdout-coding-rate-window-boundary")
        advisor_calls = []

        def fake_advisor(prompt):
            advisor_calls.append(prompt)
            return ("Root cause: off-by-one <= instead of <.\n"
                    "Files to touch: limiter.py\n"
                    "Steps: change <= limit to < limit.")

        def model_needs_memo(prompt, grammar=None):
            if "Advisor memo:" in prompt:
                return t.coding.oracle_patch + "<|im_end|>"
            return "no patch"

        # 1. local_only: advisor MUST NOT be called!
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for rel, content in t.coding.files.items():
                (root / rel).write_text(content, encoding="utf-8")
            res_local = run_coding_task(
                root, t.prompt, model_needs_memo,
                task_id=t.name, issue=t.coding.issue,
                orchestrator_config=OrchestratorConfig(mode="local_only"),
                advisor_callable=fake_advisor,
                confirm_callable=lambda s: True,
            )
            self.assertFalse(res_local.ok)
            self.assertEqual(advisor_calls, [])
            self.assertEqual(res_local.advisor_calls, 0)

        # 2. hybrid_minimal + confirm: advisor rescues on post-advisor attempt!
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for rel, content in t.coding.files.items():
                (root / rel).write_text(content, encoding="utf-8")
            cfg = config_from_dict({
                "mode": "hybrid_minimal",
                "api_guard": {"require_confirm": True},
            })
            res_hyb = run_coding_task(
                root, t.prompt, model_needs_memo,
                task_id=t.name, issue=t.coding.issue,
                orchestrator_config=cfg,
                api_guard=ApiGuard(cfg, today="2026-12-17"),
                advisor_callable=fake_advisor,
                confirm_callable=lambda s: True,
            )
            self.assertTrue(res_hyb.ok)
            self.assertEqual(len(advisor_calls), 1)
            self.assertEqual(res_hyb.advisor_calls, 1)
            self.assertEqual(res_hyb.advisor_status, "memo")

    def test_git_rollback_restores_repo_between_attempts(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            subprocess.run(["git", "init"], cwd=root, check=True,
                           capture_output=True)
            subprocess.run(["git", "config", "user.name", "T"], cwd=root,
                           check=True)
            subprocess.run(["git", "config", "user.email", "t@t"], cwd=root,
                           check=True)
            (root / "m.py").write_text("def f():\n    return 1\n",
                                       encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=root, check=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=root,
                           check=True, capture_output=True)
            rb = GitRollback(root)
            (root / "m.py").write_text("broken\n", encoding="utf-8")
            (root / "untracked.txt").write_text("junk", encoding="utf-8")
            rb.restore()
            self.assertEqual((root / "m.py").read_text("utf-8"),
                             "def f():\n    return 1\n")
            self.assertFalse((root / "untracked.txt").exists())


if __name__ == "__main__":
    unittest.main()
