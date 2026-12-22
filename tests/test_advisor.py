"""Tests for opt-in AdvisorClient & MemoStore (aios/advisor.py)."""
from __future__ import annotations

import json
import socket
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aios.advisor import (AdvisorClient, AdvisorEndpoint, MemoStore,
                          NetworkBlockedError, make_local_3b_summarizer)
from aios.orchestrator import ApiGuard, OrchestratorConfig, config_from_dict

VALID_MEMO = (
    "Root cause: off-by-one slice start.\n"
    "Files to touch: paging.py\n"
    "Steps: change page * per_page to (page - 1) * per_page."
)


class AdvisorLocalOnlyFirewallTest(unittest.TestCase):
    def test_local_only_never_touches_network_or_transport(self):
        cfg = OrchestratorConfig(mode="local_only")
        transport_calls = []

        def fail_transport(*args, **kwargs):
            transport_calls.append(args)
            raise AssertionError("transport must never be called in local_only")

        client = AdvisorClient(
            cfg,
            AdvisorEndpoint(url="https://api.example.invalid/v1/chat",
                            model="advisor-x"),
            transport=fail_transport,
            env={"AIOS_ADVISOR_API_KEY": "sk-test"},
        )
        # Even socket.create_connection blocked: zero network attempts!
        with mock.patch.object(
                socket, "create_connection",
                side_effect=AssertionError("socket opened in local_only")):
            with self.assertRaises(NetworkBlockedError):
                client.raw_call("TASK: fix bug")
            res = client.guarded_request(
                task_id="t1", task="fix bug",
                trigger="rollback_after_max_retries",
                confirm=lambda s: True,
            )
            self.assertEqual(res.status, "denied")
            self.assertEqual(transport_calls, [])


class AdvisorProvidersAndBreakwatersTest(unittest.TestCase):
    def _cfg(self, **guard):
        return config_from_dict({
            "mode": "hybrid_minimal",
            "api_guard": {"require_confirm": True, **guard},
        })

    def test_openai_anthropic_gemini_round_trips_and_redaction(self):
        responses = {
            "openai_compat": {"choices": [{"message": {"content": VALID_MEMO}}]},
            "anthropic": {"content": [{"type": "text", "text": VALID_MEMO}]},
            "gemini": {"candidates": [{"content": {"parts": [
                {"text": VALID_MEMO}]}}]},
        }
        for provider, resp_obj in responses.items():
            seen = {}

            def transport(url, headers, body, timeout_s, _r=resp_obj):
                seen["url"] = url
                seen["headers"] = headers
                seen["body"] = body.decode("utf-8")
                return 200, json.dumps(_r).encode("utf-8")

            with tempfile.TemporaryDirectory() as td:
                store = MemoStore(Path(td) / "memos.jsonl")
                cfg = self._cfg()
                client = AdvisorClient(
                    cfg,
                    AdvisorEndpoint(
                        provider=provider,
                        url=f"https://example.invalid/{provider}",
                        model="test-advisor",
                    ),
                    guard=ApiGuard(cfg, today="2026-12-17"),
                    transport=transport,
                    env={"AIOS_ADVISOR_API_KEY": "sk-realkey-9999"},
                    memo_store=store,
                )
                res = client.guarded_request(
                    task_id=f"t-{provider}",
                    task="fix parser with password=mysecretpw in /home/bob/p",
                    trigger="rollback_after_max_retries",
                    error_log="ValueError: bad slice",
                    confirm=lambda summary: True,
                )
                self.assertEqual(res.status, "memo", provider)
                # Secrets and home paths redacted before outbound HTTP!
                self.assertNotIn("mysecretpw", seen["body"])
                self.assertNotIn("/home/bob", seen["body"])
                # Persisted in MemoStore without API key or user secret!
                rows = store.load_all()
                self.assertEqual(len(rows), 1)
                raw = store.path.read_text("utf-8")
                self.assertNotIn("sk-realkey-9999", raw)
                self.assertNotIn("mysecretpw", raw)

    def test_denied_confirm_spends_nothing(self):
        calls = []
        cfg = self._cfg(require_confirm=True)
        guard = ApiGuard(cfg, today="2026-12-17")
        client = AdvisorClient(
            cfg,
            AdvisorEndpoint(url="https://example.invalid/v1", model="m"),
            guard=guard,
            transport=lambda *a: calls.append(a) or (200, b"{}"),
            env={"AIOS_ADVISOR_API_KEY": "sk-x"},
        )
        res = client.guarded_request(
            task_id="t1", task="fix bug",
            trigger="rollback_after_max_retries",
            confirm=lambda s: False,
        )
        self.assertEqual(res.status, "needs_confirm")
        self.assertEqual(calls, [])
        self.assertEqual(guard.used_input_tokens, 0)

    def test_code_payload_rejected_as_invalid_memo(self):
        bad_code = (VALID_MEMO + "\nFILE: a.py\n<<<<<<< SEARCH\nx\n"
                    "=======\ny\n>>>>>>> REPLACE")
        cfg = self._cfg(require_confirm=False)
        guard = ApiGuard(cfg, today="2026-12-17")
        client = AdvisorClient(
            cfg,
            AdvisorEndpoint(url="https://example.invalid/v1", model="m"),
            guard=guard,
            transport=lambda *a: (
                200,
                json.dumps({"choices": [{"message": {"content": bad_code}}]})
                .encode("utf-8")),
            env={"AIOS_ADVISOR_API_KEY": "sk-x"},
        )
        res = client.guarded_request(
            task_id="t1", task="fix bug",
            trigger="rollback_after_max_retries",
        )
        self.assertEqual(res.status, "invalid_memo")
        self.assertGreater(guard.used_input_tokens, 0)

    def test_local_3b_summarizer_helper(self):
        s = make_local_3b_summarizer(lambda p, g=None: "short brief")
        self.assertEqual(s("long text " * 50), "short brief")



class AdvisorEndpointHardeningTest(unittest.TestCase):
    """Wave2-C merge hardening: https-only, size cap, malformed body."""

    def _client(self, url, transport):
        cfg = config_from_dict({"mode": "hybrid_minimal",
                                "api_guard": {"require_confirm": False}})
        return AdvisorClient(cfg, AdvisorEndpoint(url=url, model="m"),
                             transport=transport,
                             env={"AIOS_ADVISOR_API_KEY": "sk-x"})

    def test_plain_http_non_loopback_rejected_before_transport(self):
        calls = []
        client = self._client(
            "http://example.invalid/v1",
            lambda *a: calls.append(a) or (200, b"{}"))
        with self.assertRaises(ValueError):
            client.raw_call("TASK: x")
        self.assertEqual(calls, [])

    def test_embedded_credentials_rejected(self):
        client = self._client("https://user:pw@example.invalid/v1",
                              lambda *a: (200, b"{}"))
        with self.assertRaises(ValueError):
            client.raw_call("TASK: x")

    def test_oversize_response_rejected(self):
        from aios.advisor import MAX_RESPONSE_BYTES
        client = self._client(
            "https://example.invalid/v1",
            lambda *a: (200, b"x" * (MAX_RESPONSE_BYTES + 1)))
        with self.assertRaises(RuntimeError):
            client.raw_call("TASK: x")

    def test_malformed_response_does_not_echo_body(self):
        client = self._client(
            "https://example.invalid/v1",
            lambda *a: (200, b"not json sk-secret-echo"))
        with self.assertRaises(RuntimeError) as cm:
            client.raw_call("TASK: x")
        self.assertNotIn("sk-secret-echo", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
