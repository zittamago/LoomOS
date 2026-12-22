"""Production llama-server HTTP backend for PracticalOrchestra & SwapSlot.

Stdlib-only (urllib + subprocess): no ``llama-cpp-python`` wheel required.
Provides:
- Managed ``llama-server`` process lifecycle with automatic free-port
  binding, ``/health`` readiness polling, and deterministic teardown via
  ``.close()`` (called automatically by ``SwapSlot`` on release/swap so
  VRAM/RAM is freed before loading the next model).
- Exact per-request generation parity with ``run_orchestra.load`` (GUI
  GBNF operator) and ``aios.coding_worker`` (ChatML 7B coding worker),
  with ``cache_prompt=True`` for append-only KV prefix caching.
- Live hardware telemetry: ``llama-server`` decode tok/s + prompt tok/s
  + cached tokens, plus process/child RSS (RAM) and optional NVIDIA VRAM
  sampling via ``nvidia-smi``.
"""
from __future__ import annotations

import atexit
import json
import os
import re
import socket
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional, Sequence, Union

from .coding_worker import (CHAT_SYSTEM_PROMPT, CODING_MAX_TOKENS,
                            CODING_N_CTX, coding_stops)

GUI_STOPS = ["\n\n", "\nTask:", "\nSnapshot", "\nDiff:"]
GUI_CHAT_SYSTEM_PROMPT = (
    "You are a precise desktop GUI operator. Follow the required grammar "
    "strictly and output only the next action or plan.")

_CHATML_PAIR_RE = re.compile(
    r"^\s*<\|im_start\|>system\n(.*?)<\|im_end\|>\s*"
    r"<\|im_start\|>user\n(.*?)<\|im_end\|>\s*"
    r"<\|im_start\|>assistant\n?\s*$",
    re.S,
)
_NEXTGEN_NAME_RE = re.compile(
    r"(?:qwen3(?:[.\-_]5)?|gemma[.\-_]?[34])", re.I)


def is_nextgen_chat_model(model_path: Union[str, Path]) -> bool:
    """True for model families (Qwen3 / Qwen3.5 / Gemma 3-4) that perform
    best via /v1/chat/completions + --jinja + --reasoning off (+ GBNF)."""
    return bool(_NEXTGEN_NAME_RE.search(Path(model_path).name))


def extract_chat_messages(
    prompt: str, default_system: str
) -> list[dict[str, str]]:
    """Convert a raw or pre-wrapped ChatML prompt into OpenAI-style messages.

    Prevents double-wrapping when callers (e.g. ``coding_worker``,
    ``blender_bridge``, ``unity_bridge``) pass Qwen ChatML prompts to a
    ``chat_completions`` server running Qwen3.5 / Gemma 4 Jinja templates.
    """
    m = _CHATML_PAIR_RE.match(prompt or "")
    if m:
        sys_txt, usr_txt = m.group(1), m.group(2)
        return [
            {"role": "system", "content": sys_txt},
            {"role": "user", "content": usr_txt},
        ]
    return [
        {"role": "system", "content": default_system},
        {"role": "user", "content": prompt},
    ]


def chat_completions_request_body(
    prompt: str,
    grammar: Optional[str] = None,
    *,
    mode: str = "gui",
    system_prompt: Optional[str] = None,
    seed: int = 42,
    cache_prompt: bool = True,
    max_tokens: Optional[int] = None,
    enable_thinking: bool = False,
) -> dict:
    """Build /v1/chat/completions payload with native Jinja + GBNF support.

    Measured result on frozen holdout (2026-12-17):
    switching Qwen3.5 / Gemma 4 GUI calls from raw /completion to
    /v1/chat/completions + --jinja --reasoning off + grammar improved
    Qwen3.5-4B from 6/12 (128 decodes) to 11/12 (20 decodes) and enabled
    Qwen3.5-9B to achieve 12/12 (18 decodes, 34.8s).
    """
    if mode not in ("gui", "coding"):
        raise ValueError(f"mode must be 'gui' or 'coding', got {mode!r}")
    default_sys = (CHAT_SYSTEM_PROMPT if mode == "coding"
                   else GUI_CHAT_SYSTEM_PROMPT)
    messages = extract_chat_messages(
        prompt, system_prompt if system_prompt is not None else default_sys)
    if max_tokens is not None:
        mtok = max_tokens
    elif mode == "coding":
        mtok = 256 if grammar else CODING_MAX_TOKENS
    else:
        if grammar and "subgoals" in grammar:
            mtok = 384
        elif grammar:
            mtok = 96
        else:
            mtok = 256
    body: dict = {
        "messages": messages,
        "temperature": 0.0,
        "seed": seed,
        "cache_prompt": cache_prompt,
        "max_tokens": mtok,
    }
    if not enable_thinking:
        body["chat_template_kwargs"] = {"enable_thinking": False}
    if grammar:
        body["grammar"] = grammar
    return body


