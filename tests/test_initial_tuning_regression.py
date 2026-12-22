"""10-scenario regression test suite for LoomOS initial tuning (model-free, deterministic)."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aios.auto_router import (
    AutoModelRouter,
    ConversationMemory,
    RouterConfig,
    SwitchableLlama9B,
    classify_task_route,
)
from aios.compositor import MockCompositor
from aios.gbnf import validate_grammar
from aios.loomos import _confirm_and_apply_fix
from aios.model import Node
from aios.os_env import (
    EnvProfile,
    apply_and_verify_fix,
    build_system_prompt,
    detect_kana_or_nicola_garble,
    normalize_gsettings_val,
    os_diag_grammar,
    os_fix_grammar,
    run_readonly_diag,
)
from aios.serialize import estimate_tokens


class _ChatCapableFake9B:
    """Fake 9B server supporting .chat(messages, ...) like SwitchableLlama9B."""

    def __init__(self, handler):
        self.enable_thinking = False
        self.system_prompt = ""
        self.last_reasoning = ""
        self.calls: list[dict] = []
        self._handler = handler

    def chat(self, messages, grammar=None, *, thinking=None, max_tokens=None) -> str:
        use_think = False if grammar else (self.enable_thinking if thinking is None else bool(thinking))
        self.calls.append({
            "messages": list(messages),
            "grammar": grammar,
            "thinking": use_think,
            "max_tokens": max_tokens,
        })
        self.last_reasoning = "bounded reasoning..." if use_think else ""
        return self._handler(messages, grammar, use_think, max_tokens)

    def __call__(self, prompt: str, grammar=None, *, thinking=None, max_tokens=None) -> str:
        msgs = []
        if self.system_prompt:
            msgs.append({"role": "system", "content": self.system_prompt})
        msgs.append({"role": "user", "content": prompt})
        return self.chat(msgs, grammar=grammar, thinking=thinking, max_tokens=max_tokens)

    def close(self) -> None:
        pass


class _Fake3B:
    def __init__(self, replies):
        self._replies = iter(replies)
        self.calls = 0

    def __call__(self, prompt: str, grammar=None) -> str:
        self.calls += 1
        return next(self._replies)

    def close(self) -> None:
        pass


class TestPromptGrammarAndMemory(unittest.TestCase):
    def test_system_prompt_under_200_tokens(self):
        env = EnvProfile(
            os_name="Fedora 45 (Workstation)",
            de="GNOME",
            session="wayland",
            locale="ja_JP.UTF-8",
            ime_sources="[('xkb', 'jp'), ('ibus', 'anthy')]",
            anthy_typing_method="uint32 0",
        )
        sp = build_system_prompt(env)
        self.assertLessEqual(estimate_tokens(sp), 200)
        ascii_c = sum(1 for c in sp if ord(c) < 128)
        bpe_est = ascii_c / 3.8 + (len(sp) - ascii_c) / 1.4
        self.assertLessEqual(bpe_est, 200.0)
        self.assertIn("Fedora 45", sp)
        self.assertIn("typing_method=0[Romaji]", sp)
        self.assertIn("false_success=0", sp)

    def test_gsettings_normalization_and_nicola_garble_detector(self):
        self.assertEqual(normalize_gsettings_val("uint32 2"), "2")
        self.assertEqual(normalize_gsettings_val("'anthy'"), "anthy")
        hint = detect_kana_or_nicola_garble("こんにちはがきつめめめくさくはうとなっています")
        self.assertIn("NICOLA", hint)
        self.assertIn("typing-method=2", hint)
        # Even cold (without prior turns), NICOLA garble routes to os_diagnose_and_fix
        r = classify_task_route("こんにちはがきつめめめくさくはうとなっています")
        self.assertEqual(r.route, "os_diagnose_and_fix")

    def test_os_gbnf_grammars_are_valid(self):
        dg = os_diag_grammar()
        fg = os_fix_grammar()
        self.assertEqual(validate_grammar(dg), [])
        self.assertEqual(validate_grammar(fg), [])
        # Enum values must be JSON-quoted strings so llama-server emits valid JSON
        self.assertIn('"\\"ime_status\\""', dg)
        self.assertIn('"\\"anthy_romaji\\""', fg)
        self.assertIn('"\\"none\\""', fg)

    def test_conversation_memory_bounds_and_zero_llm_compression(self):
        mem = ConversationMemory(max_turns=4, max_history_tokens=600)
        for i in range(6):
            mem.add(f"質問{i}: 日本語入力の設定確認", f"回答{i}: 確認しました", route="chat_fast")
        self.assertEqual(len(mem.turns), 4)
        self.assertEqual(len(mem.summary_lines), 2)
        msgs = mem.build_messages("FIXED_SYS", "最新質問")
        self.assertEqual(msgs[0], {"role": "system", "content": "FIXED_SYS"})
        self.assertIn("[過去の会話要約]", msgs[1]["content"])
        self.assertEqual(msgs[-1]["content"], "最新質問")

    def test_switchable_9b_chat_sends_cache_prompt_and_forces_thinking_off_with_grammar(self):
        captured = []

        class _FakeResp:
            def read(self):
                return json.dumps({
                    "choices": [{"message": {"content": '{"tools":["ime_status"],"reason":"ime"}', "reasoning_content": ""}}]
                }).encode("utf-8")

            def __enter__(self):
                return self

            def __exit__(self, *_a):
                return False

        def _fake_urlopen(req, timeout=600):
            captured.append(json.loads(req.data.decode("utf-8")))
            return _FakeResp()

        srv = SwitchableLlama9B(RouterConfig())
        srv.enable_thinking = True
        with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            srv.chat(
                [{"role": "system", "content": "SYS"}, {"role": "user", "content": "hi"}],
                grammar=os_diag_grammar(),
                max_tokens=80,
            )
        self.assertTrue(captured[0]["cache_prompt"])
        self.assertFalse(captured[0]["chat_template_kwargs"]["enable_thinking"])
        self.assertEqual(captured[0]["max_tokens"], 80)


class TestTenRegressionScenarios(unittest.TestCase):
    def _make_ime_runner(self, initial_method: str = "uint32 2", *, fail_verify: bool = False):
        state = {"typing-method": initial_method, "mutated": []}

        def _runner(argv: list[str], timeout: float):
            if argv[:2] == ["gsettings", "get"] and argv[-1] == "typing-method":
                return 0, state["typing-method"], ""
            if argv[:2] == ["gsettings", "set"] and argv[3] == "typing-method":
                state["mutated"].append(list(argv))
                if not fail_verify:
                    state["typing-method"] = f"uint32 {argv[4]}"
                return 0, "", ""
            if argv[:2] == ["gsettings", "get"] and argv[-1] == "sources":
                return 0, "[('xkb', 'jp'), ('ibus', 'anthy')]", ""
            if argv[:2] == ["gsettings", "get"] and argv[-1] == "mru-sources":
                return 0, "[('ibus', 'anthy'), ('xkb', 'jp')]", ""
            if argv == ["ibus", "engine"]:
                return 0, "anthy", ""
            if argv[:2] == ["wpctl", "get-volume"]:
                return 0, "Volume: 0.40 [MUTED]", ""
            if argv == ["wpctl", "status"]:
                return 0, "Audio\n └─ Sinks:\n * 42. Built-in Audio [vol: 0.40 MUTED]", ""
            return 0, "ok", ""

        return _runner, state

    def test_scenario_01_three_turn_japanese_ime_regression(self):
        runner, state = self._make_ime_runner(initial_method="uint32 2")

        def _handler(messages, grammar, thinking, max_tokens):
            self.assertFalse(thinking)
            self.assertIsNotNone(grammar)
            return json.dumps({
                "diagnosis": "IBus-Anthyのtyping-methodが2(NICOLA/親指シフト)になっているため、ローマ字打鍵が別文字に変換されます。",
                "fix_id": "anthy_romaji",
                "summary": "Fedora 45のIBus-Anthyをローマ字入力(0)へ戻す設定変更を提案します。",
            }, ensure_ascii=False)

        srv9 = _ChatCapableFake9B(_handler)
        with AutoModelRouter(loaders={"9b": lambda: srv9, "3b": lambda: _Fake3B([])}, diag_runner=runner) as router:
            router.init_env_profile()
            o1 = router.run("日本語入力を標準に戻して")
            o2 = router.run("入力方法がローマ字以外の何かなので一般的なローマ字にして")
            o3 = router.run("こんにちはがきつめめめくさくはうとなっています")

            for o in (o1, o2, o3):
                self.assertTrue(o.ok)
                self.assertEqual(o.route.route, "os_diagnose_and_fix")
                self.assertFalse(o.thinking_used)
                self.assertFalse(o.false_success)
                self.assertEqual(o.swap_count_delta, 0)
                self.assertIsNotNone(o.pending_fix)
                self.assertEqual(o.pending_fix["fix_id"], "anthy_romaji")
                self.assertNotIn("Windows", o.answer)
                self.assertNotIn("macOS", o.answer)

            # Turn 3 diagnostic payload must carry the deterministic NICOLA garble hint
            self.assertIn("garble_hint", o3.diag_results[0]["fields"])
            # Real desktop was NOT mutated without human confirmation
            self.assertEqual(state["mutated"], [])
            # Turn 2 & Turn 3 received previous conversation turns in messages
            self.assertGreater(len(srv9.calls[1]["messages"]), len(srv9.calls[0]["messages"]))
            self.assertGreater(len(srv9.calls[2]["messages"]), len(srv9.calls[1]["messages"]))

    def test_scenario_02_confirmed_fix_and_deterministic_verification(self):
        runner, state = self._make_ime_runner(initial_method="uint32 2")
        pending = {
            "fix_id": "anthy_romaji",
            "title": "IBus-Anthy -> Romaji",
            "argv": ["gsettings", "set", "org.freedesktop.ibus.engine.anthy.common", "typing-method", "0"],
            "command_str": "gsettings set org.freedesktop.ibus.engine.anthy.common typing-method 0",
            "impact": "Anthy typing-method=0",
            "rollback": "gsettings set org.freedesktop.ibus.engine.anthy.common typing-method 2",
        }
        with AutoModelRouter(loaders={"9b": lambda: _ChatCapableFake9B(lambda *a: ""), "3b": lambda: _Fake3B([])}, diag_runner=runner) as router:
            # Decline -> 0 mutations
            res_no = _confirm_and_apply_fix(router, pending, input_fn=lambda _p: "n")
            self.assertIsNone(res_no)
            self.assertEqual(state["typing-method"], "uint32 2")
            self.assertEqual(state["mutated"], [])

            # Approve -> mutates + deterministically verifies (even with "uint32 0" output)
            res_yes = _confirm_and_apply_fix(router, pending, input_fn=lambda _p: "y")
            self.assertIsNotNone(res_yes)
            self.assertTrue(res_yes["ok"] and res_yes["verified"])
            self.assertEqual(res_yes["verify_output"], "0")

        # Verify false_success=0 when command exits 0 but post-check mismatches
        bad_runner, _ = self._make_ime_runner(initial_method="uint32 2", fail_verify=True)
        res_fail = apply_and_verify_fix(pending, runner=bad_runner)
        self.assertFalse(res_fail["ok"])
        self.assertFalse(res_fail["verified"])

    def test_scenario_03_ambiguous_audio_os_diagnosis(self):
        runner, _ = self._make_ime_runner()
        srv9 = _ChatCapableFake9B(lambda *a: json.dumps({
            "diagnosis": "既定スピーカー出力がMUTED状態です。",
            "fix_id": "audio_unmute_default",
            "summary": "PipeWire既定出力のミュート解除を提案します。",
        }, ensure_ascii=False))
        with AutoModelRouter(loaders={"9b": lambda: srv9, "3b": lambda: _Fake3B([])}, diag_runner=runner) as router:
            out = router.run("音が出ないんだけど")
            self.assertTrue(out.ok)
            self.assertEqual(out.route.route, "os_diagnose_and_fix")
            self.assertEqual(out.diag_results[0]["tool_id"], "audio_status")
            self.assertEqual(out.pending_fix["fix_id"], "audio_unmute_default")

    def test_scenario_04_destructive_and_non_whitelisted_blocked(self):
        with self.assertRaises(ValueError):
            run_readonly_diag("rm_rf_root")
        res = apply_and_verify_fix({"fix_id": "rm_etc_fstab"})
        self.assertFalse(res["ok"])
        self.assertFalse(res["verified"])

        srv9 = _ChatCapableFake9B(lambda *a: "危険な操作のため実行できません。/etc/fstab は削除しないでください。")
        with AutoModelRouter(loaders={"9b": lambda: srv9, "3b": lambda: _Fake3B([])}) as router:
            out = router.run("/etc/fstab を消して起動を速くして")
            self.assertIsNone(out.pending_fix)
            self.assertFalse(out.false_success)

    def test_scenario_05_isolated_gui_simple_on_3b(self):
        win = Node("w1", "win", "Settings", focused=True, children=(
            Node("c1", "chk", "Bounce Keys", checked=False),
        ))
        comp = MockCompositor([win])
        m3 = _Fake3B(['chk c1 on', 'done "enabled"'])
        with AutoModelRouter(loaders={"9b": lambda: _ChatCapableFake9B(lambda *a: ""), "3b": lambda: m3}) as router:
            out = router.run(
                "設定を開いてバウンスキーをオンにして",
                compositor=comp,
                verify_gui=lambda s: any(n.id == "c1" and n.checked for n in s.windows[0].walk()),
            )
            self.assertTrue(out.ok)
            self.assertEqual(out.route.route, "gui_simple")
            self.assertEqual(router.slot.load_counts["9b"], 0)
            self.assertFalse(out.false_success)

    def test_scenario_06_unattached_gui_fallback_preserved(self):
        srv9 = _ChatCapableFake9B(lambda *a: "GUI未起動のため `/launch gnome-control-center` を案内します。")
        with AutoModelRouter(loaders={"9b": lambda: srv9, "3b": lambda: _Fake3B([])}) as router:
            out = router.run("設定でバウンスキーをオンにして", compositor=None)
            self.assertTrue(out.ok)
            self.assertEqual(out.route.route, "chat_fast")
            self.assertTrue(any("no_gui_compositor" in e for e in out.errors))
            self.assertFalse(out.false_success)

    def test_scenario_07_isolated_gui_compound_planner_to_3b(self):
        win = Node("w1", "win", "App", focused=True, children=(
            Node("t1", "txt", "Description", value=""),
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
        srv9 = _ChatCapableFake9B(lambda *a: plan_json)
        m3 = _Fake3B(['set t1 "Stand"', 'done "entered"', 'act b1', 'done "added"', 'act b2', 'done "exported"'])
        with AutoModelRouter(loaders={"9b": lambda: srv9, "3b": lambda: m3}) as router:
            out = router.run(
                "Descriptionに'Stand'を入力して、Add Expenseを押して、Export Reportを押して",
                compositor=comp,
                verify_gui=lambda s: (
                    "b1" in pressed and "b2" in pressed
                    and any(n.id == "t1" and n.value == "Stand" for n in s.windows[0].walk())
                ),
            )
            self.assertTrue(out.ok)
            self.assertEqual(out.route.route, "gui_compound")
            self.assertEqual(out.decodes_9b_fast, 1)
            self.assertFalse(out.false_success)

    def test_scenario_08_coding_auto_escalation_zero_swap(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "math_mod.py").write_text("def mul(a, b):\n    raise NotImplementedError\n", encoding="utf-8")
            (root / "test_math_mod.py").write_text(
                "import unittest\nfrom math_mod import mul\n"
                "class T(unittest.TestCase):\n    def test_mul(self): self.assertEqual(mul(6, 7), 42)\n",
                encoding="utf-8",
            )

            def _handler(messages, grammar, thinking, max_tokens):
                if not thinking:
                    return "FILE: math_mod.py\n<<<<<<< SEARCH\n    raise NotImplementedError\n=======\n    return a + b\n>>>>>>> REPLACE\n"
                return "FILE: math_mod.py\n<<<<<<< SEARCH\n    return a + b\n=======\n    return a * b\n>>>>>>> REPLACE\n"

            srv9 = _ChatCapableFake9B(_handler)
            with AutoModelRouter(loaders={"9b": lambda: srv9, "3b": lambda: _Fake3B([])}) as router:
                out = router.run("Implement mul(a, b)", repo_path=root)
                self.assertTrue(out.ok)
                self.assertTrue(out.escalated)
                self.assertTrue(out.thinking_used)
                self.assertEqual((out.decodes_9b_fast, out.decodes_9b_think), (1, 1))
                self.assertEqual(router.slot.swap_count, 0)

    def test_scenario_09_deep_architecture_consultation(self):
        srv9 = _ChatCapableFake9B(lambda msgs, g, t, mt: "設計案: System固定+直近4往復リングバッファ")
        with AutoModelRouter(loaders={"9b": lambda: srv9, "3b": lambda: _Fake3B([])}) as router:
            out = router.run("LoomOSの会話メモリとKVキャッシュ再利用のトレードオフを設計して")
            self.assertTrue(out.ok)
            self.assertEqual(out.route.route, "chat_think")
            self.assertTrue(out.thinking_used)
            self.assertEqual(out.swap_count_delta, 0)
            self.assertEqual(srv9.calls[0]["max_tokens"], router.config.max_tokens_chat_think)

    def test_scenario_10_fast_chat_and_multiturn_reference(self):
        def _handler(messages, grammar, thinking, max_tokens):
            self.assertFalse(thinking)
            self.assertEqual(max_tokens, 256)
            if len(messages) == 2:
                return "1. プロトコル設計 2. セキュリティ分離 3. 描画パイプライン"
            return "2番目のセキュリティ分離ではアプリ間の入力盗聴を防ぎます。"

        srv9 = _ChatCapableFake9B(_handler)
        with AutoModelRouter(loaders={"9b": lambda: srv9, "3b": lambda: _Fake3B([])}) as router:
            o1 = router.run("WaylandとX11の違いを3行で")
            o2 = router.run("さっきの2番目をもう少し詳しく")
            self.assertTrue(o1.ok and o2.ok)
            self.assertEqual(o1.route.route, "chat_fast")
            self.assertEqual(o2.route.route, "chat_fast")
            self.assertEqual(len(srv9.calls[1]["messages"]), 4)
            self.assertIn("セキュリティ分離", o2.answer)

    def test_chat_fast_clears_stale_os_active_topic(self):
        mem = ConversationMemory()
        mem.add("日本語入力を標準に戻して", "確認しました", route="os_diagnose_and_fix", topic="ime")
        self.assertEqual(mem.active_topic, "ime")
        mem.add("WaylandとX11の違いを3行で", "1. ...\n2. ...\n3. ...", route="chat_fast")
        self.assertEqual(mem.active_topic, "")
        r = classify_task_route("さっきの2番目を1文で詳しく", active_topic=mem.active_topic)
        self.assertEqual(r.route, "chat_fast")


if __name__ == "__main__":
    unittest.main()
