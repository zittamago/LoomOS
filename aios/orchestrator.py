"""Hybrid local/API orchestrator guard (user design, 2026-12-16).

Pattern B: one 16GB laptop that normally completes everything
locally, and only at a genuine stuck point spends a tiny number of
API tokens.  The API is an *advisor*: it receives a locally
compressed brief (<=1500 input tokens) and must return a design memo
(<=400 output tokens: root cause, files to touch, signatures, steps).
It never writes the patch; Tier 2 (local Coder-7B) does.

Tiers:
  0  deterministic tools (rg / LSP / pytest / AT-SPI)     0 tokens
  1  3B CPU-resident router/operator/compressor          ~1.9GB
  2  Coder-7B resident worker, max_local_retries loops   ~4.7GB
  3  external API, switchable + approval-gated, memo-only

Modes (one flag):
  local_only      API hard-blocked; a Tier-3 situation instead
                  llama-swaps in Coder-14B (~8.9GB) temporarily.
  hybrid_minimal  API only on strict triggers (rollback after max
                  retries, or explicit --api-plan flag).
  api_architect   API may also be asked to plan up front, still
                  under the same guard limits and memo contract.

This module is the deterministic policy layer only: config loading,
tier routing, the API guard (triggers, per-task call cap, persisted
daily budget, confirm callback), context compression, and memo
validation.  It performs no network I/O itself; the caller injects
the API callable.  See HYBRID-DESIGN.md for how this relates to the
setup-only cloud design in PUBLIC-DESIGN.md.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Callable, Optional

from .serialize import estimate_tokens

MODES = ("local_only", "hybrid_minimal", "api_architect")
KNOWN_TRIGGERS = ("rollback_after_max_retries", "explicit_cli_flag",
                  "architect_plan")

# Resident-memory estimates (Q4_K_M weights; KV/OS headroom extra).
MODEL_RAM_GB = {"3b": 1.9, "7b": 4.7, "14b": 8.9}


class ConfigError(ValueError):
    pass


# ---------------------------------------------------------------- config

@dataclass(frozen=True)
class LocalConfig:
    resident_router: str = "qwen2.5-3b-instruct-q4_k_m"
    resident_worker: str = "qwen2.5-coder-7b-instruct-q4_k_m"
    fallback_14b: str = "qwen2.5-coder-14b-instruct-q4_k_m"
    max_local_retries: int = 3


@dataclass(frozen=True)
class ApiGuardConfig:
    enabled: bool = True
    require_confirm: bool = True
    compress_before_send: bool = True
    max_input_tokens: int = 1500
    max_output_tokens: int = 400
    max_calls_per_task: int = 1
    daily_input_token_budget: int = 20000
    triggers: tuple = ("rollback_after_max_retries", "explicit_cli_flag")


@dataclass(frozen=True)
class OrchestratorConfig:
    mode: str = "local_only"   # safe default: publishable offline story
    local: LocalConfig = field(default_factory=LocalConfig)
    api_guard: ApiGuardConfig = field(default_factory=ApiGuardConfig)

    @property
    def api_enabled(self) -> bool:
        """local_only forces the API off regardless of api_guard.enabled."""
        return self.mode != "local_only" and self.api_guard.enabled


def _check_keys(d: dict, allowed: set, where: str) -> None:
    unknown = set(d) - allowed
    if unknown:
        raise ConfigError(f"{where}: unknown keys {sorted(unknown)}")


def config_from_dict(d: dict) -> OrchestratorConfig:
    if not isinstance(d, dict):
        raise ConfigError("config must be a mapping")
    _check_keys(d, {"mode", "local", "api_guard"}, "orchestrator")
    mode = d.get("mode", "local_only")
    if mode not in MODES:
        raise ConfigError(f"mode must be one of {MODES}, got {mode!r}")

    loc = d.get("local") or {}
    _check_keys(loc, {"resident_router", "resident_worker",
                      "fallback_14b", "max_local_retries"}, "local")
    local = LocalConfig(
        resident_router=str(loc.get("resident_router",
                                    LocalConfig.resident_router)),
        resident_worker=str(loc.get("resident_worker",
                                    LocalConfig.resident_worker)),
        fallback_14b=str(loc.get("fallback_14b",
                                 LocalConfig.fallback_14b)),
        max_local_retries=int(loc.get("max_local_retries", 3)))
    if local.max_local_retries < 1:
        raise ConfigError("max_local_retries must be >= 1")

    g = d.get("api_guard") or {}
    _check_keys(g, {"enabled", "require_confirm", "compress_before_send",
                    "max_input_tokens", "max_output_tokens",
                    "max_calls_per_task", "daily_input_token_budget",
                    "triggers"}, "api_guard")
    triggers = tuple(g.get("triggers", ApiGuardConfig.triggers))
    bad = [t for t in triggers if t not in KNOWN_TRIGGERS]
    if bad:
        raise ConfigError(f"unknown api triggers {bad}")
    guard = ApiGuardConfig(
        enabled=bool(g.get("enabled", True)),
        require_confirm=bool(g.get("require_confirm", True)),
        compress_before_send=bool(g.get("compress_before_send", True)),
        max_input_tokens=int(g.get("max_input_tokens", 1500)),
        max_output_tokens=int(g.get("max_output_tokens", 400)),
        max_calls_per_task=int(g.get("max_calls_per_task", 1)),
        daily_input_token_budget=int(
            g.get("daily_input_token_budget", 20000)),
        triggers=triggers)
    if guard.max_input_tokens <= 0 or guard.max_output_tokens <= 0:
        raise ConfigError("token caps must be positive")
    if guard.max_calls_per_task < 0 or guard.daily_input_token_budget < 0:
        raise ConfigError("call/budget caps must be >= 0")
    return OrchestratorConfig(mode=mode, local=local, api_guard=guard)


def _parse_scalar(s: str):
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        return s[1:-1]
    if s.lower() in ("true", "yes"):
        return True
    if s.lower() in ("false", "no"):
        return False
    try:
        return int(s)
    except ValueError:
        return s


def _yaml_to_dict(text: str) -> dict:
    # Pre-scan: a `key:` block whose first child is `- item` is a list.
    # Rewrite such blocks for parse_simple_yaml by marking them, then
    # fix up.  Simpler: two-pass with explicit list detection.
    lines = text.splitlines()
    out: dict = {}
    stack = [(-1, out)]
    for i, raw in enumerate(lines):
        line = raw.split(" #", 1)[0].rstrip()
        if not line.strip() or line.strip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        stripped = line.strip()
        while stack and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]
        if stripped.startswith("- "):
            if not isinstance(parent, list):
                raise ConfigError(f"yaml: stray list item {stripped!r}")
            parent.append(_parse_scalar(stripped[2:]))
            continue
        key, _, value = stripped.partition(":")
        key, value = key.strip(), value.strip()
        if value:
            parent[key] = _parse_scalar(value)
            continue
        # Block: look ahead to first non-empty line.
        child_is_list = False
        for nxt in lines[i + 1:]:
            s = nxt.split(" #", 1)[0].strip()
            if s:
                child_is_list = s.startswith("- ")
                break
        child = [] if child_is_list else {}
        parent[key] = child
        stack.append((indent, child))
    return out


def load_config(path) -> OrchestratorConfig:
    text = Path(path).read_text(encoding="utf-8")
    try:
        import yaml  # type: ignore
        data = yaml.safe_load(text)
    except ImportError:
        data = _yaml_to_dict(text)
    return config_from_dict(data or {})


# ------------------------------------------------------- context compression

_SECRET_RE = re.compile(
    r"(?i:(api[_-]?key|token|password|passwd|secret|authorization)"
    r"(\s*[:=]\s*)([^\s\"']+)"
    r"|\b(api[_-]?key|token|secret)\s+([A-Za-z0-9_\-]{16,}))")
_HOME_RE = re.compile(r"(/(?:home|Users)/)[^/\s]+")
_ERROR_HINT = re.compile(
    r"(?i)(error|exception|traceback|failed|assert|panic|fatal|"
    r"undefined|no such|not found|denied|timeout)")


def redact(text: str) -> str:
    text = _SECRET_RE.sub(
        lambda m: (f"{m.group(1)}{m.group(2)}***" if m.group(1)
                   else f"{m.group(4)} ***"), text)
    text = _HOME_RE.sub(r"\1<user>", text)
    return text


def error_core(error_log: str, max_lines: int = 3) -> str:
    """The 3 lines that carry the failure: hint-matching lines,
    preferring the last ones (root cause usually ends a traceback)."""
    lines = [ln.rstrip() for ln in error_log.splitlines() if ln.strip()]
    if not lines:
        return ""
    hinted = [ln for ln in lines if _ERROR_HINT.search(ln)]
    picked = (hinted or lines)[-max_lines:]
    return "\n".join(picked)


def repo_map_excerpt(repo_map: str, task: str, error_log: str,
                     max_lines: int = 12) -> str:
    """Only repo-map lines mentioning a file/symbol named in the task
    or the error; never the whole map."""
    words = {w.lower() for w in re.findall(r"[A-Za-z_][\w./-]{2,}",
                                           task + "\n" + error_log)}
    picked = []
    for ln in repo_map.splitlines():
        low = ln.lower()
        if any(w in low for w in words):
            picked.append(ln.rstrip())
        if len(picked) >= max_lines:
            break
    return "\n".join(picked)


@dataclass(frozen=True)
class CompressedContext:
    text: str
    est_input_tokens: int
    truncated: bool


def _cap_tokens(text: str, max_tokens: int) -> tuple:
    if estimate_tokens(text) <= max_tokens:
        return text, False
    # Binary-search the longest prefix within budget (chars ~ tokens).
    budget = max(0, max_tokens - 3)   # room for the marker itself
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if estimate_tokens(text[:mid]) <= budget:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + "\n[truncated]", True


def compress_context(task: str, *, repo_map: str = "",
                     error_log: str = "", failed_attempts=(),
                     max_input_tokens: int = 1500,
                     summarizer: Optional[Callable[[str], str]] = None,
                     include_memo_instruction: bool = True,
                     ) -> CompressedContext:
    """防波堤1: deterministic compression first (repo-map excerpt,
    error core 3 lines, <=3 failed attempts), optional local-3B
    summarizer second, hard token cap last.  The cap holds even if
    the summarizer misbehaves."""
    sections = [f"TASK: {task.strip()}"]
    excerpt = repo_map_excerpt(repo_map, task, error_log)
    if excerpt:
        sections.append("REPO MAP (excerpt):\n" + excerpt)
    core = error_core(error_log)
    if core:
        sections.append("ERROR (core):\n" + core)
    attempts = [str(a).strip() for a in list(failed_attempts)[:3]
                if str(a).strip()]
    if attempts:
        sections.append("ALREADY TRIED AND FAILED:\n" + "\n".join(
            f"{i}. {a[:300]}" for i, a in enumerate(attempts, 1)))
    if include_memo_instruction:
        sections.append(
            "Reply with a memo only (<=300 tokens): root cause, files to "
            "touch, new/changed signatures, steps. No code, no patch.")
    text = redact("\n\n".join(sections))
    if summarizer is not None:
        try:
            summarized = summarizer(text)
        except Exception:
            summarized = ""
        if summarized and estimate_tokens(summarized) < \
                estimate_tokens(text):
            text = redact(summarized)
    text, truncated = _cap_tokens(text, max_input_tokens)
    return CompressedContext(text=text,
                             est_input_tokens=estimate_tokens(text),
                             truncated=truncated)


# ------------------------------------------------------------ memo contract

_CODE_FENCE_RE = re.compile(r"```(\w*)\n(.*?)```", re.S)
_MEMO_SECTIONS = {
    "root_cause": re.compile(r"(?i)root cause|根本原因|原因"),
    "files": re.compile(r"(?i)files? to touch|touch|触る|ファイル"),
    "steps": re.compile(r"(?i)steps?|手順|方針|plan"),
}


@dataclass(frozen=True)
class Memo:
    ok: bool
    reason: str
    text: str
    est_output_tokens: int
    sections: tuple = ()


def validate_memo(text: str, max_output_tokens: int = 400) -> Memo:
    """防波堤2: the advisor returns a memo, not code.  Reject long
    output, SEARCH/REPLACE or diff payloads, and large code blocks;
    require the memo sections so Tier 2 can act on it directly."""
    est = estimate_tokens(text or "")
    if not (text or "").strip():
        return Memo(False, "empty memo", text or "", est)
    if est > max_output_tokens:
        return Memo(False, f"memo too long: ~{est} > "
                           f"{max_output_tokens} tokens", text, est)
    if "<<<<<<<" in text or ">>>>>>>" in text or \
            re.search(r"(?m)^@@ .* @@", text) or \
            re.search(r"(?m)^\+\+\+ ", text):
        return Memo(False, "patch/diff payload forbidden (memo only)",
                    text, est)
    for lang, body in _CODE_FENCE_RE.findall(text):
        if body.count("\n") > 6 or len(body) > 800:
            return Memo(False, "code block too large (memo only, "
                               "signatures at most)", text, est)
    sections = tuple(name for name, rx in _MEMO_SECTIONS.items()
                     if rx.search(text))
    if len(sections) < 2:
        return Memo(False, "memo missing sections (need root cause / "
                           "files / steps)", text, est, sections)
    return Memo(True, "ok", text, est, sections)


# ------------------------------------------------------------------- guard

@dataclass(frozen=True)
class GuardDecision:
    allowed: bool
    reason: str
    needs_confirm: bool = False
    effective_mode: str = "local_only"


class ApiGuard:
    """防波堤3+4: strict triggers, per-task call cap, persisted daily
    input-token budget (circuit breaker -> local_only), and an
    approval gate.  State is a small JSON file so the budget
    survives restarts; ``today`` is injectable for tests."""

    def __init__(self, config: OrchestratorConfig, state_path=None,
                 today: Optional[str] = None):
        self.config = config
        self.state_path = Path(state_path) if state_path else None
        self.today = today or date.today().isoformat()
        self._state = self._load()

    def _load(self) -> dict:
        if self.state_path and self.state_path.exists():
            try:
                data = json.loads(self.state_path.read_text("utf-8"))
            except (ValueError, OSError):
                data = {}
            if data.get("date") == self.today:
                return data
        return {"date": self.today, "input_tokens": 0,
                "output_tokens": 0, "calls": 0, "per_task": {}}

    def _save(self) -> None:
        if self.state_path:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            self.state_path.write_text(
                json.dumps(self._state, ensure_ascii=False),
                encoding="utf-8")

    @property
    def used_input_tokens(self) -> int:
        return int(self._state.get("input_tokens", 0))

    def effective_mode(self) -> str:
        """Circuit breaker: budget exhausted -> local_only."""
        if not self.config.api_enabled:
            return "local_only"
        if self.used_input_tokens >= \
                self.config.api_guard.daily_input_token_budget:
            return "local_only"
        return self.config.mode

    def check(self, *, trigger: str, task_id: str, est_input_tokens: int,
              explicit_flag: bool = False) -> GuardDecision:
        cfg, g = self.config, self.config.api_guard
        eff = self.effective_mode()
        if cfg.mode == "local_only":
            return GuardDecision(False, "mode is local_only "
                                        "(API hard-blocked)", False, eff)
        if not g.enabled:
            return GuardDecision(False, "api_guard.enabled is false",
                                 False, eff)
        if eff == "local_only":
            return GuardDecision(False, "daily input-token budget "
                                        "exhausted (circuit breaker)",
                                 False, eff)
        if trigger not in g.triggers and not (
                cfg.mode == "api_architect"
                and trigger == "architect_plan"):
            return GuardDecision(False, f"trigger {trigger!r} not "
                                        "allowed", False, eff)
        if trigger == "explicit_cli_flag" and not explicit_flag:
            return GuardDecision(False, "explicit --api-plan flag "
                                        "required", False, eff)
        if est_input_tokens > g.max_input_tokens:
            return GuardDecision(False, f"input ~{est_input_tokens} > "
                                        f"{g.max_input_tokens} tokens "
                                        "(compress first)", False, eff)
        if self.used_input_tokens + est_input_tokens > \
                g.daily_input_token_budget:
            return GuardDecision(False, "would exceed daily input-"
                                        "token budget", False, eff)
        calls = int(self._state.get("per_task", {}).get(task_id, 0))
        if calls >= g.max_calls_per_task:
            return GuardDecision(False, f"task already used "
                                        f"{calls} API call(s) "
                                        f"(max {g.max_calls_per_task})",
                                 False, eff)
        return GuardDecision(True, "ok", g.require_confirm, eff)

    def record(self, *, task_id: str, input_tokens: int,
               output_tokens: int) -> None:
        self._state["input_tokens"] = self.used_input_tokens + \
            int(input_tokens)
        self._state["output_tokens"] = int(
            self._state.get("output_tokens", 0)) + int(output_tokens)
        self._state["calls"] = int(self._state.get("calls", 0)) + 1
        per_task = self._state.setdefault("per_task", {})
        per_task[task_id] = int(per_task.get(task_id, 0)) + 1
        self._save()


# ------------------------------------------------------------------ routing

@dataclass(frozen=True)
class TaskState:
    kind: str = "code"            # gui | code | plan | route | summarize
    deterministic_possible: bool = False
    local_retries_failed: int = 0
    rolled_back: bool = False
    explicit_api_flag: bool = False


@dataclass(frozen=True)
class RoutingDecision:
    tier: int                     # 0..3, or 2 with fallback_14b
    action: str                   # deterministic|router|worker|advisor|
                                  # fallback_14b|give_up
    reason: str
    trigger: str = ""


def route(config: OrchestratorConfig, state: TaskState) -> RoutingDecision:
    """4-tier escalation.  Upper tiers are reached rarely by design:
    Tier 3 only after max local retries + rollback (or explicit
    flag); in local_only that same point swaps in the 14B instead."""
    max_retries = config.local.max_local_retries
    stuck = state.local_retries_failed >= max_retries and \
        state.rolled_back
    if state.deterministic_possible:
        return RoutingDecision(0, "deterministic",
                               "Tier 0 tool can decide this "
                               "(0 tokens)")
    if state.explicit_api_flag and config.mode != "local_only":
        return RoutingDecision(3, "advisor",
                               "explicit --api-plan flag",
                               "explicit_cli_flag")
    if config.mode == "api_architect" and state.kind == "plan" and \
            state.local_retries_failed == 0:
        return RoutingDecision(3, "advisor",
                               "api_architect: plan up front",
                               "architect_plan")
    if stuck:
        if config.mode == "local_only":
            return RoutingDecision(2, "fallback_14b",
                                   f"{max_retries} local failures + "
                                   "rollback; local_only swaps in "
                                   "Coder-14B instead of API")
        return RoutingDecision(3, "advisor",
                               f"{max_retries} local failures + "
                               "rollback",
                               "rollback_after_max_retries")
    if state.kind in ("gui", "route", "summarize") and \
            state.local_retries_failed == 0:
        return RoutingDecision(1, "router",
                               "3B resident handles routing/GUI/"
                               "summaries")
    if state.local_retries_failed >= max_retries and \
            not state.rolled_back:
        return RoutingDecision(2, "worker",
                               "retries exhausted; rollback first, "
                               "then escalation is allowed")
    return RoutingDecision(2, "worker",
                           "Coder-7B patch/test loop "
                           f"(retry {state.local_retries_failed + 1}/"
                           f"{max_retries})")


@dataclass(frozen=True)
class SwapPlan:
    model: str
    steps: tuple
    est_ram_gb: float
    fits_16gb: bool


def plan_fallback_14b(config: OrchestratorConfig,
                      ram_gb: float = 16.0) -> SwapPlan:
    """local_only Tier-3 substitute: llama-swap the 7B worker out,
    run Coder-14B for the stuck point, swap back.  The 3B router
    stays resident so GUI/routing never stalls.  Stub: returns the
    plan; executing llama-swap is the runtime's job."""
    est = MODEL_RAM_GB["3b"] + MODEL_RAM_GB["14b"] + 1.5  # KV + OS
    steps = (
        f"llama-swap unload {config.local.resident_worker}",
        f"llama-swap load {config.local.fallback_14b} "
        "(CPU, -t 8, ctx 8192)",
        "run stuck-point diagnosis + patch attempt (max 1 round)",
        f"llama-swap unload {config.local.fallback_14b}",
        f"llama-swap load {config.local.resident_worker}",
    )
    return SwapPlan(model=config.local.fallback_14b, steps=steps,
                    est_ram_gb=round(est, 1), fits_16gb=est <= ram_gb)


