import json, tempfile, unittest
from pathlib import Path
from aios.orchestrator import (ApiGuard, ConfigError, TaskState,
                               _yaml_to_dict, compress_context,
                               config_from_dict, error_core, load_config,
                               plan_fallback_14b, redact, repo_map_excerpt,
                               request_advice, route, validate_memo)

ROOT = Path(__file__).resolve().parent.parent
MEMO = ("Root cause: rev check uses stale snapshot. "
        "Files to touch: aios/agent.py. "
        "Steps: 1. re-read snapshot before apply. "
        "2. add regression test.")


def cfg(mode="hybrid_minimal", **guard):
    g = {"require_confirm": False}
    g.update(guard)
    return config_from_dict({"mode": mode, "api_guard": g})


class ConfigTest(unittest.TestCase):
    def test_example_yaml_loads(self):
        c = load_config(ROOT / "orchestrator.yaml")
        self.assertEqual(c.mode, "hybrid_minimal")
        self.assertEqual(c.local.max_local_retries, 3)
        self.assertEqual(c.api_guard.max_output_tokens, 400)
        self.assertIn("rollback_after_max_retries",
                      c.api_guard.triggers)

    def test_fallback_yaml_parser(self):
        data = _yaml_to_dict((ROOT / "orchestrator.yaml")
                             .read_text(encoding="utf-8"))
        c = config_from_dict(data)
        self.assertEqual(c.mode, "hybrid_minimal")
        self.assertTrue(c.api_guard.compress_before_send)
        self.assertEqual(c.api_guard.triggers,
                         ("rollback_after_max_retries",
                          "explicit_cli_flag"))

    def test_local_only_forces_api_off(self):
        c = config_from_dict({"mode": "local_only",
                              "api_guard": {"enabled": True}})
        self.assertFalse(c.api_enabled)

    def test_rejects_bad_mode_unknown_keys_and_triggers(self):
        for bad in ({"mode": "yolo"},
                    {"mode": "hybrid_minimal", "evil": 1},
                    {"api_guard": {"triggers": ["whenever"]}},
                    {"local": {"max_local_retries": 0}}):
            with self.assertRaises(ConfigError):
                config_from_dict(bad)


class RoutingTest(unittest.TestCase):
    def test_tiers(self):
        c = cfg()
        self.assertEqual(route(c, TaskState(
            deterministic_possible=True)).tier, 0)
        self.assertEqual(route(c, TaskState(kind="gui")).tier, 1)
        self.assertEqual(route(c, TaskState(kind="code")).tier, 2)
        stuck = TaskState(local_retries_failed=3, rolled_back=True)
        d = route(c, stuck)
        self.assertEqual((d.tier, d.action, d.trigger),
                         (3, "advisor", "rollback_after_max_retries"))
        # No rollback yet -> no advisor, back to worker.
        d = route(c, TaskState(local_retries_failed=3))
        self.assertEqual(d.action, "worker")

    def test_local_only_stuck_swaps_14b(self):
        d = route(cfg("local_only"),
                  TaskState(local_retries_failed=3, rolled_back=True))
        self.assertEqual(d.action, "fallback_14b")
        plan = plan_fallback_14b(cfg("local_only"))
        self.assertTrue(plan.fits_16gb)
        self.assertIn("llama-swap", plan.steps[0])

    def test_explicit_flag_and_architect(self):
        d = route(cfg(), TaskState(explicit_api_flag=True))
        self.assertEqual(d.trigger, "explicit_cli_flag")
        d = route(cfg("local_only"),
                  TaskState(explicit_api_flag=True))
        self.assertNotEqual(d.action, "advisor")
        d = route(cfg("api_architect"), TaskState(kind="plan"))
        self.assertEqual(d.trigger, "architect_plan")


class GuardTest(unittest.TestCase):
    def test_local_only_denied(self):
        g = ApiGuard(cfg("local_only"))
        d = g.check(trigger="rollback_after_max_retries",
                    task_id="t1", est_input_tokens=100)
        self.assertFalse(d.allowed)

    def test_trigger_and_flag_rules(self):
        g = ApiGuard(cfg())
        self.assertFalse(g.check(trigger="architect_plan",
                                 task_id="t", est_input_tokens=10)
                         .allowed)
        self.assertFalse(g.check(trigger="explicit_cli_flag",
                                 task_id="t", est_input_tokens=10)
                         .allowed)
        self.assertTrue(g.check(trigger="explicit_cli_flag",
                                task_id="t", est_input_tokens=10,
                                explicit_flag=True).allowed)

    def test_per_task_cap_and_daily_budget_persist(self):
        with tempfile.TemporaryDirectory() as td:
            state = Path(td) / "guard.json"
            c = cfg(daily_input_token_budget=1000)
            g = ApiGuard(c, state, today="2026-12-16")
            g.record(task_id="t1", input_tokens=900, output_tokens=100)
            # Same task: cap 1.
            self.assertFalse(g.check(
                trigger="rollback_after_max_retries", task_id="t1",
                est_input_tokens=10).allowed)
            # New task but would exceed daily budget.
            self.assertFalse(g.check(
                trigger="rollback_after_max_retries", task_id="t2",
                est_input_tokens=200).allowed)
            # Persisted across instances; next day resets.
            g2 = ApiGuard(c, state, today="2026-12-16")
            self.assertEqual(g2.used_input_tokens, 900)
            g3 = ApiGuard(c, state, today="2026-12-17")
            self.assertEqual(g3.used_input_tokens, 0)
            self.assertEqual(json.loads(state.read_text())["calls"], 1)

    def test_circuit_breaker_effective_mode(self):
        c = cfg(daily_input_token_budget=100)
        g = ApiGuard(c, today="2026-12-16")
        self.assertEqual(g.effective_mode(), "hybrid_minimal")
        g.record(task_id="t", input_tokens=100, output_tokens=10)
        self.assertEqual(g.effective_mode(), "local_only")