def _find_free_port(host: str = "127.0.0.1") -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        return int(s.getsockname()[1])


def gui_request_body(prompt: str, grammar: Optional[str] = None,
                     *, seed: int = 42, cache_prompt: bool = True) -> dict:
    """Build /completion JSON payload matching run_orchestra.load()."""
    body: dict = {
        "prompt": prompt,
        "temperature": 0.0,
        "seed": seed,
        "cache_prompt": cache_prompt,
        "n_predict": 256,
        "stop": list(GUI_STOPS),
    }
    if grammar:
        body["grammar"] = grammar
        if "subgoals" in grammar:
            body["n_predict"] = 384
            body.pop("stop", None)
        else:
            body["n_predict"] = 96
    return body


def coding_request_body(prompt: str, grammar: Optional[str] = None,
                        *, chat_template: bool = True, seed: int = 42,
                        cache_prompt: bool = True,
                        max_tokens: int = CODING_MAX_TOKENS) -> dict:
    """Build /completion JSON payload matching coding_worker shape."""
    body: dict = {
        "prompt": prompt,
        "temperature": 0.0,
        "seed": seed,
        "cache_prompt": cache_prompt,
        "n_predict": 256 if grammar else max_tokens,
        "stop": coding_stops(chat_template),
    }
    if grammar:
        body["grammar"] = grammar
    return body


def parse_completion_response(raw_bytes: bytes) -> tuple[str, dict]:
    """Extract (content_text, timings_dict) from llama-server JSON."""
    data = json.loads(raw_bytes.decode("utf-8"))
    if isinstance(data, dict) and data.get("content") is not None:
        text = str(data["content"])
    elif isinstance(data, dict) and data.get("choices"):
        first = data["choices"][0]
        text = str(first.get("text")
                   or (first.get("message") or {}).get("content")
                   or "")
    else:
        raise ValueError(f"llama-server: no content in {data!r:.200}")
    timings = dict(data.get("timings") or {}) if isinstance(data, dict) else {}
    return text, timings


def _proc_rss_mb(pid: int) -> Optional[float]:
    try:
        txt = Path(f"/proc/{pid}/status").read_text(encoding="utf-8")
        for ln in txt.splitlines():
            if ln.startswith("VmRSS:"):
                kb = int(ln.split()[1])
                return round(kb / 1024.0, 1)
    except OSError:
        pass
    return None


def sample_vram_mb() -> Optional[int]:
    """Query GPU VRAM used in MiB via nvidia-smi, or None if unavailable."""
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5)
        if proc.returncode == 0 and proc.stdout.strip():
            return int(proc.stdout.strip().splitlines()[0].strip())
    except Exception:
        pass
    return None


@dataclass(frozen=True)
class LlamaServerConfig:
    server_bin: str
    model_path: str
    n_ctx: int = CODING_N_CTX
    n_threads: int = 8
    n_gpu_layers: int = 99
    ubatch_size: Optional[int] = None   # e.g. 256 on Intel Iris Xe (anti-Wayland stutter)
    vk_device: Optional[str] = None     # optional GGML_VK_VISIBLE_DEVICES pin
    host: str = "127.0.0.1"
    port: int = 0
    seed: int = 42
    startup_timeout_s: float = 120.0
    request_timeout_s: float = 180.0
    jinja: bool = False                 # pass --jinja for native GGUF chat template
    reasoning_mode: Optional[str] = None   # "off" | "on" | "auto"
    reasoning_budget: Optional[int] = None  # 0 = non-thinking, >0 = token cap
    extra_args: tuple[str, ...] = ()


def nextgen_server_config(
    server_bin: str,
    model_path: str,
    *,
    enable_thinking: bool = False,
    reasoning_budget: Optional[int] = None,
    **kwargs,
) -> LlamaServerConfig:
    """Build a LlamaServerConfig tuned for Qwen3 / Qwen3.5 / Gemma 4 GGUFs.

    Enables ``--jinja`` and disables thinking by default (``--reasoning off
    --reasoning-budget 0``) to protect wall-clock latency; pass
    ``enable_thinking=True`` only for opt-in retry/architect passes.
    """
    budget = (reasoning_budget if reasoning_budget is not None
              else (512 if enable_thinking else 0))
    return LlamaServerConfig(
        server_bin=server_bin,
        model_path=model_path,
        jinja=True,
        reasoning_mode="on" if enable_thinking else "off",
        reasoning_budget=budget,
        **kwargs,
    )


