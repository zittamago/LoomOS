"""Unit tests for LoomOS task-aware local AI auto-router (3B <-> 9B-fast <-> 9B-think)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aios.auto_router import AutoModelRouter, RouterConfig, SwitchableLlama9B, classify_task_route, sanitize_text
from aios.compositor import MockCompositor
from aios.model import Node


class _FakeSwitchable9B:
    def __init__(self, handler):
        self.enable_thinking = False
        self.last_reasoning = ""
        self.calls = []
        self._handler = handler

    def __call__(self, prompt: str, grammar=None) -> str:
        use_think = False if grammar else self.enable_thinking
        self.calls.append({"thinking": use_think, "grammar": bool(grammar)})
        if use_think:
            self.last_reasoning = "Step 1: analyze failure root cause..."
        else:
            self.last_reasoning = ""
        return self._handler(prompt, grammar, use_think)

    def close(self):
        pass


class _Fake3B:
    def __init__(self, replies):
        self._replies = iter(replies)
        self.calls = 0

    def __call__(self, prompt: str, grammar=None) -> str:
        self.calls += 1
        return next(self._replies)

    def close(self):
        pass


class TestClassifyTaskRoute(unittest.TestCase):
    def test_routes_by_situation(self):
        # 1. General quick question -> 9b-fast
        r1 = classify_task_route("Waylandとは何ですか？")
        self.assertEqual((r1.route, r1.initial_slot, r1.initial_thinking), ("chat_fast", "9b", False))

        # 2. Deep architecture / root-cause -> 9b-think
        r2 = classify_task_route("LoomOSのメモリ管理アーキテクチャのトレードオフを設計して")
        self.assertEqual((r2.route, r2.initial_slot, r2.initial_thinking), ("chat_think", "9b", True))

        # 3. Repo provided -> coding on 9b-fast with auto-escalation to 9b-think
        r3 = classify_task_route("Implement add_expense", repo_path="/tmp/repo")
        self.assertEqual((r3.route, r3.initial_slot, r3.initial_thinking, r3.escalate_thinking),
                         ("coding", "9b", False, True))

        # 4. Simple single-target GUI task -> 3b-gui first with 9b escalation
        r4 = classify_task_route("Turn on Bounce Keys in Settings", has_gui_target=True)
        self.assertEqual((r4.route, r4.initial_slot, r4.escalate_slot), ("gui_simple", "3b", "9b"))

        # 5. Multi-step compound GUI task -> 9b-fast planner -> SwapSlot -> 3b
        r5 = classify_task_route(
            "Enter 'Laptop Stand' in Description, enter '4500' in Amount, "
            "select 'Tools' in Category, check 'Tax Deductible', click 'Add Expense', and click 'Export Report'.",
            has_gui_target=True,
        )
        self.assertEqual((r5.route, r5.initial_slot, r5.initial_thinking), ("gui_compound", "9b", False))

    def test_japanese_gui_and_forced_modes(self):
        # Single Japanese setting toggle stays on 3b-gui first
        rj1 = classify_task_route("設定を開いてバウンスキーをオンにして", has_gui_target=True)
        self.assertEqual((rj1.route, rj1.initial_slot), ("gui_simple", "3b"))

        # Multi-step Japanese form workflow routes to 9b-fast planner -> 3b
        rj2 = classify_task_route(
            "Descriptionに'Stand'を入力して、Add Expenseを押して、Export Reportを押して",
            has_gui_target=True,
        )
        self.assertEqual((rj2.route, rj2.initial_slot, rj2.initial_thinking), ("gui_compound", "9b", False))

        # Forced modes override auto heuristics
        self.assertEqual(classify_task_route("hi", force_mode="3b").initial_slot, "3b")
        self.assertEqual(classify_task_route("アーキテクチャを設計して", force_mode="9b-fast").initial_thinking, False)
        self.assertEqual(classify_task_route("hello", force_mode="9b-think").initial_thinking, True)


class TestAutoModelRouterTransitions(unittest.TestCase):
    def test_zero_reload_switch_between_9b_fast_and_9b_think(self):
        srv9 = _FakeSwitchable9B(lambda p, g, t: "deep-answer" if t else "fast-answer")
        with AutoModelRouter(loaders={"9b": lambda: srv9, "3b": lambda: _Fake3B([])}) as router:
            o1 = router.run("こんにちは、一言で挨拶して")
            o2 = router.run("根本原因をアーキテクチャ視点で比較検討して")
            self.assertTrue(o1.ok and o2.ok)
            self.assertEqual(o1.answer, "fast-answer")
            self.assertEqual(o2.answer, "deep-answer")
            self.assertFalse(o1.thinking_used)
            self.assertTrue(o2.thinking_used)
            # Zero swaps between 9b-fast and 9b-think (same server instance!)
            self.assertEqual(router.slot.swap_count, 0)
            self.assertEqual(router.slot.load_counts["9b"], 1)

    def test_coding_auto_upgrades_from_9b_fast_to_9b_think_on_retry_with_zero_swap(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "math_mod.py").write_text("def mul(a, b):\n    raise NotImplementedError\n", encoding="utf-8")
            (root / "test_math_mod.py").write_text(
                "import unittest\nfrom math_mod import mul\n"
                "class T(unittest.TestCase):\n    def test_mul(self): self.assertEqual(mul(6, 7), 42)\n",
                encoding="utf-8",
            )
            def _handler(prompt, grammar, thinking):
                if not thinking:
                    # Attempt 1 (9b-fast): returns buggy code -> triggers test failure
                    return "FILE: math_mod.py\n<<<<<<< SEARCH\n    raise NotImplementedError\n=======\n    return a + b\n>>>>>>> REPLACE\n"
                # Attempt 2 (auto 9b-think): fixes bug!
                return "FILE: math_mod.py\n<<<<<<< SEARCH\n    return a + b\n=======\n    return a * b\n>>>>>>> REPLACE\n"

            srv9 = _FakeSwitchable9B(_handler)
            with AutoModelRouter(loaders={"9b": lambda: srv9, "3b": lambda: _Fake3B([])}) as router:
                out = router.run("Implement mul(a, b)", repo_path=root)
                self.assertTrue(out.ok)
                self.assertTrue(out.escalated)
                self.assertTrue(out.thinking_used)
                self.assertEqual(out.decodes_9b_fast, 1)
                self.assertEqual(out.decodes_9b_think, 1)
                self.assertEqual(router.slot.swap_count, 0)

    def test_gui_simple_stays_on_3b_and_compound_swaps_9b_to_3b(self):
        win = Node("w1", "win", "App", focused=True, children=(
            Node("t1", "txt", "Description", value=""),
            Node("c1", "chk", "Bounce Keys", checked=False),
            Node("b1", "btn", "Add Expense"),
            Node("b2", "btn", "Export Report"),
        ))
        pressed = []
        comp = MockCompositor([win], on_act=lambda _c, n: pressed.append(n.id))

        plan_json = json.dumps({
            "subgoals": [
                {"task": "Enter 'Stand' in Description", "gate": ["b1", "b2"]},
                {"task": "Click 'Add Expense'", "gate": ["b2"]},
                {"task": "Click 'Export Report'", "gate": []},
            ]
        })
        srv9 = _FakeSwitchable9B(lambda p, g, t: plan_json)
        m3_simple = _Fake3B(['chk c1 on', 'done "enabled"'])
        m3_compound = _Fake3B(['set t1 "Stand"', 'done "entered"', 'act b1', 'done "added"', 'act b2', 'done "exported"'])
        m3_pool = iter([m3_simple, m3_compound])

        with AutoModelRouter(loaders={"9b": lambda: srv9, "3b": lambda: next(m3_pool)}) as router:
            # 1) Simple GUI -> runs on 3B ONLY (9B never loaded!)
            o_simple = router.run(
                "Turn on Bounce Keys",
                compositor=comp,
                verify_gui=lambda s: any(n.id == "c1" and n.checked for n in s.windows[0].walk()),
            )
            self.assertTrue(o_simple.ok)
            self.assertEqual(o_simple.route.route, "gui_simple")
            self.assertEqual(router.slot.load_counts["9b"], 0)
            self.assertEqual(router.slot.load_counts["3b"], 1)

            # 2) Compound GUI -> auto swaps 3B -> 9B (GBNF planner) -> SwapSlot -> 3B (operator)!
            o_comp = router.run(
                "Enter 'Stand' in Description, click 'Add Expense', and click 'Export Report'.",
                compositor=comp,
                verify_gui=lambda s: (
                    "b1" in pressed and "b2" in pressed
                    and any(n.id == "t1" and n.value == "Stand" for n in s.windows[0].walk())
                ),
            )
            self.assertTrue(o_comp.ok)
            self.assertEqual(o_comp.route.route, "gui_compound")
            self.assertEqual(o_comp.decodes_9b_fast, 1)
            self.assertGreaterEqual(o_comp.decodes_3b, 3)
            self.assertEqual(router.slot.swap_count, 2)  # 3b -> 9b -> 3b
            self.assertFalse(o_comp.false_success)

    def test_gui_simple_auto_escalates_to_9b_planner_on_3b_failure(self):
        win = Node("w1", "win", "App", focused=True, children=(
            Node("t1", "txt", "Description", value=""),
            Node("b1", "btn", "Save"),
        ))
        saved = []
        comp = MockCompositor([win], on_act=lambda _c, n: saved.append(n.id))

        plan_json = json.dumps({
            "subgoals": [
                {"task": "Enter 'Note' in Description", "gate": ["b1"]},
                {"task": "Click 'Save'", "gate": []},
            ]
        })
        srv9 = _FakeSwitchable9B(lambda p, g, t: plan_json)
        # First 3B attempt stalls/fails cleanly -> triggers auto-escalation to 9B planner -> second 3B succeeds!
        m3_fail = _Fake3B(['wait 50', 'wait 50', 'fail "unsure"'])
        m3_ok = _Fake3B(['set t1 "Note"', 'done "entered"', 'act b1', 'done "saved"'])
        m3_pool = iter([m3_fail, m3_ok])

        with AutoModelRouter(loaders={"9b": lambda: srv9, "3b": lambda: next(m3_pool)}) as router:
            out = router.run(
                "Turn on Note mode",  # classified gui_simple -> tries 3B first
                compositor=comp,
                max_gui_steps=2,
                verify_gui=lambda s: (
                    "b1" in saved
                    and any(n.id == "t1" and n.value == "Note" for n in s.windows[0].walk())
                ),
            )
            self.assertTrue(out.ok)
            self.assertTrue(out.escalated)
            self.assertEqual(out.decodes_9b_fast, 1)
            self.assertEqual(out.decodes_9b_think, 0)
            self.assertEqual(router.slot.swap_count, 2)  # 3b -> 9b -> 3b
            self.assertFalse(out.false_success)

    def test_switchable_9b_forces_thinking_off_when_gbnf_grammar_present(self):
        captured = []

        class _FakeResp:
            def __init__(self, payload):
                self._b = json.dumps(payload).encode("utf-8")
            def read(self):
                return self._b
            def __enter__(self):
                return self
            def __exit__(self, *_a):
                return False

        def _fake_urlopen(req, timeout=600):
            body = json.loads(req.data.decode("utf-8"))
            captured.append(body)
            return _FakeResp({
                "choices": [{"message": {"content": "ok", "reasoning_content": ""}}]
            })

        srv = SwitchableLlama9B(RouterConfig())
        srv.enable_thinking = True
        with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            srv("design question", None)
            srv("plan json", 'root ::= "{}"')

        self.assertTrue(captured[0]["chat_template_kwargs"]["enable_thinking"])
        self.assertFalse(captured[1]["chat_template_kwargs"]["enable_thinking"])
        self.assertEqual(captured[1]["grammar"], 'root ::= "{}"')
        self.assertEqual((srv.think_calls, srv.fast_calls), (1, 1))

    def test_sanitize_text_strips_lone_surrogates_and_avoids_llama_http_400(self):
        broken = "日本語\udce7入力をデフォルトにもどして"
        self.assertEqual(sanitize_text(broken), "日本語入力をデフォルトにもどして")

        captured_raw = []

        class _FakeResp:
            def read(self):
                return json.dumps({"choices": [{"message": {"content": "ok", "reasoning_content": ""}}]}).encode("utf-8")
            def __enter__(self):
                return self
            def __exit__(self, *_a):
                return False

        def _fake_urlopen(req, timeout=600):
            captured_raw.append(req.data.decode("utf-8"))
            return _FakeResp()

        srv = SwitchableLlama9B(RouterConfig())
        with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            out = srv(broken, None)

        self.assertEqual(out, "ok")
        self.assertNotIn("\\udc", captured_raw[0].lower())
        parsed = json.loads(captured_raw[0])
        self.assertEqual(parsed["messages"][-1]["content"], "日本語入力をデフォルトにもどして")

    def test_gui_prompt_without_compositor_falls_back_gracefully_in_auto_mode(self):
        srv9 = _FakeSwitchable9B(lambda p, g, t: "GUI未起動のため手順を案内します。")
        with AutoModelRouter(loaders={"9b": lambda: srv9, "3b": lambda: _Fake3B([])}) as router:
            out = router.run("設定でバウンスキーをオンにして", compositor=None)
            self.assertTrue(out.ok)
            self.assertEqual(out.route.route, "chat_fast")
            self.assertEqual(out.decodes_9b_fast, 1)
            self.assertFalse(out.false_success)
            self.assertTrue(any("no_gui_compositor" in e for e in out.errors))


if __name__ == "__main__":
    unittest.main()