class CompressTest(unittest.TestCase):
    def test_error_core_and_repo_excerpt(self):
        log = "\n".join([f"line {i}" for i in range(50)]
                        + ["Traceback ...",
                           "ValueError: bad token in parser.py"])
        core = error_core(log)
        self.assertIn("ValueError", core)
        self.assertLessEqual(len(core.splitlines()), 3)
        excerpt = repo_map_excerpt(
            "parser.py: parse()\nother.py: x()\nui.py: draw()",
            "fix parser", log)
        self.assertIn("parser.py", excerpt)
        self.assertNotIn("other.py", excerpt)

    def test_cap_redaction_and_attempt_limit(self):
        ctx = compress_context(
            "fix it api_key=sk-secretvalue123",
            error_log="Error: boom " * 2000,
            failed_attempts=["a", "b", "c", "d"],
            max_input_tokens=200)
        self.assertLessEqual(ctx.est_input_tokens, 200)
        self.assertNotIn("sk-secretvalue123", ctx.text)
        self.assertNotIn("\n4. d", ctx.text)
        self.assertIn("bad token in", redact("bad token in parser"))

    def test_summarizer_optional_and_capped(self):
        ctx = compress_context("task " * 100, max_input_tokens=50,
                               summarizer=lambda t: "short summary")
        self.assertEqual(ctx.text, "short summary")
        ctx = compress_context("task", max_input_tokens=50,
                               summarizer=lambda t: "word " * 500)
        self.assertLessEqual(ctx.est_input_tokens, 50)


class MemoTest(unittest.TestCase):
    def test_valid_memo(self):
        m = validate_memo(MEMO)
        self.assertTrue(m.ok)
        self.assertEqual(len(m.sections), 3)

    def test_rejects_code_patch_and_long(self):
        code = MEMO + "\n```python\n" + "x = 1\n" * 20 + "```"
        self.assertFalse(validate_memo(code).ok)
        self.assertFalse(validate_memo(
            MEMO + "\n<<<<<<< SEARCH\nold\n=======\nnew\n>>>>>>>").ok)
        self.assertFalse(validate_memo("word " * 500).ok)
        self.assertFalse(validate_memo("just do it").ok)
        # Short signature block is allowed.
        sig = MEMO + "\n```python\ndef f(x: int) -> int: ...\n```"
        self.assertTrue(validate_memo(sig).ok)


class AdviceTest(unittest.TestCase):
    def test_round_trip_and_recording(self):
        c = cfg()
        g = ApiGuard(c, today="2026-12-16")
        seen = {}
        r = request_advice(
            c, g, task_id="t1", task="fix parser",
            trigger="rollback_after_max_retries",
            error_log="ValueError: boom",
            api_callable=lambda text: seen.setdefault("t", text)
            or MEMO)
        self.assertEqual(r.status, "memo")
        self.assertIn("ERROR (core)", seen["t"])
        self.assertGreater(g.used_input_tokens, 0)
        # Second call same task denied by cap.
        r2 = request_advice(
            c, g, task_id="t1", task="fix parser",
            trigger="rollback_after_max_retries",
            api_callable=lambda text: MEMO)
        self.assertEqual(r2.status, "denied")

    def test_confirm_gate_spends_nothing(self):
        c = cfg(require_confirm=True)
        g = ApiGuard(c, today="2026-12-16")
        calls = []
        r = request_advice(
            c, g, task_id="t", task="x",
            trigger="rollback_after_max_retries",
            api_callable=lambda text: calls.append(text) or MEMO)
        self.assertEqual(r.status, "needs_confirm")
        self.assertEqual(calls, [])
        self.assertEqual(g.used_input_tokens, 0)
        r = request_advice(
            c, g, task_id="t", task="x",
            trigger="rollback_after_max_retries",
            api_callable=lambda text: MEMO,
            confirm=lambda summary: summary["est_input_tokens"] > 0)
        self.assertEqual(r.status, "memo")

    def test_invalid_memo_still_recorded(self):
        c = cfg()
        g = ApiGuard(c, today="2026-12-16")
        r = request_advice(
            c, g, task_id="t", task="x",
            trigger="rollback_after_max_retries",
            api_callable=lambda text: "word " * 500)
        self.assertEqual(r.status, "invalid_memo")
        self.assertGreater(g.used_input_tokens, 0)


if __name__ == "__main__":
    unittest.main()
