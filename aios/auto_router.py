"""Task-aware automatic local AI router for LoomOS (16GB shared-RAM safe).

Automatically switches local models AND Qwen3.5 thinking mode based on the
incoming task situation and live execution outcomes — with zero manual server
management:

1. **Three execution modes over ONE 16GB-safe ``SwapSlot``**:
   - ``3b-gui``   (``Qwen2.5-3B Q4_K_M + v1-step30 LoRA``, CPU ``-ngl 0``):
                  Fast GUI operator (~2.5 GB RAM, uses lightweight 1-line `# `).
   - ``9b-fast``  (``Qwen3.5-9B Q4_K_M``, CPU ``-ngl 0 --reasoning auto
                  --reasoning-budget 512``, per-request ``enable_thinking=False``):
                  Fast structured JSON planning, OS diagnosis, first-attempt coding, quick Q&A.
   - ``9b-think`` (**Same ``Qwen3.5-9B`` server**, per-request
                  ``enable_thinking=True`` -> **0.00s switch cost**, bounded by
                  ``--reasoning-budget 512`` so thinking never spirals):
                  Deep design/architecture, debugging, and **automatic retry
                  escalation** when ``9b-fast`` fails tests on attempt 1!

2. **Automatic situation-based routing (0 model tokens to classify)**:
   - ``os_diagnose_and_fix`` -> read-only whitelisted OS diagnosis (auto) +
                                GBNF-constrained root cause & confirmed fix proposal.
   - ``gui_simple``          -> ``3b-gui`` first; on failure, clean-slate escalation
                                to ``9b-fast`` subgoal planner -> SwapSlot -> ``3b-gui``.
   - ``gui_compound``        -> ``9b-fast`` GBNF subgoal planner -> SwapSlot -> ``3b-gui``.
   - ``coding``              -> ``9b-fast`` on attempt 1; automatically flips to
                                ``9b-think`` (0s reload!) on attempt 2+ if tests fail.
   - ``chat_think``          -> ``9b-think`` directly for complex design/math/debugging.
   - ``chat_fast``           -> ``9b-fast`` directly for everyday questions/summaries.

3. **Measured safety invariants**:
   - Strict ``local_only`` (zero external network calls).
   - Single active ``SwapSlot`` on 16GB laptops (never keeps 9B and 3B resident
     simultaneously).
   - ``false_success = 0`` (every GUI, coding, and OS-fix verdict is deterministically
     checked; human-desktop writes always require explicit confirmation).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from .agent import default_chat_template, run_task as run_gui_agent
from .coding_worker import CodingResult, run_coding_task
from .memory_guard import MemoryGovernor, sample_host_memory
from .orchestra import execute_gui_subgoals, plan_gui_subgoals
from .orchestrator import OrchestratorConfig
from .os_env import (
    CommandRunner,
    EnvProfile,
    FIX_GRAMMAR_IDS,
    READONLY_DIAG_TOOL_IDS,
    apply_and_verify_fix,
    build_pending_fix,
    build_system_prompt,
    collect_env_profile,
    detect_kana_or_nicola_garble,
    format_diag_for_prompt,
    os_diag_grammar,
    os_fix_grammar,
    prefetch_diag_tools,
    run_readonly_diag,
    summarize_diag_one_line,
)
from .runtime import SwapSlot, classify_task
from .serialize import estimate_tokens

# Defaults matching verified dynabook Fedora 45 paths
DEFAULT_LLAMA_BIN = "/home/akua/aios-work/llama.cpp/build/bin/llama-server"
DEFAULT_MODEL_9B = "/home/akua/aios-work/models/Qwen3.5-9B-Q4_K_M.gguf"
DEFAULT_MODEL_3B = "/home/akua/aios-work/models/qwen2.5-3b-instruct-q4_k_m.gguf"
DEFAULT_LORA_3B = "/home/akua/aios-work/models/qwen25-3b-gui-prior-step30-f16.gguf"

_THINK_TAG_RE = re.compile(r"<think>.*?</think>\s*", re.S)


def sanitize_text(text: str) -> str:
    """Remove lone UTF-16 surrogates (e.g. from terminal UTF-8 backspace / surrogateescape).

    Valid Unicode characters (Japanese, emoji, ASCII) pass through untouched;
    orphaned ``U+D800..U+DFFF`` code points are dropped so ``json.dumps`` never
    emits invalid ``\\udcxx`` escapes that llama-server's JSON parser rejects.
    """
    if not text:
        return ""
    return text.encode("utf-8", errors="ignore").decode("utf-8", errors="ignore")


_OS_DIAG_HINT_RE = re.compile(
    r"(?i)\b(ibus|anthy|fcitx|mozc|ime|input\s*method|romaji|kana|nicola|keymap|xkb|"
    r"locale|localectl|gsettings|dconf|wpctl|pipewire|pulseaudio|nmcli|bluetoothctl|"
    r"upower|systemctl|audio|sound|mic|wifi|wi-fi|battery)\b|"
    r"(日本語入力|入力方法|入力メソッド|ローマ字|かな入力|親指シフト|配列|キーボード配列|"
    r"変換がおかしい|変換できない|打てない|入力できない|音が出ない|音量|ミュート|マイク|スピーカー|"
    r"Wi-?Fi|ネットに繋が|Bluetooth|ブルートゥース|輝度|明るさ|解像度|バッテリー|省電力|"
    r"標準に戻して|デフォルトに戻して|元に戻して)"
)

_SYMPTOM_FOLLOWUP_RE = re.compile(
    r"(なってい|なっている|になります|になる|治らない|直らない|変わらない|おかしい|まだ|別の|これ|さっきの|戻して|直して)"
)

_GUI_HINT_RE = re.compile(
    r"(?i)\b(settings|gnome-control-center|zenity|firefox|files|nautilus|"
    r"text editor|calculator|click|press|toggle|switch|checkbox|dropdown|"
    r"select|enter\s+.+\s+in|turn\s+(?:on|off)|open\s+window|dialog|"
    r"bounce\s*keys|night\s*light|dark\s*mode|accessibility|button)\b|"
    r"(設定|クリック|押して|オンにして|オフにして|チェック|選択して|入力して|"
    r"ウィンドウ|ダイアログ|画面|アプリを開|バウンスキー|アクセシビリティ|"
    r"ダークモード|夜間モード)"
)

_CODING_HINT_RE = re.compile(
    r"(?i)\b(fix\s+bug|implement|refactor|unit\s*test|pytest|unittest|"
    r"pull\s*request|git\s+commit|patch|python\s+file|compile|build\s+error|"
    r"traceback|exception|function|class\s+\w+|module|\.py\b|\.c\b|\.rs\b|\.ts\b)\b|"
    r"(実装して|バグ修正|リファクタ|テストを通|コードを書|関数を作|修正して|"
    r"コンパイル|ビルドエラー|トレースバック)"
)

_DEEP_THINK_RE = re.compile(
    r"(?i)\b(architect|architecture|design\s+(?:a|the|system|dag|plan)|"
    r"root\s*cause|why\s+does|diagnose|debug|trade-?off|compare\s+and\s+contrast|"
    r"prove|algorithm|optimize|security\s+audit|step\s+by\s+step\s+plan)\b|"
    r"(アーキテクチャ|設計して|設計案|根本原因|原因究明|デバッグ|トレードオフ|"
    r"比較検討|証明して|アルゴリズム|最適化|セキュリティ監査|詳しく考えて|深く考えて)"
)

_MULTI_STEP_GUI_RE = re.compile(
    r"(?i)(?:,\s*(?:and\s+)?(?:enter|select|check|click|press|set|turn))|"
    r"(?:\band\s+then\b)|(?:\bthen\s+(?:click|press|select|check|enter|export|save))|"
    r"(?:入力して.+?(?:選択|チェック|クリック|押して|保存|エクスポート))|"
    r"(?:チェックして.+?(?:入力|選択|クリック|押して|保存|エクスポート))|"
    r"(?:押して.+?(?:押して|クリック|保存|エクスポート))"
)


@dataclass(frozen=True)
class RouteDecision:
    route: str                # os_diagnose_and_fix | gui_simple | gui_compound | coding | chat_fast | chat_think
    initial_slot: str         # "3b" | "9b"
    initial_thinking: bool    # True -> enable_thinking=True on 9B
    escalate_slot: str        # "9b" | ""
    escalate_thinking: bool   # True -> auto-enable bounded thinking on retry/escalation
    reason: str

    def to_dict(self) -> dict:
        return {
            "route": self.route,
            "initial_slot": self.initial_slot,
            "initial_thinking": self.initial_thinking,
            "escalate_slot": self.escalate_slot,
            "escalate_thinking": self.escalate_thinking,
            "reason": self.reason,
        }


def classify_task_route(
    prompt: str,
    *,
    repo_path: Optional[str | Path] = None,
    has_gui_target: bool = False,
    force_mode: str = "auto",
    active_topic: str = "",
) -> RouteDecision:
    """Deterministically select local model slot + thinking mode for a task.

    ``force_mode`` may be:
    - ``"auto"`` (default): automatic situation-based routing
    - ``"3b"``: force 3B GUI slot
    - ``"9b-fast"``: force 9B non-thinking
    - ``"9b-think"``: force 9B bounded thinking
    """
    text = (prompt or "").strip()
    fm = (force_mode or "auto").strip().lower()

    if fm == "3b":
        return RouteDecision("gui_simple", "3b", False, "", False, "forced mode=3b")
    if fm == "9b-fast":
        route = "coding" if repo_path else ("gui_compound" if has_gui_target else "chat_fast")
        return RouteDecision(route, "9b", False, "9b", False, "forced mode=9b-fast")
    if fm == "9b-think":
        route = "coding" if repo_path else ("gui_compound" if has_gui_target else "chat_think")
        return RouteDecision(route, "9b", True, "9b", True, "forced mode=9b-think")

    # 1. Explicit code repository -> Coding route (9B fast attempt 1 -> auto 9B think on retry!)
    if repo_path is not None and str(repo_path).strip():
        deep = bool(_DEEP_THINK_RE.search(text))
        return RouteDecision(
            route="coding",
            initial_slot="9b",
            initial_thinking=deep,
            escalate_slot="9b",
            escalate_thinking=True,
            reason="repo provided: coding on 9b (deep-think first)" if deep
                   else "repo provided: coding on 9b-fast, auto-upgrade to 9b-think on retry",
        )

    # 2. Attached isolated AI desktop GUI target -> GUI route
    if has_gui_target:
        base_cat = classify_task(text)
        multi_step = bool(_MULTI_STEP_GUI_RE.search(text)) or len(text) >= 130
        if multi_step or (base_cat == "compound" and not _looks_like_single_setting_toggle(text)):
            return RouteDecision(
                route="gui_compound",
                initial_slot="9b",
                initial_thinking=False,
                escalate_slot="9b",
                escalate_thinking=True,
                reason="multi-step/compound GUI: 9b-fast GBNF subgoal planner -> SwapSlot -> 3b operator",
            )
        return RouteDecision(
            route="gui_simple",
            initial_slot="3b",
            initial_thinking=False,
            escalate_slot="9b",
            escalate_thinking=False,
            reason="focused GUI task: 3b-gui first (0 9B cost), auto-escalate to 9b planner on failure",
        )

    # 3. Human-desktop OS diagnosis & confirmed fix (IME, audio, network, locale, etc.)
    is_coding = bool(_CODING_HINT_RE.search(text))
    is_deep = bool(_DEEP_THINK_RE.search(text))
    if not is_coding and not is_deep:
        if _OS_DIAG_HINT_RE.search(text) or detect_kana_or_nicola_garble(text):
            return RouteDecision(
                route="os_diagnose_and_fix",
                initial_slot="9b",
                initial_thinking=False,
                escalate_slot="9b",
                escalate_thinking=True,
                reason="OS/IME/system setting diagnostic intent: read-only diag -> confirmed fix proposal",
            )
        if active_topic and _SYMPTOM_FOLLOWUP_RE.search(text) and not _GUI_HINT_RE.search(text):
            return RouteDecision(
                route="os_diagnose_and_fix",
                initial_slot="9b",
                initial_thinking=False,
                escalate_slot="9b",
                escalate_thinking=True,
                reason=f"continuing active OS diagnostic topic ({active_topic})",
            )

    # 4. Unattached GUI intent -> preserves graceful no_gui_compositor guidance fallback
    if bool(_GUI_HINT_RE.search(text)) and not is_coding:
        base_cat = classify_task(text)
        multi_step = bool(_MULTI_STEP_GUI_RE.search(text)) or len(text) >= 130
        if multi_step or (base_cat == "compound" and not _looks_like_single_setting_toggle(text)):
            return RouteDecision(
                route="gui_compound",
                initial_slot="9b",
                initial_thinking=False,
                escalate_slot="9b",
                escalate_thinking=True,
                reason="multi-step/compound GUI: 9b-fast GBNF subgoal planner -> SwapSlot -> 3b operator",
            )
        return RouteDecision(
            route="gui_simple",
            initial_slot="3b",
            initial_thinking=False,
            escalate_slot="9b",
            escalate_thinking=False,
            reason="focused GUI task: 3b-gui first (0 9B cost), auto-escalate to 9b planner on failure",
        )

    # 5. Coding intent without --repo -> treat as coding/technical answer on 9B
    if is_coding:
        return RouteDecision(
            route="chat_think" if is_deep else "chat_fast",
            initial_slot="9b",
            initial_thinking=is_deep,
            escalate_slot="9b",
            escalate_thinking=True,
            reason="technical/coding request without repo: 9b-think" if is_deep
                   else "technical/coding request without repo: 9b-fast",
        )

    # 6. Deep design / architecture / root-cause reasoning -> 9B bounded thinking
    if is_deep:
        return RouteDecision(
            route="chat_think",
            initial_slot="9b",
            initial_thinking=True,
            escalate_slot="9b",
            escalate_thinking=True,
            reason="deep design/debugging/reasoning prompt: 9b-think (bounded reasoning budget)",
        )

    # 7. Default everyday question/summary -> fast 9B non-thinking
    return RouteDecision(
        route="chat_fast",
        initial_slot="9b",
        initial_thinking=False,
        escalate_slot="9b",
        escalate_thinking=True,
        reason="general prompt: 9b-fast (non-thinking for low latency)",
    )


def _looks_like_single_setting_toggle(text: str) -> bool:
    """True for single-target Settings toggles / Zenity dialogs that pure 3B handles in 2-4 decodes."""
    low = text.casefold()
    if low.count("'") >= 6 or low.count('"') >= 6:
        return False
    if _MULTI_STEP_GUI_RE.search(text):
        return False
    return bool(re.search(
        r"(?i)\b(turn\s+(?:on|off)|enable|disable|check|select|toggle)\b|"
        r"(オンにして|オフにして|有効にして|無効にして|チェックして|選択して)",
        text,
    ))


# -------------------------------------------- Lightweight Multi-Turn Memory

@dataclass
class ConversationTurn:
    user: str
    assistant: str
    route: str
    topic: str = ""
    diag_note: str = ""


class ConversationMemory:
    """KV-cache friendly, zero-LLM-token bounded conversation history."""

    def __init__(
        self,
        max_turns: int = 4,
        max_history_tokens: int = 1200,
        max_assistant_tokens: int = 240,
        max_summary_tokens: int = 180,
    ):
        self.max_turns = max_turns
        self.max_history_tokens = max_history_tokens
        self.max_assistant_tokens = max_assistant_tokens
        self.max_summary_tokens = max_summary_tokens
        self.turns: list[ConversationTurn] = []
        self.summary_lines: list[str] = []
        self.active_topic: str = ""
        self.last_route: str = ""

    def clear(self) -> None:
        self.turns.clear()
        self.summary_lines.clear()
        self.active_topic = ""
        self.last_route = ""

    @staticmethod
    def _clip(text: str, max_tok: int) -> str:
        text = sanitize_text(text).strip()
        if estimate_tokens(text) <= max_tok:
            return text
        max_chars = max(80, int(max_tok * 2.2))
        head = int(max_chars * 0.72)
        tail = max(24, max_chars - head - 5)
        return text[:head].rstrip() + " ... " + text[-tail:].lstrip()

    def add(
        self,
        user: str,
        assistant: str,
        *,
        route: str,
        topic: str = "",
        diag_note: str = "",
    ) -> None:
        u = self._clip(user, 220)
        a = self._clip(assistant, self.max_assistant_tokens)
        self.turns.append(ConversationTurn(u, a, route, topic, diag_note))
        self.last_route = route
        if topic:
            self.active_topic = topic
        elif route != "os_diagnose_and_fix":
            self.active_topic = ""
        self._enforce_budget()

    def _evict_oldest(self) -> None:
        old = self.turns.pop(0)
        note = f" [{old.diag_note}]" if old.diag_note else ""
        line = f"- U:{old.user[:50]} / A:{old.assistant[:70]}{note}"
        self.summary_lines.append(line)
        while (
            self.summary_lines
            and estimate_tokens("\n".join(self.summary_lines)) > self.max_summary_tokens
        ):
            self.summary_lines.pop(0)

    def _enforce_budget(self) -> None:
        while len(self.turns) > self.max_turns:
            self._evict_oldest()
        while len(self.turns) > 1:
            total = sum(
                estimate_tokens(t.user) + estimate_tokens(t.assistant)
                for t in self.turns
            )
            if total <= self.max_history_tokens:
                break
            self._evict_oldest()

    def build_messages(self, system_prompt: str, current_user: str) -> list[dict[str, str]]:
        msgs: list[dict[str, str]] = []
        if system_prompt:
            msgs.append({"role": "system", "content": sanitize_text(system_prompt)})
        if self.summary_lines:
            msgs.append({
                "role": "user",
                "content": "[過去の会話要約]\n" + "\n".join(self.summary_lines),
            })
            msgs.append({"role": "assistant", "content": "了解しました。文脈を引き継ぎます。"})
        for t in self.turns:
            msgs.append({"role": "user", "content": t.user})
            a_body = f"{t.assistant}\n({t.diag_note})" if t.diag_note else t.assistant
            msgs.append({"role": "assistant", "content": a_body})
        msgs.append({"role": "user", "content": sanitize_text(current_user)})
        return msgs


# ------------------------------------------------ Managed Local Llama Servers

@dataclass
class RouterConfig:
    llama_bin: str = DEFAULT_LLAMA_BIN
    model_9b: str = DEFAULT_MODEL_9B
    model_3b: str = DEFAULT_MODEL_3B
    lora_3b: str = DEFAULT_LORA_3B
    port_9b: int = 8081
    port_3b: int = 8080
    ngl_9b: int = 0
    ngl_3b: int = 0
    threads: int = 8
    ctx_size: int = 8192
    reasoning_budget_9b: int = 512   # caps bounded thinking (~65s max on dynabook CPU)
    max_tokens_9b: int = 2400
    max_tokens_chat_fast: int = 256
    max_tokens_os_diag: int = 80
    max_tokens_os_fix: int = 240
    max_tokens_chat_think: int = 1024
    log_dir: str = "/tmp"


class SwitchableLlama9B:
    """Single Qwen3.5-9B llama-server supporting 0-second per-request thinking toggle.

    Starts llama-server with ``--reasoning auto --reasoning-budget <N>`` and
    passes ``chat_template_kwargs: {"enable_thinking": True/False}`` on each
    request.  When a GBNF ``grammar`` is supplied, thinking is automatically
    forced OFF so constrained decoding (e.g. ``planner_grammar``) stays valid.
    """

    def __init__(self, cfg: RouterConfig, *, env_profile: Optional[EnvProfile] = None):
        self.cfg = cfg
        self.url = f"http://127.0.0.1:{cfg.port_9b}"
        self.log_path = os.path.join(cfg.log_dir, "loomos-router-9b.log")
        self.proc: Optional[subprocess.Popen] = None
        self._log_fh = None
        self.enable_thinking: bool = False
        self.temperature: float = 0.0
        self.system_prompt: str = build_system_prompt(env_profile)
        self.calls: int = 0
        self.fast_calls: int = 0
        self.think_calls: int = 0
        self.last_reasoning: str = ""
        self.tokens_in: int = 0
        self.tokens_out: int = 0

    def set_env_profile(self, env: EnvProfile) -> None:
        self.system_prompt = build_system_prompt(env)

    def start(self) -> "SwitchableLlama9B":
        cmd = [
            self.cfg.llama_bin,
            "-m", self.cfg.model_9b,
            "--host", "127.0.0.1",
            "--port", str(self.cfg.port_9b),
            "--no-webui",
            "-ngl", str(self.cfg.ngl_9b),
            "-c", str(self.cfg.ctx_size),
            "-np", "1",
            "-t", str(self.cfg.threads),
            "--reasoning", "auto",
            "--reasoning-budget", str(self.cfg.reasoning_budget_9b),
        ]
        self._log_fh = open(self.log_path, "w", encoding="utf-8")
        self.proc = subprocess.Popen(cmd, stdout=self._log_fh, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 90.0
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"9b llama-server exited ({self.proc.returncode}); see {self.log_path}")
            try:
                with urllib.request.urlopen(f"{self.url}/health", timeout=2) as resp:
                    if resp.status == 200:
                        return self
            except Exception:
                pass
            time.sleep(0.35)
        self.close()
        raise RuntimeError(f"9b llama-server health timeout; see {self.log_path}")

    def chat(
        self,
        messages: list[dict[str, str]],
        grammar: Optional[str] = None,
        *,
        thinking: Optional[bool] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        # Constrained GBNF grammar (e.g. planner_grammar / os_diag_grammar) requires non-thinking!
        use_think = False if grammar else (self.enable_thinking if thinking is None else bool(thinking))
        self.calls += 1
        if use_think:
            self.think_calls += 1
        else:
            self.fast_calls += 1
        clean_msgs = [
            {"role": str(m.get("role") or "user"), "content": sanitize_text(str(m.get("content") or ""))}
            for m in messages
        ]
        self.tokens_in += sum(estimate_tokens(m["content"]) for m in clean_msgs)

        body: dict = {
            "messages": clean_msgs,
            "temperature": self.temperature,
            "max_tokens": max_tokens or self.cfg.max_tokens_9b,
            "stream": False,
            "cache_prompt": True,
            "chat_template_kwargs": {"enable_thinking": use_think},
        }
        if grammar:
            body["grammar"] = grammar

        req = urllib.request.Request(
            f"{self.url}/v1/chat/completions",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=600) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", "replace") if hasattr(exc, "read") else str(exc)
            raise RuntimeError(f"9b llama-server HTTP {exc.code}: {err_body[:500]}") from exc
        msg = data["choices"][0]["message"]
        self.last_reasoning = str(msg.get("reasoning_content") or "")
        content = str(msg.get("content") or "")
        content = _THINK_TAG_RE.sub("", content).strip()
        self.tokens_out += estimate_tokens(content)
        return content

    def __call__(
        self,
        prompt: str,
        grammar: Optional[str] = None,
        *,
        thinking: Optional[bool] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        messages = []
        if self.system_prompt:
            messages.append({"role": "system", "content": sanitize_text(self.system_prompt)})
        messages.append({"role": "user", "content": sanitize_text(prompt or "")})
        return self.chat(messages, grammar=grammar, thinking=thinking, max_tokens=max_tokens)

    def close(self) -> None:
        if self.proc is not None:
            try:
                if self.proc.poll() is None:
                    self.proc.terminate()
                    try:
                        self.proc.wait(timeout=8.0)
                    except Exception:
                        self.proc.kill()
                        self.proc.wait(timeout=3.0)
            except Exception:
                pass
            self.proc = None
        if self._log_fh is not None:
            try:
                self._log_fh.close()
            except Exception:
                pass
            self._log_fh = None


class ManagedLlama3B:
    """Qwen2.5-3B Q4_K_M + v1-step30 LoRA GUI operator llama-server."""

    def __init__(self, cfg: RouterConfig):
        self.cfg = cfg
        self.url = f"http://127.0.0.1:{cfg.port_3b}"
        self.log_path = os.path.join(cfg.log_dir, "loomos-router-3b.log")
        self.proc: Optional[subprocess.Popen] = None
        self._log_fh = None
        self.calls: int = 0
        self.tokens_in: int = 0
        self.tokens_out: int = 0

    def start(self) -> "ManagedLlama3B":
        cmd = [
            self.cfg.llama_bin,
            "-m", self.cfg.model_3b,
            "--host", "127.0.0.1",
            "--port", str(self.cfg.port_3b),
            "--no-webui",
            "-ngl", str(self.cfg.ngl_3b),
            "-c", str(self.cfg.ctx_size),
            "-np", "1",
            "-t", str(self.cfg.threads),
        ]
        if self.cfg.lora_3b and os.path.exists(self.cfg.lora_3b):
            cmd.extend(["--lora", self.cfg.lora_3b])
        self._log_fh = open(self.log_path, "w", encoding="utf-8")
        self.proc = subprocess.Popen(cmd, stdout=self._log_fh, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + 60.0
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"3b llama-server exited ({self.proc.returncode}); see {self.log_path}")
            try:
                with urllib.request.urlopen(f"{self.url}/health", timeout=2) as resp:
                    if resp.status == 200:
                        return self
            except Exception:
                pass
            time.sleep(0.3)
        self.close()
        raise RuntimeError(f"3b llama-server health timeout; see {self.log_path}")

    def __call__(self, prompt: str, grammar: Optional[str] = None) -> str:
        self.calls += 1
        clean_prompt = sanitize_text(prompt or "")
        self.tokens_in += estimate_tokens(clean_prompt)
        body: dict = {
            "prompt": clean_prompt,
            "n_predict": 128,
            "temperature": 0.0,
            "stop": ["<|im_end|>", "<|end|>"],
            "cache_prompt": True,
        }
        if grammar:
            body["grammar"] = grammar
        req = urllib.request.Request(
            f"{self.url}/completion",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", "replace") if hasattr(exc, "read") else str(exc)
            raise RuntimeError(f"3b llama-server HTTP {exc.code}: {err_body[:500]}") from exc
        out = str(data.get("content") or "")
        self.tokens_out += estimate_tokens(out)
        return out

    def close(self) -> None:
        if self.proc is not None:
            try:
                if self.proc.poll() is None:
                    self.proc.terminate()
                    try:
                        self.proc.wait(timeout=8.0)
                    except Exception:
                        self.proc.kill()
                        self.proc.wait(timeout=3.0)
            except Exception:
                pass
            self.proc = None
        if self._log_fh is not None:
            try:
                self._log_fh.close()
            except Exception:
                pass
            self._log_fh = None


# ---------------------------------------------------- AutoModelRouter Runtime

@dataclass
class AutoRunOutcome:
    ok: bool
    route: RouteDecision
    answer: str = ""
    reasoning_excerpt: str = ""
    escalated: bool = False
    thinking_used: bool = False
    decodes_9b_fast: int = 0
    decodes_9b_think: int = 0
    decodes_3b: int = 0
    rule_steps: int = 0
    native_steps: int = 0
    swap_count_delta: int = 0
    swap_wall_s_delta: float = 0.0
    wall_s: float = 0.0
    history: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    false_success: bool = False
    pending_fix: Optional[dict] = None
    diag_results: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "route": self.route.to_dict(),
            "escalated": self.escalated,
            "thinking_used": self.thinking_used,
            "decodes": {
                "9b_fast": self.decodes_9b_fast,
                "9b_think": self.decodes_9b_think,
                "3b_gui": self.decodes_3b,
            },
            "rule_steps": self.rule_steps,
            "native_steps": self.native_steps,
            "swap_count_delta": self.swap_count_delta,
            "swap_wall_s_delta": self.swap_wall_s_delta,
            "wall_s": self.wall_s,
            "false_success": self.false_success,
            "answer": self.answer,
            "reasoning_excerpt": self.reasoning_excerpt,
            "history": self.history,
            "errors": self.errors,
            "pending_fix": self.pending_fix,
            "diag_results": self.diag_results,
        }


DEFAULT_PURE_3B_GUI_FLAGS: dict = {
    "batch": True,
    "optimistic": False,
    "gate_escape": True,
    "commit_gate_until_progress": True,
    "dedupe_batch": True,
    "commit_loop_breaker": True,
    "impossibility_precheck": True,
    "strong_commit_gate": True,
    "fail_containment": True,
    "commit_family_gate": True,
    "commit_rearm": True,
    "key_wait_containment": True,
    "rule_layer": False,
    "packs": (),
    "bilingual_view": True,
    "allow_free_sel": True,
    "nav_guidance": True,
    "think_line": True,
    "where_header": True,
    "nav_examples": False,
    "chat_template": default_chat_template(),
}


class AutoModelRouter:
    """16GB-safe task-aware local model switcher (3b-gui <-> 9b-fast <-> 9b-think).

    Accepts injectable ``loaders`` and ``diag_runner`` for deterministic model-free
    unit tests; by default manages real ``ManagedLlama3B`` and ``SwitchableLlama9B``
    via a single ``SwapSlot``.
    """

    def __init__(
        self,
        config: Optional[RouterConfig] = None,
        *,
        loaders: Optional[dict[str, Callable[[], Callable]]] = None,
        log: Optional[Callable] = None,
        env_profile: Optional[EnvProfile] = None,
        diag_runner: Optional[CommandRunner] = None,
    ):
        self.config = config or RouterConfig()
        self.log = log
        self.mem_gov = MemoryGovernor()
        self.env_profile: Optional[EnvProfile] = env_profile
        self.system_prompt: str = build_system_prompt(env_profile)
        self.memory = ConversationMemory()
        self.diag_runner: Optional[CommandRunner] = diag_runner
        if loaders is None:
            loaders = {
                "3b": lambda: ManagedLlama3B(self.config).start(),
                "9b": lambda: SwitchableLlama9B(self.config, env_profile=self.env_profile).start(),
            }
        self.slot = SwapSlot(loaders, log=log)

    def init_env_profile(self) -> EnvProfile:
        """Collect startup environment profile once and lock it into system_prompt."""
        self.env_profile = collect_env_profile(runner=self.diag_runner)
        self.system_prompt = build_system_prompt(self.env_profile)
        if self.slot.active == "9b" and self.slot._model is not None:
            if hasattr(self.slot._model, "set_env_profile"):
                self.slot._model.set_env_profile(self.env_profile)
        return self.env_profile

    def clear_memory(self) -> None:
        self.memory.clear()

    def apply_pending_fix(self, pending_fix: dict) -> dict:
        """Execute a user-confirmed pending_fix and deterministically verify the result."""
        return apply_and_verify_fix(pending_fix, runner=self.diag_runner)

    def _get_9b(self, *, thinking: bool) -> Callable:
        srv = self.slot._activate("9b")
        if hasattr(srv, "enable_thinking"):
            srv.enable_thinking = bool(thinking)
        if hasattr(srv, "system_prompt") and self.system_prompt:
            srv.system_prompt = self.system_prompt
        return srv

    def _call_9b(
        self,
        srv9: Callable,
        prompt: str,
        *,
        messages: Optional[list[dict[str, str]]] = None,
        grammar: Optional[str] = None,
        thinking: Optional[bool] = None,
        max_tokens: Optional[int] = None,
    ) -> str:
        if messages is not None and hasattr(srv9, "chat"):
            return srv9.chat(messages, grammar=grammar, thinking=thinking, max_tokens=max_tokens) or ""
        if isinstance(srv9, SwitchableLlama9B):
            return srv9(prompt, grammar, thinking=thinking, max_tokens=max_tokens) or ""
        return srv9(prompt, grammar) or ""

    def _get_3b(self) -> Callable:
        return self.slot._activate("3b")

    def status(self) -> dict:
        mem = sample_host_memory().to_dict()
        active = self.slot.active
        think_state = None
        if active == "9b" and self.slot._model is not None:
            think_state = bool(getattr(self.slot._model, "enable_thinking", False))
        return {
            "active_slot": active,
            "9b_thinking": think_state,
            "swap_count": self.slot.swap_count,
            "swap_wall_s": self.slot.swap_wall_s,
            "load_counts": dict(self.slot.load_counts),
            "memory": mem,
            "conversation_turns": len(self.memory.turns),
            "active_topic": self.memory.active_topic,
        }

    def close(self) -> None:
        self.slot.release()

    def __enter__(self) -> "AutoModelRouter":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def _run_os_diagnose_and_fix(
        self,
        prompt: str,
        decision: RouteDecision,
        t0: float,
        swaps0: int,
        swap_s0: float,
    ) -> AutoRunOutcome:
        srv9 = self._get_9b(thinking=False)
        dec_fast = 0
        errors: list[str] = []

        # Phase 1: Deterministic 0-decode prefetch or GBNF-constrained read-only tool selection
        tools, topic = prefetch_diag_tools(prompt, active_topic=self.memory.active_topic)
        if not tools:
            sel_prompt = (
                "次のOS相談に対して確認すべき read-only 診断ツールを1〜2個JSONで選んでください。\n"
                f"依頼: {prompt}"
            )
            sel_msgs = self.memory.build_messages(self.system_prompt, sel_prompt)
            raw_sel = self._call_9b(
                srv9,
                sel_prompt,
                messages=sel_msgs,
                grammar=os_diag_grammar(),
                thinking=False,
                max_tokens=self.config.max_tokens_os_diag,
            )
            dec_fast += 1
            try:
                parsed = json.loads(raw_sel)
                cand = parsed.get("tools") or []
                tools = [t for t in cand if t in READONLY_DIAG_TOOL_IDS][:2]
            except Exception as exc:
                errors.append(f"diag_select_parse: {exc}")
            if not tools:
                tools = ["systemd_user_failed"]

        diag_results: list[dict] = []
        for tid in tools:
            try:
                res = run_readonly_diag(tid, runner=self.diag_runner, user_prompt=prompt)
                diag_results.append(res)
                if not topic and res.get("topic"):
                    topic = str(res["topic"])
            except Exception as exc:
                errors.append(f"diag_run({tid}): {exc}")

        # Phase 2: GBNF-constrained root-cause diagnosis & whitelisted fix_id proposal
        diag_text = format_diag_for_prompt(diag_results)
        fix_prompt = (
            f"ユーザー依頼: {prompt}\n\n"
            f"[read-only診断結果]\n{diag_text}\n\n"
            "上記の診断事実と直前までの文脈を踏まえ、原因(diagnosis)、"
            f"適用すべき安全な fix_id ({', '.join(FIX_GRAMMAR_IDS)} のいずれか。該当なしや危険依頼は \"none\")、"
            "ユーザーへの簡潔な回答(summary、日本語2〜4行・他OS手順禁止・未実行を完了と言わない)をJSONで返してください。"
        )
        fix_msgs = self.memory.build_messages(self.system_prompt, fix_prompt)
        raw_fix = self._call_9b(
            srv9,
            fix_prompt,
            messages=fix_msgs,
            grammar=os_fix_grammar(),
            thinking=False,
            max_tokens=self.config.max_tokens_os_fix,
        )
        dec_fast += 1

        diagnosis = ""
        fix_id = "none"
        summary = ""
        try:
            parsed_fix = json.loads(raw_fix)
            diagnosis = str(parsed_fix.get("diagnosis") or "").strip()
            fix_id = str(parsed_fix.get("fix_id") or "none").strip()
            summary = str(parsed_fix.get("summary") or "").strip()
        except Exception:
            # Graceful fallback for plain-text mock responses
            summary = raw_fix.strip()

        pending_fix = build_pending_fix(fix_id, diag_results)
        lines: list[str] = []
        if diagnosis:
            lines.append(f"原因: {diagnosis}")
        if summary:
            lines.append(summary)
        if pending_fix is not None:
            lines.append("※まだ実行していません。確認後に適用・事後検証します。")
        answer = "\n".join(lines).strip() or "診断を完了しましたが回答を生成できませんでした。"

        self.memory.add(
            prompt,
            answer,
            route=decision.route,
            topic=topic or "os",
            diag_note=summarize_diag_one_line(diag_results),
        )
        return AutoRunOutcome(
            ok=bool(answer),
            route=decision,
            answer=answer,
            escalated=False,
            thinking_used=False,
            decodes_9b_fast=dec_fast,
            decodes_9b_think=0,
            native_steps=len(diag_results),
            swap_count_delta=self.slot.swap_count - swaps0,
            swap_wall_s_delta=round(self.slot.swap_wall_s - swap_s0, 3),
            wall_s=round(time.perf_counter() - t0, 3),
            errors=errors[:6],
            false_success=False,
            pending_fix=pending_fix,
            diag_results=diag_results,
        )

    def run(
        self,
        prompt: str,
        *,
        force_mode: str = "auto",
        repo_path: Optional[str | Path] = None,
        allowed_files: Optional[list[str]] = None,
        test_files: Optional[list[str]] = None,
        verify_cmd: Optional[list[str]] = None,
        compositor=None,
        verify_gui: Optional[Callable] = None,
        max_gui_steps: int = 12,
        gui_flags: Optional[dict] = None,
    ) -> AutoRunOutcome:
        """Route and execute ANY local task with automatic model & thinking switching."""
        t0 = time.perf_counter()
        prompt = sanitize_text(prompt or "")
        swaps0 = self.slot.swap_count
        swap_s0 = self.slot.swap_wall_s

        decision = classify_task_route(
            prompt,
            repo_path=repo_path,
            has_gui_target=(compositor is not None),
            force_mode=force_mode,
            active_topic=self.memory.active_topic,
        )

        # ---- OS DIAGNOSE & CONFIRMED FIX (human real desktop, read-only auto) ----
        if decision.route == "os_diagnose_and_fix":
            return self._run_os_diagnose_and_fix(prompt, decision, t0, swaps0, swap_s0)

        # If a GUI prompt arrived with no attached AI desktop compositor in auto mode,
        # never crash — downgrade honestly to a 9b-fast guidance response (never claim GUI ran).
        if decision.route in ("gui_simple", "gui_compound") and compositor is None:
            if (force_mode or "").strip().lower() == "3b":
                raise ValueError("3b GUI mode requires an attached AI desktop (run /launch <app> or --gui)")
            srv9 = self._get_9b(thinking=False)
            guide_prompt = (
                "ユーザーから GUI/OS 操作の依頼がありましたが、現在は分離AIデスクトップに操作対象アプリが"
                "起動されていません。操作を実行したとは言わず、手順を簡潔に案内したうえで、"
                "自動操作するには `/launch <アプリ名>`（例: `/launch gnome-control-center`）を先に実行する"
                f"必要がある旨を添えてください。\n\n依頼: {prompt}"
            )
            ans = self._call_9b(
                srv9,
                guide_prompt,
                messages=self.memory.build_messages(self.system_prompt, guide_prompt),
                thinking=False,
                max_tokens=self.config.max_tokens_chat_fast,
            )
            fallback_decision = RouteDecision(
                route="chat_fast",
                initial_slot="9b",
                initial_thinking=False,
                escalate_slot="9b",
                escalate_thinking=True,
                reason=f"{decision.route} requested with no attached GUI compositor -> 9b-fast guidance",
            )
            self.memory.add(prompt, ans, route="chat_fast")
            return AutoRunOutcome(
                ok=bool(ans.strip()),
                route=fallback_decision,
                answer=ans,
                escalated=False,
                thinking_used=False,
                decodes_9b_fast=1,
                decodes_9b_think=0,
                swap_count_delta=self.slot.swap_count - swaps0,
                swap_wall_s_delta=round(self.slot.swap_wall_s - swap_s0, 3),
                wall_s=round(time.perf_counter() - t0, 3),
                errors=["no_gui_compositor: run /launch <app> to automate GUI inside the isolated AI desktop"],
                false_success=False,
            )

        # ---- CHAT (9b-fast or 9b-think, 0s toggle on same 9B server, with bounded memory) ----
        if decision.route in ("chat_fast", "chat_think"):
            use_think = decision.initial_thinking
            srv9 = self._get_9b(thinking=use_think)
            msgs = self.memory.build_messages(self.system_prompt, prompt)
            max_tok = self.config.max_tokens_chat_think if use_think else self.config.max_tokens_chat_fast
            ans = self._call_9b(
                srv9,
                prompt,
                messages=msgs,
                thinking=use_think,
                max_tokens=max_tok,
            )
            reasoning = str(getattr(srv9, "last_reasoning", "") or "")
            self.memory.add(prompt, ans, route=decision.route)
            return AutoRunOutcome(
                ok=bool(ans.strip()),
                route=decision,
                answer=ans,
                reasoning_excerpt=reasoning[:300],
                escalated=False,
                thinking_used=use_think,
                decodes_9b_fast=0 if use_think else 1,
                decodes_9b_think=1 if use_think else 0,
                swap_count_delta=self.slot.swap_count - swaps0,
                swap_wall_s_delta=round(self.slot.swap_wall_s - swap_s0, 3),
                wall_s=round(time.perf_counter() - t0, 3),
            )

        # ---- CODING (9b-fast attempt 1 -> auto 0s upgrade to 9b-think on retry!) ----
        if decision.route == "coding":
            if not repo_path:
                raise ValueError("coding route requires repo_path")
            srv9 = self._get_9b(thinking=decision.initial_thinking)
            dec_fast = 0
            dec_think = 0
            escalated = False
            attempt_idx = {"n": 0}

            def _adaptive_coding_model(p: str, g: Optional[str] = None) -> str:
                nonlocal dec_fast, dec_think, escalated
                attempt_idx["n"] += 1
                if attempt_idx["n"] == 1:
                    use_t = decision.initial_thinking
                else:
                    use_t = decision.escalate_thinking
                    if use_t and not decision.initial_thinking:
                        escalated = True
                        if self.log:
                            self.log("[auto-router] coding attempt 1 failed -> switching 9b-fast -> 9b-think (0s reload)", flush=True)
                if hasattr(srv9, "enable_thinking"):
                    srv9.enable_thinking = use_t
                if use_t:
                    dec_think += 1
                else:
                    dec_fast += 1
                return srv9(p, g)

            cres: CodingResult = run_coding_task(
                root=Path(repo_path),
                task=prompt,
                model=_adaptive_coding_model,
                allowed_files=allowed_files,
                test_files=test_files,
                max_attempts=3,
                chat_template=False,
                compressed=False,
                verify_cmd=verify_cmd,
                orchestrator_config=OrchestratorConfig(mode="local_only"),
                model_label="qwen3.5-9b-adaptive",
                iterative_on_test_fail=True,
            )
            return AutoRunOutcome(
                ok=cres.ok,
                route=decision,
                answer="tests pass" if cres.ok else cres.failure_reason,
                reasoning_excerpt=str(getattr(srv9, "last_reasoning", "") or "")[:300],
                escalated=escalated,
                thinking_used=(dec_think > 0),
                decodes_9b_fast=dec_fast,
                decodes_9b_think=dec_think,
                rule_steps=cres.rule_steps,
                swap_count_delta=self.slot.swap_count - swaps0,
                swap_wall_s_delta=round(self.slot.swap_wall_s - swap_s0, 3),
                wall_s=round(time.perf_counter() - t0, 3),
                history=list(cres.history),
                errors=[cres.failure_reason] if not cres.ok and cres.failure_reason else [],
            )

        # ---- GUI (gui_simple: 3B-first -> auto 9B-planner escalation; gui_compound: 9B-planner -> 3B) ----
        if compositor is None:
            raise ValueError(f"{decision.route} requires an attached compositor (AI desktop)")
        flags = dict(DEFAULT_PURE_3B_GUI_FLAGS)
        if gui_flags:
            flags.update(gui_flags)

        dec_3b = 0
        dec_9b_fast = 0
        dec_9b_think = 0
        rule_steps = 0
        history: list[str] = []
        errors: list[str] = []
        escalated = False

        if decision.route == "gui_simple":
            m3 = self._get_3b()
            r3 = run_gui_agent(
                compositor,
                prompt,
                m3,
                max_steps=max_gui_steps,
                verify=verify_gui,
                **flags,
            )
            dec_3b += r3.decodes
            rule_steps += r3.rule_steps
            history.extend(r3.history)
            errors.extend(r3.errors)
            snap_after = compositor.refresh() if hasattr(compositor, "refresh") else compositor.snapshot()
            ok = bool(r3.done and (verify_gui is None or verify_gui(snap_after)))
            if ok or not decision.escalate_slot:
                return AutoRunOutcome(
                    ok=ok,
                    route=decision,
                    answer="GUI task completed on 3b-gui" if ok else "3b-gui did not complete task",
                    escalated=False,
                    thinking_used=False,
                    decodes_3b=dec_3b,
                    rule_steps=rule_steps,
                    swap_count_delta=self.slot.swap_count - swaps0,
                    swap_wall_s_delta=round(self.slot.swap_wall_s - swap_s0, 3),
                    wall_s=round(time.perf_counter() - t0, 3),
                    history=history,
                    errors=errors[:6],
                    false_success=bool(r3.done and not ok),
                )
            escalated = True
            if self.log:
                self.log("[auto-router] 3b-gui stalled -> escalating to 9b-fast subgoal planner -> 3b-gui", flush=True)

        # gui_compound (or escalated gui_simple): 9B GBNF subgoal planner -> SwapSlot -> 3B operator
        snap_now = compositor.refresh() if hasattr(compositor, "refresh") else compositor.snapshot()
        m9 = self._get_9b(thinking=False)  # GBNF planner_grammar requires non-thinking JSON
        subgoals, plan_meta = plan_gui_subgoals(
            snap_now,
            prompt,
            m9,
            use_planner_grammar=True,
            enforce_decomposition=True,
            max_retries=1,
        )
        dec_9b_fast += int(plan_meta.get("planner_calls", 0))
        if plan_meta.get("errors"):
            errors.extend(plan_meta["errors"])

        # Swap 9B -> 3B cleanly within 16GB RAM!
        m3 = self._get_3b()
        ores = execute_gui_subgoals(
            compositor,
            subgoals,
            m3,
            verify=verify_gui,
            max_steps_per_subgoal=max(6, max_gui_steps // 2),
            operator_flags=flags,
        )
        op = ores.operator
        if op is not None:
            dec_3b += getattr(op, "decodes", 0)
            rule_steps += getattr(op, "rule_steps", 0)
        history.extend(ores.history)
        errors.extend(ores.errors)
        snap_end = compositor.refresh() if hasattr(compositor, "refresh") else compositor.snapshot()
        ok = bool(ores.done and (verify_gui is None or verify_gui(snap_end)))
        return AutoRunOutcome(
            ok=ok,
            route=decision,
            answer=f"GUI orchestra completed ({len(subgoals)} subgoals)" if ok else "GUI orchestra incomplete",
            escalated=escalated,
            thinking_used=False,
            decodes_9b_fast=dec_9b_fast,
            decodes_9b_think=dec_9b_think,
            decodes_3b=dec_3b,
            rule_steps=rule_steps,
            swap_count_delta=self.slot.swap_count - swaps0,
            swap_wall_s_delta=round(self.slot.swap_wall_s - swap_s0, 3),
            wall_s=round(time.perf_counter() - t0, 3),
            history=history,
            errors=errors[:6],
            false_success=bool(ores.done and not ok),
        )
