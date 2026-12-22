"""Unit tests for aios/llama_backend.py (model-free, mock HTTP + SwapSlot)."""
from __future__ import annotations

import json
import unittest

from aios.coding_worker import qwen_chat_prompt
from aios.llama_backend import (GUI_CHAT_SYSTEM_PROMPT, LlamaServerConfig,
                                LlamaServerModel, LlamaServerProcess,
                                chat_completions_request_body,
                                coding_request_body, extract_chat_messages,
                                gui_request_body, is_nextgen_chat_model,
                                nextgen_server_config,
                                parse_completion_response)
from aios.runtime import SwapSlot


class LlamaBackendShapeTest(unittest.TestCase):
    def test_gui_and_coding_request_shapes(self):
        g_plain = gui_request_body("p")
        self.assertEqual(g_plain["n_predict"], 256)
        self.assertTrue(g_plain["cache_prompt"])
        self.assertIn("\n\n", g_plain["stop"])

        g_op = gui_request_body("p", grammar='root ::= "act b1"')
        self.assertEqual(g_op["n_predict"], 96)
        self.assertEqual(g_op["grammar"], 'root ::= "act b1"')

        g_plan = gui_request_body("p", grammar='root ::= "subgoals"')
        self.assertEqual(g_plan["n_predict"], 384)
        self.assertNotIn("stop", g_plan)

        c_chat = coding_request_body("p", chat_template=True)
        self.assertEqual(c_chat["n_predict"], 384)
        self.assertEqual(c_chat["stop"], ["<|im_end|>", "<|endoftext|>"])

        c_raw = coding_request_body("p", chat_template=False)
        self.assertIn("\n\n\n", c_raw["stop"])

    def test_complete_and_telemetry_and_swapslot_close(self):
        seen = []

        def fake_post(url, payload, timeout):
            seen.append(json.loads(payload.decode("utf-8")))
            return json.dumps({
                "content": 'act b1\ndone "ok"',
                "timings": {
                    "prompt_n": 120,
                    "cache_n": 80,
                    "predicted_n": 12,
                    "predicted_per_second": 45.5,
                    "prompt_per_second": 600.0,
                },
            }).encode("utf-8")

        cfg = LlamaServerConfig(
            server_bin="/bin/llama-server",
            model_path="/models/qwen.gguf",
            port=18999,
            n_gpu_layers=0,
        )
        argv = LlamaServerProcess(cfg).build_argv()
        self.assertIn("-ngl", argv)
        self.assertIn("0", argv)
        self.assertIn("--no-webui", argv)

        closed = []

        class FakeModel:
            def __init__(self, name):
                self.name = name

            def __call__(self, prompt, grammar=None):
                return f"from-{self.name}"

            def close(self):
                closed.append(self.name)

        slot = SwapSlot({
            "7b": lambda: FakeModel("7b"),
            "coding7b": lambda: FakeModel("coding7b"),
        })
        self.assertEqual(slot.model("7b")("p"), "from-7b")
        self.assertEqual(closed, [])
        self.assertEqual(slot.model("coding7b")("p"), "from-coding7b")
        self.assertEqual(closed, ["7b"])
        slot.release()
        self.assertEqual(closed, ["7b", "coding7b"])

        srv = LlamaServerProcess(cfg, http_post=fake_post)
        m = LlamaServerModel(srv, mode="gui", owns_server=False)
        out = m("hello", 'root ::= "x"')
        self.assertEqual(out, 'act b1\ndone "ok"')
        t = srv.telemetry.summary()
        self.assertEqual(t["requests"], 1)
        self.assertEqual(t["predicted_tokens"], 12)
        self.assertEqual(t["mean_decode_tps"], 45.5)

    def test_chat_completions_gbnf_non_thinking_and_chatml_unwrap(self):
        self.assertTrue(is_nextgen_chat_model("/m/Qwen3.5-9B-Q4_K_M.gguf"))
        self.assertTrue(is_nextgen_chat_model("/m/gemma-4-E4B-it-Q4_K_M.gguf"))
        self.assertTrue(is_nextgen_chat_model("/m/Qwen3-4B-Instruct-2507.gguf"))
        self.assertFalse(is_nextgen_chat_model("/m/qwen2.5-7b-instruct.gguf"))

        # Legacy default config emits NO jinja/reasoning flags
        legacy_cfg = LlamaServerConfig("/bin/llama-server", "/m/qwen2.5.gguf", port=18998)
        legacy_argv = LlamaServerProcess(legacy_cfg).build_argv()
        self.assertNotIn("--jinja", legacy_argv)
        self.assertNotIn("--reasoning", legacy_argv)

        # Nextgen preset emits --jinja --reasoning off --reasoning-budget 0
        ng_cfg = nextgen_server_config(
            "/bin/llama-server", "/m/Qwen3.5-9B-Q4_K_M.gguf", port=18997)
        ng_argv = LlamaServerProcess(ng_cfg).build_argv()
        self.assertIn("--jinja", ng_argv)
        self.assertIn("--reasoning", ng_argv)
        self.assertEqual(ng_argv[ng_argv.index("--reasoning") + 1], "off")
        self.assertEqual(ng_argv[ng_argv.index("--reasoning-budget") + 1], "0")

        # Thinking preset emits --reasoning on --reasoning-budget 512
        th_cfg = nextgen_server_config(
            "/bin/llama-server", "/m/Qwen3.5-9B-Q4_K_M.gguf",
            enable_thinking=True, port=18996)
        th_argv = LlamaServerProcess(th_cfg).build_argv()
        self.assertEqual(th_argv[th_argv.index("--reasoning") + 1], "on")
        self.assertEqual(th_argv[th_argv.index("--reasoning-budget") + 1], "512")

        # Pre-wrapped ChatML coding prompt is unwrapped cleanly (no double tags!)
        wrapped = qwen_chat_prompt("fix bug in app.py")
        msgs = extract_chat_messages(wrapped, "fallback-sys")
        self.assertEqual(msgs[0]["role"], "system")
        self.assertIn("SEARCH/REPLACE", msgs[0]["content"])
        self.assertEqual(msgs[1], {"role": "user", "content": "fix bug in app.py"})
        self.assertNotIn("<|im_start|>", msgs[1]["content"])

        # GUI chat_completions payload includes grammar + enable_thinking=False
        g_body = chat_completions_request_body(
            "Task: click Save", grammar='root ::= "act b1"', mode="gui")
        self.assertEqual(g_body["messages"][0]["content"], GUI_CHAT_SYSTEM_PROMPT)
        self.assertEqual(g_body["grammar"], 'root ::= "act b1"')
        self.assertEqual(g_body["max_tokens"], 96)
        self.assertEqual(g_body["chat_template_kwargs"], {"enable_thinking": False})

        # Subgoals grammar gets 384 max_tokens; enable_thinking=True omits disable flag
        p_body = chat_completions_request_body(
            "plan", grammar='root ::= "subgoals"', mode="gui",
            enable_thinking=True)
        self.assertEqual(p_body["max_tokens"], 384)
        self.assertNotIn("chat_template_kwargs", p_body)

        # End-to-end mock HTTP check on /v1/chat/completions
        calls = []

        def fake_chat_post(url, payload, timeout):
            calls.append((url, json.loads(payload.decode("utf-8"))))
            return json.dumps({
                "choices": [{"message": {"role": "assistant", "content": "act b1"}}],
                "timings": {"prompt_n": 90, "cache_n": 40, "predicted_n": 4,
                            "predicted_per_second": 38.0, "prompt_per_second": 900.0},
            }).encode("utf-8")

        srv = LlamaServerProcess(ng_cfg, http_post=fake_chat_post)
        gui_m = LlamaServerModel(
            srv, mode="gui", api_mode="chat_completions", owns_server=False)
        out = gui_m("Task: click Save", 'root ::= "act b1"')
        self.assertEqual(out, "act b1")
        self.assertTrue(calls[0][0].endswith("/v1/chat/completions"))
        self.assertEqual(calls[0][1]["grammar"], 'root ::= "act b1"')
        self.assertEqual(srv.telemetry.summary()["requests"], 1)
        self.assertEqual(srv.telemetry.summary()["mean_decode_tps"], 38.0)


if __name__ == "__main__":
    unittest.main()