@dataclass
class ServerTelemetry:
    requests: int = 0
    prompt_tokens: int = 0
    cached_tokens: int = 0
    predicted_tokens: int = 0
    decode_tps_samples: list[float] = field(default_factory=list)
    prompt_tps_samples: list[float] = field(default_factory=list)
    peak_ram_mb: float = 0.0
    peak_vram_mb: int = 0

    def record(self, timings: dict, server_pid: Optional[int] = None) -> None:
        self.requests += 1
        self.prompt_tokens += int(timings.get("prompt_n", 0) or 0)
        self.cached_tokens += int(timings.get("cache_n", 0) or 0)
        self.predicted_tokens += int(timings.get("predicted_n", 0) or 0)
        dtps = timings.get("predicted_per_second")
        if isinstance(dtps, (int, float)) and dtps > 0:
            self.decode_tps_samples.append(round(float(dtps), 2))
        ptps = timings.get("prompt_per_second")
        if isinstance(ptps, (int, float)) and ptps > 0:
            self.prompt_tps_samples.append(round(float(ptps), 2))
        if server_pid is not None:
            rss = _proc_rss_mb(server_pid)
            if rss is not None:
                self.peak_ram_mb = max(self.peak_ram_mb, rss)
        vram = sample_vram_mb()
        if vram is not None:
            self.peak_vram_mb = max(self.peak_vram_mb, vram)

    def summary(self) -> dict:
        mean_dec = (round(sum(self.decode_tps_samples)
                          / len(self.decode_tps_samples), 2)
                    if self.decode_tps_samples else 0.0)
        mean_pre = (round(sum(self.prompt_tps_samples)
                          / len(self.prompt_tps_samples), 2)
                    if self.prompt_tps_samples else 0.0)
        return {
            "requests": self.requests,
            "prompt_tokens": self.prompt_tokens,
            "cached_tokens": self.cached_tokens,
            "predicted_tokens": self.predicted_tokens,
            "mean_decode_tps": mean_dec,
            "mean_prompt_tps": mean_pre,
            "peak_ram_mb": self.peak_ram_mb,
            "peak_vram_mb": self.peak_vram_mb,
        }


