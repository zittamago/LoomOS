"""Opt-in Tier-3 advisor wiring & redacted memo store (HYBRID-DESIGN.md).

Strict invariants:
- Default mode is ``local_only``: ``AdvisorClient`` refuses to make any
  network call (raises ``NetworkBlockedError`` if invoked directly in
  ``local_only`` mode, and returns ``AdviceResult("denied", ...)``
  through ``guarded_request`` with ZERO socket/transport calls).
- Every outbound call passes through ``aios.orchestrator.request_advice``:
  1. Pre-compression <=1500 tokens + secret/home-path redaction
  2. Strict trigger & per-task/daily budget guard (``ApiGuard``)
  3. Explicit ``[y/N]`` user confirmation callback
  4. Memo-only response validation (<=400 tokens, no patches/large code)
- API keys are never written to logs, errors, or the ``MemoStore``.
- ``MemoStore`` records redacted advisor rounds to JSONL so recurring
  diagnosis patterns can later be distilled into Tier-0 templates or
  setup-pack rules.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from .orchestrator import (AdviceResult, ApiGuard, OrchestratorConfig,
                           redact, request_advice)

ADVISOR_SYSTEM_PROMPT = (
    "You are a concise engineering advisor for a local 7B worker. "
    "Diagnose the root cause and return a short design memo ONLY "
    "(<=300 tokens). Required sections: Root cause, Files to touch, "
    "Steps. Do NOT output diffs, SEARCH/REPLACE blocks, or full code."
)


class NetworkBlockedError(RuntimeError):
    """Raised if code attempts external advisor I/O in local_only mode."""


# A <=400-token memo never needs a large body; cap reads so a hostile or
# broken endpoint cannot exhaust memory on a 16GB machine.
MAX_RESPONSE_BYTES = 256 * 1024
_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _validate_endpoint_url(url: str) -> None:
    """HTTPS only (plain HTTP allowed solely for loopback test rigs);
    no embedded credentials, which would leak into logs/errors."""
    parts = urllib.parse.urlsplit(url)
    if not parts.hostname:
        raise ValueError("advisor endpoint URL has no host")
    if parts.username or parts.password:
        raise ValueError("advisor endpoint URL must not embed credentials")
    if parts.scheme == "https":
        return
    if parts.scheme == "http" and parts.hostname in _LOOPBACK_HOSTS:
        return
    raise ValueError(
        "advisor endpoint URL must be https "
        "(http only for loopback)")


@dataclass(frozen=True)
class AdvisorEndpoint:
    """Configuration for an opt-in external advisor API endpoint."""
    provider: str = "openai_compat"   # openai_compat | anthropic | gemini
    url: str = ""
    model: str = ""
    api_key_env: str = "AIOS_ADVISOR_API_KEY"
    timeout_s: float = 30.0


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse redirects: urllib would otherwise re-send Authorization /
    x-api-key headers to the redirect target, possibly cross-host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _default_http_post(url: str, headers: dict[str, str],
                       body: bytes, timeout_s: float) -> tuple[int, bytes]:
    _validate_endpoint_url(url)
    req = urllib.request.Request(url, data=body, headers=headers,
                                 method="POST")
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(req, timeout=timeout_s) as resp:
            data = resp.read(MAX_RESPONSE_BYTES + 1)
            if len(data) > MAX_RESPONSE_BYTES:
                raise RuntimeError("advisor response too large")
            return int(resp.status), data
    except urllib.error.HTTPError as exc:
        # Never leak request headers/API keys in the exception string.
        raise RuntimeError(f"advisor HTTP {exc.code}") from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"advisor network error: {exc.reason}") from None


def _build_request(endpoint: AdvisorEndpoint, prompt: str,
                   max_output_tokens: int,
                   api_key: str) -> tuple[str, dict[str, str], bytes]:
    if endpoint.provider == "openai_compat":
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }
        payload = {
            "model": endpoint.model,
            "max_tokens": max_output_tokens,
            "temperature": 0.0,
            "messages": [
                {"role": "system", "content": ADVISOR_SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
        }
        return endpoint.url, headers, json.dumps(payload).encode("utf-8")

    if endpoint.provider == "anthropic":
        headers = {
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        }
        payload = {
            "model": endpoint.model,
            "max_tokens": max_output_tokens,
            "system": ADVISOR_SYSTEM_PROMPT,
            "messages": [{"role": "user", "content": prompt}],
        }
        return endpoint.url, headers, json.dumps(payload).encode("utf-8")

    if endpoint.provider == "gemini":
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        }
        payload = {
            "systemInstruction": {"parts": [{"text": ADVISOR_SYSTEM_PROMPT}]},
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "maxOutputTokens": max_output_tokens,
                "temperature": 0.0,
            },
        }
        return endpoint.url, headers, json.dumps(payload).encode("utf-8")

    raise ValueError(f"unsupported advisor provider {endpoint.provider!r}")


def _extract_reply(provider: str, raw_body: bytes) -> str:
    try:
        data = json.loads(raw_body.decode("utf-8"))
        if provider == "openai_compat":
            return str(data["choices"][0]["message"]["content"])
        if provider == "anthropic":
            parts = [p.get("text", "") for p in data.get("content", [])
                     if p.get("type") == "text"]
            return "\n".join(parts)
        if provider == "gemini":
            parts = data["candidates"][0]["content"]["parts"]
            return "\n".join(str(p.get("text", "")) for p in parts)
    except (ValueError, KeyError, IndexError, TypeError,
            UnicodeDecodeError):
        # Do not echo the body: it may contain echoed prompt/secrets.
        raise RuntimeError("advisor response malformed") from None
    raise ValueError(f"unsupported advisor provider {provider!r}")


class MemoStore:
    """Append-only redacted JSONL store of advisor memos for distillation."""

    def __init__(self, path: Path):
        self.path = Path(path)

    def record(self, *, task_id: str, trigger: str,
               result: AdviceResult, outcome: str = "pending") -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "task_id": task_id,
            "trigger": trigger,
            "status": result.status,
            "reason": result.reason,
            "outcome": outcome,
            "est_input_tokens": (result.context.est_input_tokens
                                 if result.context else 0),
            "est_output_tokens": (result.memo.est_output_tokens
                                  if result.memo else 0),
            "context": redact(result.context.text) if result.context else "",
            "memo": redact(result.memo.text) if result.memo else "",
        }
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            f.flush()

    def load_all(self) -> list[dict]:
        if not self.path.exists():
            return []
        return [json.loads(ln)
                for ln in self.path.read_text(encoding="utf-8").splitlines()
                if ln.strip()]


def make_local_3b_summarizer(
    model_3b: Callable[[str, Optional[str]], str],
    max_tokens: int = 900,
) -> Callable[[str], str]:
    """Wrap the local resident 3B model as a safe context summarizer."""

    def summarize(compressed_text: str) -> str:
        prompt = (
            "Shorten this error brief while keeping exact file names, "
            "function signatures, and the root error line. "
            f"Target under {max_tokens} tokens:\n\n{compressed_text}\n\n"
            "Short brief:"
        )
        return (model_3b(prompt, None) or "").strip()

    return summarize


class AdvisorClient:
    """Guarded HTTP advisor adapter that hard-blocks network in local_only."""

    def __init__(
        self,
        config: OrchestratorConfig,
        endpoint: AdvisorEndpoint,
        *,
        guard: Optional[ApiGuard] = None,
        transport: Optional[Callable[[str, dict[str, str], bytes, float],
                                     tuple[int, bytes]]] = None,
        env: Optional[dict[str, str]] = None,
        memo_store: Optional[MemoStore] = None,
    ):
        self.config = config
        self.endpoint = endpoint
        self.guard = guard or ApiGuard(config)
        self._transport = transport or _default_http_post
        self._env = env if env is not None else os.environ
        self.memo_store = memo_store

    def raw_call(self, compressed_prompt: str) -> str:
        """Low-level transport call; hard-blocked in local_only mode."""
        if not self.config.api_enabled:
            raise NetworkBlockedError(
                f"external advisor blocked in mode={self.config.mode!r}")
        if not self.endpoint.url:
            raise ValueError("advisor endpoint URL is empty")
        _validate_endpoint_url(self.endpoint.url)
        if not (0 < self.endpoint.timeout_s <= 120):
            raise ValueError("advisor timeout_s must be in (0, 120]")
        api_key = self._env.get(self.endpoint.api_key_env, "").strip()
        if not api_key:
            raise RuntimeError(
                f"missing advisor API key env {self.endpoint.api_key_env!r}")
        url, headers, body = _build_request(
            self.endpoint,
            compressed_prompt,
            self.config.api_guard.max_output_tokens,
            api_key,
        )
        status, resp_body = self._transport(
            url, headers, body, self.endpoint.timeout_s)
        if not (200 <= status < 300):
            raise RuntimeError(f"advisor HTTP status {status}")
        if len(resp_body) > MAX_RESPONSE_BYTES:
            raise RuntimeError("advisor response too large")
        return _extract_reply(self.endpoint.provider, resp_body)

    def as_callable(self) -> Callable[[str], str]:
        """Return an injectable api_callable for PracticalOrchestra."""
        return self.raw_call

    def guarded_request(
        self,
        *,
        task_id: str,
        task: str,
        trigger: str,
        repo_map: str = "",
        error_log: str = "",
        failed_attempts=(),
        explicit_flag: bool = False,
        summarizer: Optional[Callable[[str], str]] = None,
        confirm: Optional[Callable[[dict], bool]] = None,
    ) -> AdviceResult:
        """Run one full 4-breakwater guarded advisor round-trip."""
        res = request_advice(
            self.config,
            self.guard,
            task_id=task_id,
            task=task,
            trigger=trigger,
            api_callable=self.raw_call,
            repo_map=repo_map,
            error_log=error_log,
            failed_attempts=failed_attempts,
            explicit_flag=explicit_flag,
            summarizer=summarizer,
            confirm=confirm,
        )
        if self.memo_store is not None and res.status in (
                "memo", "invalid_memo"):
            self.memo_store.record(
                task_id=task_id, trigger=trigger, result=res)
        return res