# ------------------------------------------------------------- advisor call

@dataclass(frozen=True)
class AdviceResult:
    status: str        # memo | denied | needs_confirm | invalid_memo
    reason: str
    memo: Optional[Memo] = None
    context: Optional[CompressedContext] = None


def request_advice(config: OrchestratorConfig, guard: ApiGuard, *,
                   task_id: str, task: str, trigger: str,
                   api_callable: Callable[[str], str],
                   repo_map: str = "", error_log: str = "",
                   failed_attempts=(), explicit_flag: bool = False,
                   summarizer: Optional[Callable[[str], str]] = None,
                   confirm: Optional[Callable[[dict], bool]] = None,
                   ) -> AdviceResult:
    """One guarded advisor round-trip.  Order matters: compress ->
    guard check -> confirm -> call -> validate memo -> record.
    Usage is recorded even for an invalid memo (the tokens were
    spent); a denied/needs_confirm request spends nothing."""
    g = config.api_guard
    ctx = compress_context(
        task, repo_map=repo_map, error_log=error_log,
        failed_attempts=failed_attempts,
        max_input_tokens=g.max_input_tokens,
        summarizer=summarizer if g.compress_before_send else None)
    decision = guard.check(trigger=trigger, task_id=task_id,
                           est_input_tokens=ctx.est_input_tokens,
                           explicit_flag=explicit_flag)
    if not decision.allowed:
        return AdviceResult("denied", decision.reason, None, ctx)
    if decision.needs_confirm:
        summary = {"task_id": task_id, "trigger": trigger,
                   "est_input_tokens": ctx.est_input_tokens,
                   "max_output_tokens": g.max_output_tokens,
                   "reason": decision.reason, "context": ctx.text}
        if confirm is None or not confirm(summary):
            return AdviceResult("needs_confirm",
                                "approval not given ([y/N])", None, ctx)
    raw = api_callable(ctx.text)
    memo = validate_memo(raw, g.max_output_tokens)
    guard.record(task_id=task_id, input_tokens=ctx.est_input_tokens,
                 output_tokens=memo.est_output_tokens)
    if not memo.ok:
        return AdviceResult("invalid_memo", memo.reason, memo, ctx)
    return AdviceResult("memo", "ok", memo, ctx)