class LlamaServerProcess:
    """Managed local llama-server process (auto-closed on SwapSlot release)."""

    def __init__(self, config: LlamaServerConfig, *,
                 http_post: Optional[Callable[[str, bytes, float], bytes]] = None):
        self.config = config
        self._http_post = http_post
        self.port: int = config.port or _find_free_port(config.host)
        self.base_url: str = f"http://{config.host}:{self.port}"
        self._proc: Optional[subprocess.Popen] = None
        self.telemetry = ServerTelemetry()
        self._log_file = None

    def build_argv(self) -> list[str]:
        cfg = self.config
        argv = [
            str(cfg.server_bin),
            "-m", str(cfg.model_path),
            "--host", cfg.host,
            "--port", str(self.port),
            "-c", str(cfg.n_ctx),
            "-t", str(cfg.n_threads),
            "-ngl", str(cfg.n_gpu_layers),
            "--no-webui",
        ]
        if cfg.ubatch_size is not None:
            argv.extend(["-ub", str(cfg.ubatch_size)])
        if cfg.jinja:
            argv.append("--jinja")
        if cfg.reasoning_mode is not None:
            if cfg.reasoning_mode not in ("off", "on", "auto"):
                raise ValueError(
                    f"reasoning_mode must be off/on/auto, got "
                    f"{cfg.reasoning_mode!r}")
            argv.extend(["--reasoning", cfg.reasoning_mode])
        if cfg.reasoning_budget is not None:
            argv.extend(["--reasoning-budget", str(cfg.reasoning_budget)])
        argv.extend(cfg.extra_args)
        return argv

    def start(self) -> "LlamaServerProcess":
        if self._proc is not None and self._proc.poll() is None:
            return self
        env = dict(os.environ)
        bin_dir = str(Path(self.config.server_bin).resolve().parent)
        prev_ld = env.get("LD_LIBRARY_PATH", "")
        env["LD_LIBRARY_PATH"] = f"{bin_dir}:{prev_ld}" if prev_ld else bin_dir
        if self.config.vk_device is not None:
            env["GGML_VK_VISIBLE_DEVICES"] = str(self.config.vk_device)
        self._proc = subprocess.Popen(
            self.build_argv(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            env=env,
        )
        atexit.register(self.close)
        deadline = time.monotonic() + self.config.startup_timeout_s
        health_url = f"{self.base_url}/health"
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                err = ""
                if self._proc.stderr is not None:
                    err = self._proc.stderr.read().decode(
                        "utf-8", errors="replace")[-1200:]
                raise RuntimeError(
                    f"llama-server exited early (rc={self._proc.returncode}): "
                    f"{err}")
            try:
                with urllib.request.urlopen(health_url, timeout=2.0) as resp:
                    if resp.status == 200:
                        self.telemetry.record({}, self._proc.pid)
                        self.telemetry.requests -= 1  # don't count healthcheck
                        return self
            except Exception:
                pass
            time.sleep(0.15)
        self.close()
        raise TimeoutError(
            f"llama-server did not become ready within "
            f"{self.config.startup_timeout_s}s")

    def _post_json(self, endpoint: str, body: dict) -> str:
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        url = f"{self.base_url}{endpoint}"
        if self._http_post is not None:
            raw = self._http_post(url, payload, self.config.request_timeout_s)
        else:
            req = urllib.request.Request(
                url,
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(
                        req, timeout=self.config.request_timeout_s) as resp:
                    raw = resp.read()
            except urllib.error.HTTPError as exc:
                err_body = exc.read().decode("utf-8", errors="replace")[:400]
                raise RuntimeError(
                    f"llama-server HTTP {exc.code}: {err_body}") from None
        text, timings = parse_completion_response(raw)
        pid = self._proc.pid if self._proc is not None else None
        self.telemetry.record(timings, pid)
        return text

    def complete(self, body: dict) -> str:
        return self._post_json("/completion", body)

    def complete_chat(self, body: dict) -> str:
        return self._post_json("/v1/chat/completions", body)

    def close(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5.0)
        except Exception:
            pass
        finally:
            if proc.stderr is not None:
                try:
                    proc.stderr.close()
                except Exception:
                    pass


class LlamaServerModel:
    """Callable(prompt, grammar) backed by a LlamaServerProcess.

    Implements ``.close()`` so ``SwapSlot`` tears down the server process
    cleanly on release/swap, guaranteeing zero VRAM/RAM leak.
    """

    def __init__(self, server: LlamaServerProcess, *,
                 mode: str = "gui", chat_template: bool = True,
                 owns_server: bool = True,
                 max_tokens: int = CODING_MAX_TOKENS,
                 api_mode: str = "completion",
                 system_prompt: Optional[str] = None,
                 enable_thinking: bool = False):
        if mode not in ("gui", "coding"):
            raise ValueError(f"mode must be 'gui' or 'coding', got {mode!r}")
        if api_mode not in ("completion", "chat_completions"):
            raise ValueError(
                f"api_mode must be 'completion' or 'chat_completions', "
                f"got {api_mode!r}")
        self.server = server
        self.mode = mode
        self.chat_template = chat_template
        self.owns_server = owns_server
        self.max_tokens = max_tokens
        self.api_mode = api_mode
        self.system_prompt = system_prompt
        self.enable_thinking = enable_thinking

    def __call__(self, prompt: str, grammar: Optional[str] = None) -> str:
        if self.api_mode == "chat_completions":
            mtok = self.max_tokens if self.mode == "coding" else None
            body = chat_completions_request_body(
                prompt, grammar,
                mode=self.mode,
                system_prompt=self.system_prompt,
                seed=self.server.config.seed,
                max_tokens=mtok,
                enable_thinking=self.enable_thinking,
            )
            return self.server.complete_chat(body)
        if self.mode == "coding":
            body = coding_request_body(
                prompt, grammar,
                chat_template=self.chat_template,
                seed=self.server.config.seed,
                max_tokens=self.max_tokens)
        else:
            body = gui_request_body(
                prompt, grammar, seed=self.server.config.seed)
        return self.server.complete(body)

    def close(self) -> None:
        if self.owns_server:
            self.server.close()


def make_llama_server_loader(
    config: LlamaServerConfig,
    *,
    mode: str = "gui",
    chat_template: bool = True,
    max_tokens: int = CODING_MAX_TOKENS,
    api_mode: str = "completion",
    system_prompt: Optional[str] = None,
    enable_thinking: bool = False,
) -> Callable[[], LlamaServerModel]:
    """Return a zero-arg SwapSlot factory starting one LlamaServerProcess."""

    def factory() -> LlamaServerModel:
        srv = LlamaServerProcess(config).start()
        return LlamaServerModel(
            srv, mode=mode, chat_template=chat_template,
            owns_server=True, max_tokens=max_tokens,
            api_mode=api_mode, system_prompt=system_prompt,
            enable_thinking=enable_thinking,
        )

    return factory
