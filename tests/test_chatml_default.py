import os, unittest
from unittest import mock
from aios.agent import default_chat_template, format_chat_prompt

class ChatmlDefault(unittest.TestCase):
    def test_default_chatml(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(default_chat_template(), "chatml")
    def test_none_override(self):
        for v in ("none", "raw", ""):
            with mock.patch.dict(os.environ, {"AIOS_CHAT_TEMPLATE": v}):
                self.assertIsNone(default_chat_template())
    def test_multiturn_prefix_stable(self):
        base = "SYS\nTask: do x\nwin w \"A\""
        a = format_chat_prompt(base, "chatml")
        b = format_chat_prompt(base + "\n> act b1 -> ok\nwin w \"A\"", "chatml")
        self.assertTrue(a.startswith("<|im_start|>system"))
        # earlier turns are byte-identical prefix up to assistant marker
        self.assertTrue(b.startswith(a[:a.rfind("<|im_start|>assistant")]))
    def test_model_flags_default(self):
        import importlib, sys
        sys.path.insert(0, "eval")
        import run_tier1
        self.assertIn("chat_template", run_tier1.MODEL_FLAGS)
        body = run_tier1.llama_request("p", "g")
        self.assertIn("<|im_end|>", body["stop"])
if __name__ == "__main__":
    unittest.main()
