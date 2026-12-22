"""Production practical-v2 orchestra runtime.

Extracted from ``eval/run_practical.py`` into a reusable, dependency-
injectable runtime module that enforces every measured conclusion
(MORNING-REPORT-20261217.md, PRACTICAL-EVAL.md, ORCHESTRA-16GB.md):

1. Deterministic rules / native bypass always run first (0 decodes).
2. Asymmetric task classification:
   - ``coding`` -> 7B-instruct + Qwen ChatML (separate coding loader in
     the 7B SwapSlot), max 3 attempts, rollback between retries.
   - ``compound`` (multi-screen GUI) -> 7B + rules FIRST (never let 3B
     corrupt multi-screen state before 7B sees it).
   - ``simple`` / ``artifact`` -> rules + 3B first; on failure,
     clean-slate retry on 7B + rules.
   - Ambiguous GUI tasks fail-safe to ``compound`` (7B-first) because
     misclassifying compound as simple is catastrophic (1/4 vs 4/4),
     whereas running 7B on a simple task only costs a few seconds.
3. Clean-slate retry: NEVER hand over mid-state or failure trajectory.
   Reset state (mock compositor / file snapshot / gsettings / git /
   composite real-app reset), pass only task + one-line verb+target ban
   summary.
4. Peak residency cap via ``SwapSlot``: GUI 7B and coding 7B share one
   slot (likewise GUI 3B / coding 3B), so at most 1x3B + 1x7B are ever
   resident (preventing the measured 484s/task 3-model GPU thrash).
5. Hardware profiles separate 16GB iGPU/workstation orchestra mode from
   8GB single-model (3B-only) mode.
6. Default mode is ``local_only``: external advisor calls are hard-
   blocked unless explicitly opted into ``hybrid_minimal`` /
   ``api_architect`` AND gated by ``ApiGuard`` + confirmation.
7. Zero false success: every run returns a deterministic ``Verdict``
   plus full route breakdown (rule_steps, native_steps, model_decodes,
   wall_s, tokens, retries, rollbacks, swaps).
"""
from __future__ import annotations

import gc
import re
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional, Sequence

from .agent import (RunResult, default_chat_template,
                    run_task as run_gui_agent)
from .coding_worker import (CodingResult, DEFAULT_TIER0_TEMPLATES,
                            FileSnapshotRollback, MAX_CODING_ATTEMPTS,
                            Tier0TemplateFn, run_coding_task)
try:  # optional first-wave-excluded dependency
    from .memory_guard import MemoryGovernor
except ImportError:  # pragma: no cover - exercised when memory_guard absent
    from contextlib import contextmanager as _cm

    class MemoryGovernor:  # type: ignore[no-redef]
        """No-op fallback until memory_guard is merged (first wave)."""

        def __init__(self, log=None, **_kw):
            self._log = log

        def touch(self, slot: str) -> None:
            pass

        def evict_idle(self, slots) -> list:
            return []

        @_cm
        def yield_for_heavy_app(self, slots, reason: str = "heavy-dcc-op"):
            yield

from .orchestrator import (ApiGuard, OrchestratorConfig, plan_fallback_14b,
                           request_advice)
from .serialize import estimate_tokens
from .verifier import Verdict

# Contained-v3 gate set (identical to practical-v2 / mock-32 32/32).
V3_GATES: dict[str, bool] = dict(
    gate_escape=True,
    commit_gate_until_progress=True,
    dedupe_batch=True,
    commit_loop_breaker=True,
    impossibility_precheck=True,
    strong_commit_gate=True,
    postcondition_commit_gate=True,
    fail_containment=True,
    commit_family_gate=True,
    commit_rearm=True,
)


# ---------------------------------------------------------- hardware profiles

@dataclass(frozen=True)
class HardwareProfile:
    """Residency and device policy for target hardware."""
    name: str
    ram_gb: float
    has_7b: bool
    router_3b_device: str       # "cpu" | "gpu"
    worker_7b_device: str       # "igpu" | "gpu" | "cpu" | "none"
    cpu_kv_quant_fa: bool = False  # False: measured regression on CPU
    max_resident_gb: float = 7.6


PROFILE_16GB_IGPU = HardwareProfile(
    name="16gb-igpu",
    ram_gb=16.0,
    has_7b=True,
    router_3b_device="cpu",     # Iris Xe: CPU 22.15 tok/s > Vulkan 12.5
    worker_7b_device="igpu",
    cpu_kv_quant_fa=False,      # CPU KV q8_0+FA regressed; forbidden
    max_resident_gb=7.6,
)

PROFILE_8GB_SINGLE = HardwareProfile(
    name="8gb-single-3b",
    ram_gb=8.0,
    has_7b=False,               # 8GB laptops run single 0.5B-3B Q4 only
    router_3b_device="cpu",
    worker_7b_device="none",
    cpu_kv_quant_fa=False,
    max_resident_gb=2.5,
)

PROFILE_GPU_WORKSTATION = HardwareProfile(
    name="gpu-workstation",
    ram_gb=32.0,
    has_7b=True,
    router_3b_device="gpu",
    worker_7b_device="gpu",
    cpu_kv_quant_fa=False,
    max_resident_gb=8.0,
)


# ----------------------------------------------------------- model wrappers

class CountingModel:
    """Wrap model(prompt, grammar) with decode and token accounting."""

    def __init__(self, fn: Callable):
        self.fn = fn
        self.calls: int = 0
        self.tokens_in: int = 0
        self.tokens_out: int = 0

    def __call__(self, prompt: str, grammar: Optional[str] = None) -> str:
        self.calls += 1
        self.tokens_in += estimate_tokens(prompt or "")
        out = self.fn(prompt, grammar) or ""
        self.tokens_out += estimate_tokens(out)
        return out


class SwapSlot:
    """One resident model configuration at a time, swapped lazily on demand.

    GUI 7B and coding 7B share one SwapSlot (likewise GUI 3B / coding 3B)
    so peak residency never exceeds 1x3B + 1x7B (preventing the 3-model
    8GB-GPU thrash measured at 484s/task).
    """

    def __init__(self, loaders: dict[str, Callable[[], Callable]],
                 log: Optional[Callable] = None):
        self._loaders = dict(loaders)
        self._log = log
        self.active: Optional[str] = None
        self._model: Optional[Callable] = None
        self.load_counts: dict[str, int] = {name: 0 for name in loaders}
        self.swap_count: int = 0
        self.swap_wall_s: float = 0.0
        self.swap_events: list[dict] = []

    def model(self, name: str) -> Callable:
        if name not in self._loaders:
            raise KeyError(f"swap slot has no loader {name!r}")
        slot = self

        def proxy(prompt: str, grammar: Optional[str] = None,
                  _name: str = name) -> str:
            return slot._activate(_name)(prompt, grammar)

        return proxy

    def release(self) -> None:
        """Explicitly release the active model (e.g., before 14B swap)."""
        if self._model is not None:
            prev = self.active
            old = self._model
            self._model = None
            self.active = None
            closer = getattr(old, "close", None)
            if callable(closer):
                closer()
            del old
            gc.collect()
            self.swap_events.append({"event": "release", "from": prev})

    def _activate(self, name: str) -> Callable:
        if self.active == name and self._model is not None:
            return self._model
        t0 = time.monotonic()
        prev = self.active
        swapped = self._model is not None
        if swapped:
            if self._log:
                self._log(
                    f"model slot: releasing {self.active} "
                    f"before loading {name} (swap slot)",
                    flush=True)
            old = self._model
            self._model = None
            self.active = None
            closer = getattr(old, "close", None)
            if callable(closer):
                closer()
            del old
            gc.collect()
            self.swap_count += 1
        elif self._log:
            self._log(f"model slot: loading {name}", flush=True)
        self._model = self._loaders[name]()
        self.active = name
        self.load_counts[name] += 1
        dt = round(time.monotonic() - t0, 4)
        if swapped:
            self.swap_wall_s = round(self.swap_wall_s + dt, 4)
        self.swap_events.append({
            "event": "swap" if swapped else "load",
            "from": prev,
            "to": name,
            "wall_s": dt,
        })
        return self._model


# ------------------------------------------------- asymmetric task classifier

CATEGORIES = ("simple", "artifact", "compound", "coding")
DOMAINS = ("gui", "coding", "blender", "unity")

_BLENDER_DOMAIN_RE = re.compile(
    r"(?i)\b(blender|bpy|principled bsdf|subsurf|bevel modifier|"
    r"keyframe|cycles|eevee|turntable|uv unwrap)\b|\.blend\b|\.glb\b")
_UNITY_DOMAIN_RE = re.compile(
    r"(?i)\b(unity|monobehaviour|gameobject|prefab|editmode|playmode|"
    r"editorscenemanager|boxcollider|rigidbody|scriptableobject|"
    r"manifest\.json|assets/scripts|assets/scenes|assets/editor)\b"
    r"|\.unity\b|\.prefab\b|\.cs\b")


def classify_domain(prompt: str, *, work_dir: Optional[Path] = None) -> str:
    """Route a task to the right execution surface: blender | unity | coding | gui.

    Blender and Unity use lossless native/headless/bridge adapters instead
    of blind AT-SPI GUI clicking.
    """
    text = (prompt or "").strip()
    if work_dir is not None:
        wd = Path(work_dir)
        if (wd / "Assets").is_dir() and (
                (wd / "Packages").is_dir()
                or any(wd.glob("Assets/**/*.unity"))
                or any(wd.glob("Assets/**/*.cs"))):
            if not _BLENDER_DOMAIN_RE.search(text):
                return "unity"
        if any(wd.glob("*.blend")):
            if not _UNITY_DOMAIN_RE.search(text):
                return "blender"
    b_hit = bool(_BLENDER_DOMAIN_RE.search(text))
    u_hit = bool(_UNITY_DOMAIN_RE.search(text))
    if b_hit and not u_hit:
        return "blender"
    if u_hit and not b_hit:
        return "unity"
    if _CODING_CUES_RE.search(text):
        return "coding"
    return "gui"

_CODING_CUES_RE = re.compile(
    r"(?i)\b(unittest|pytest|search/replace|failing test|bugfix|"
    r"traceback|syntaxerror|typeerror|valueerror|assertionerror|"
    r"patch|refactor|function|paginate|def\s+\w+)\b"
    r"|\b\w+\.py\b|\b\w+\(\)")

_COMPOUND_CUES_RE = re.compile(
    r"(?i)\b(wizard|press next|click next|next;|then go to|"
    r"confirm the dialog|confirmation dialog|multi[- ]?screen|"
    r"subpage|sub-page|attach it|open .* then|"
    r"on \w+ set .*;\s*on \w+|press finish|next screen|"
    r"step\s*1\b.*step\s*2\b|->|→)\b"
    r"|;\s*then\b|\bthen in\b|\band confirm\b")

_ARTIFACT_CUES_RE = re.compile(
    r"(?i)\b(export|save as|archive|rename .* to|write .* file|"
    r"generate .* file|create .* file|output file|download)\b"
    r"|\b[\w-]+\.(md|json|csv|txt|ini|yaml|yml|env|log|tsv)\b")

_SIMPLE_GUI_CUES_RE = re.compile(
    r"(?i)\b(dark mode|dark theme|light theme|night light|clock|"
    r"24[- ]?hour|wi-?fi|bluetooth|volume|brightness|text scaling|"
    r"screen blank|calculate|calculator|toggle|turn .* (?:on|off)|"
    r"set .* to)\b")

_ROUTER_PROMPT = (
    "Classify this desktop/coding task into exactly ONE word: "
    "compound, artifact, simple, or coding.\n"
    "- compound: multi-screen GUI workflow, wizard, or cross-app flow.\n"
    "- artifact: single-screen GUI that saves/exports/renames a file.\n"
    "- simple: single-screen GUI setting, toggle, form, or calculation.\n"
    "- coding: editing source code and passing tests.\n"
    "Task: {task}\n"
    "Category:"
)


@dataclass(frozen=True)
class Classification:
    category: str               # simple | artifact | compound | coding
    confidence: str             # explicit | high | router | failsafe
    reason: str
    used_router: bool = False
    router_decodes: int = 0


def classify_task(
    prompt: str,
    *,
    explicit_category: Optional[str] = None,
    has_repo: bool = False,
    has_stage_gate: bool = False,
    snapshot_window_count: int = 1,
    router_model: Optional[Callable[[str, Optional[str]], str]] = None,
) -> Classification:
    """Asymmetric task classifier for production practical-v2 routing.

    Cost asymmetry (measured on 7820):
    - Compound misclassified as simple -> 3B corrupts state -> 1/4 (FATAL).
    - Simple misclassified as compound -> 7B solves it -> slightly slower (SAFE).

    Therefore deterministic cues prefer ``compound`` whenever multi-screen
    transitions are plausible, and any ambiguous classification without a
    confident router verdict fails safe to ``compound`` (7B-first).
    """
    if explicit_category is not None:
        if explicit_category not in CATEGORIES:
            raise ValueError(
                f"unknown category {explicit_category!r} "
                f"(expected one of {CATEGORIES})")
        return Classification(explicit_category, "explicit",
                              "caller-specified category")

    text = (prompt or "").strip()

    # 1. Coding context or strong coding cues
    if has_repo:
        return Classification("coding", "high", "repo/coding workspace given")

    # 2. Explicit stage-gate metadata guarantees multi-screen compound GUI
    if has_stage_gate:
        return Classification("compound", "high",
                              "stage gate / predicted_check declared")

    # 3. Multi-screen / multi-stage GUI cues (checked BEFORE artifact/simple!)
    compound_hits = _COMPOUND_CUES_RE.findall(text)
    semicolon_stages = text.count(";")
    comma_clauses = len([c for c in text.split(",") if c.strip()])
    if (compound_hits or semicolon_stages >= 2
            or snapshot_window_count >= 2
            or (semicolon_stages >= 1 and "then" in text.lower())):
        return Classification(
            "compound", "high",
            f"multi-screen/stage cues detected "
            f"(hits={len(compound_hits)}, stages={semicolon_stages + 1})")

    # 4. Coding cues in prompt text (when no GUI cues dominate)
    if _CODING_CUES_RE.search(text):
        return Classification("coding", "high", "coding/test cues in prompt")

    # 5. File artifact cues on a single-screen GUI
    artifact_hits = _ARTIFACT_CUES_RE.findall(text)
    if artifact_hits and comma_clauses <= 5:
        return Classification("artifact", "high",
                              "file save/export/rename artifact cues")

    # 6. Clear single-screen simple GUI cues (short, single-stage)
    if _SIMPLE_GUI_CUES_RE.search(text) and comma_clauses <= 4 \
            and len(text) <= 220:
        return Classification("simple", "high",
                              "single-screen GUI setting/form cue")

    # 7. Ambiguous -> optional 3B router, fail-safe to compound (7B-first)!
    if router_model is not None:
        raw = (router_model(_ROUTER_PROMPT.format(task=text), None)
               or "").strip().lower()
        first = re.split(r"[\s.,:;]+", raw)[0] if raw else ""
        if first in CATEGORIES:
            return Classification(
                first, "router", f"3B router classified as {first}",
                used_router=True, router_decodes=1)
        return Classification(
            "compound", "failsafe",
            f"3B router output {raw!r} unparseable; fail-safe to compound",
            used_router=True, router_decodes=1)

    return Classification(
        "compound", "failsafe",
        "ambiguous GUI task without router; fail-safe to 7B-first compound")


# ------------------------------------------------------- clean-slate resets

def clear_directory(root: Path) -> None:
    """Remove every file and subdirectory under ``root``."""
    root = Path(root)
    if not root.exists():
        return
    for p in sorted(root.rglob("*"), reverse=True):
        if p.is_file() or p.is_symlink():
            p.unlink()
        elif p.is_dir():
            p.rmdir()


def ban_summary(history: Sequence[str], cap: int = 16) -> str:
    """One-line lossy ban summary of a failed GUI segment's actions.

    Verb+target signatures only (no values, no secrets, no screen state,
    no error trace), consecutive duplicates folded, capped.  The clean-
    slate retry sees ONLY the task + this line, never the failure
    trajectory.
    """
    sigs: list[str] = []
    for line in history:
        parts = line.split()
        if not parts or parts[0] == "wait":
            continue
        sig = (" ".join(parts[:2])
               if len(parts) > 1 and not parts[1].startswith('"')
               else parts[0])
        if not sigs or sigs[-1] != sig:
            sigs.append(sig)
    if not sigs:
        return ("Note: a previous attempt from scratch failed "
                "without applying any action; start fresh and "
                "complete every subgoal.")
    shown = sigs[:cap]
    more = f" (+{len(sigs) - cap} more)" if len(sigs) > cap else ""
    return ("Note: a previous attempt from scratch failed; do "
            "not repeat its exact action sequence: "
            + " -> ".join(shown) + more
            + ". Its state and values are discarded; re-derive "
              "values from the task and complete every subgoal.")


class FileScopeReset:
    """Clean-slate file rollback scoped to a single directory."""

    def __init__(self, scope_dir: Path,
                 files: Optional[dict[str, str]] = None):
        self.scope_dir = Path(scope_dir)
        self._snap = FileSnapshotRollback(self.scope_dir, files=files)

    def reset(self) -> dict:
        self._snap.restore()
        return {"kind": "file_scope", "dir": str(self.scope_dir), "ok": True}


class GsettingsReset:
    """Clean-slate gsettings rollback for live GNOME desktop tasks."""

    def __init__(self, keys: Sequence[tuple[str, str]],
                 runner: Optional[Callable] = None):
        self.keys = tuple(keys)
        self._runner = runner or (
            lambda argv: subprocess.run(
                list(argv), capture_output=True, text=True, timeout=15))
        self._baseline: dict[tuple[str, str], str] = {}
        self._capture()

    def _capture(self) -> None:
        for schema, key in self.keys:
            r = self._runner(["gsettings", "get", schema, key])
            if getattr(r, "returncode", 1) == 0:
                self._baseline[(schema, key)] = (r.stdout or "").strip()

    def reset(self) -> dict:
        restored = 0
        errors = []
        for (schema, key), val in self._baseline.items():
            r = self._runner(["gsettings", "set", schema, key, val])
            if getattr(r, "returncode", 1) == 0:
                restored += 1
            else:
                errors.append(f"{schema}/{key}")
        return {"kind": "gsettings", "restored": restored,
                "errors": errors, "ok": not errors}


class CallableReset:
    """Adapter wrapping a zero-arg reset callable (e.g., app restart/undo)."""

    def __init__(self, name: str, fn: Callable[[], None]):
        self.name = name
        self._fn = fn

    def reset(self) -> dict:
        self._fn()
        return {"kind": self.name, "ok": True}


class CompositeReset:
    """Compose multiple clean-slate resets (e.g. app + files + gsettings)."""

    def __init__(self, *resets):
        self._resets = list(resets)

    def reset(self) -> dict:
        steps = [r.reset() for r in self._resets]
        return {"kind": "composite", "steps": steps,
                "ok": all(s.get("ok", False) for s in steps)}


# ------------------------------------------------------- practical-v2 runtime

@dataclass
class GuiTaskSpec:
    """Runtime specification for one GUI or artifact task."""
    name: str
    prompt: str
    make_compositor: Callable[[], object]
    verify: Callable[[object], Verdict]
    category: Optional[str] = None          # auto-classified when None
    reset_strategy: Optional[object] = None # optional real-app reset
    predicted_check: Optional[Callable[[object], bool]] = None
    stage_gate_ids: tuple[str, ...] = ()
    max_steps: int = 24
    allow_predicted_sim: Optional[bool] = None  # auto False for artifact
    rule_layer: bool = True
    key_wait_containment: bool = False
    trajectory_callback: Optional[Callable[[dict], None]] = None


@dataclass
class OrchestraRunResult:
    """Unified result with deterministic verdict and full route breakdown."""
    task_name: str
    category: str
    ok: bool = False
    verdict: Optional[Verdict] = None
    classification: Optional[Classification] = None
    wall_s: float = 0.0
    rule_steps: int = 0
    native_steps: int = 0
    model_decodes: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    retries: int = 0
    rollbacks: int = 0
    swap_count: int = 0
    swap_wall_s: float = 0.0
    advisor_calls: int = 0
    advisor_status: str = ""
    advisor_tokens_in: int = 0
    advisor_tokens_out: int = 0
    fallback_14b_plan: Optional[dict] = None
    history: list[str] = field(default_factory=list)
    segments: list[dict] = field(default_factory=list)
    failure_reason: str = ""

    @property
    def tokens_total(self) -> int:
        return (self.tokens_in + self.tokens_out
                + self.advisor_tokens_in + self.advisor_tokens_out)

    def route_breakdown(self) -> dict:
        """Compact summary required for honest reporting (rule/native/model)."""
        return {
            "task": self.task_name,
            "category": self.category,
            "ok": self.ok,
            "wall_s": self.wall_s,
            "rule_steps": self.rule_steps,
            "native_steps": self.native_steps,
            "model_decodes": self.model_decodes,
            "tokens_total": self.tokens_total,
            "retries": self.retries,
            "rollbacks": self.rollbacks,
            "swap_count": self.swap_count,
            "advisor_calls": self.advisor_calls,
            "failure_reason": self.failure_reason,
        }


def _count_native_steps(history: Sequence[str]) -> int:
    return sum(1 for line in history if line.startswith("native "))


class PracticalOrchestra:
    """Production practical-v2 orchestra runtime with injectable loaders.

    Manages at most two SwapSlots (``3b`` and ``7b``) so peak residency
    stays within the 16GB budget (or 3B-only on 8GB hardware profiles).
    Defaults to ``mode="local_only"`` (zero network calls).
    """

    def __init__(
        self,
        *,
        loader_3b: Callable[[], Callable],
        loader_7b: Optional[Callable[[], Callable]] = None,
        loader_coding7b: Optional[Callable[[], Callable]] = None,
        loader_coding3b: Optional[Callable[[], Callable]] = None,
        loader_router3b: Optional[Callable[[], Callable]] = None,
        config: Optional[OrchestratorConfig] = None,
        api_guard: Optional[ApiGuard] = None,
        advisor_callable: Optional[Callable[[str], str]] = None,
        confirm_callable: Optional[Callable[[dict], bool]] = None,
        summarizer: Optional[Callable[[str], str]] = None,
        profile: HardwareProfile = PROFILE_16GB_IGPU,
        memory_governor: Optional[MemoryGovernor] = None,
        log: Optional[Callable] = None,
    ):
        self.config = config or OrchestratorConfig()  # local_only default
        self.api_guard = api_guard or ApiGuard(self.config)
        self.advisor_callable = advisor_callable
        self.confirm_callable = confirm_callable
        self.summarizer = summarizer
        self.profile = profile
        self.memory_governor = memory_governor or MemoryGovernor(log=log)
        self._infer_lock = threading.Lock()  # single-flight on shared-RAM iGPU
        self._log = log

        loaders_3b: dict[str, Callable[[], Callable]] = {"3b": loader_3b}
        if loader_coding3b is not None:
            loaders_3b["coding3b"] = loader_coding3b
        if loader_router3b is not None:
            loaders_3b["router3b"] = loader_router3b
        self.slot_3b = SwapSlot(loaders_3b, log=log)
        self._has_coding_3b = loader_coding3b is not None

        self.slot_7b: Optional[SwapSlot] = None
        if profile.has_7b and (loader_7b is not None
                               or loader_coding7b is not None):
            loaders_7b: dict[str, Callable[[], Callable]] = {}
            if loader_7b is not None:
                loaders_7b["7b"] = loader_7b
            if loader_coding7b is not None:
                loaders_7b["coding7b"] = loader_coding7b
            elif loader_7b is not None:
                loaders_7b["coding7b"] = loader_7b
            self.slot_7b = SwapSlot(loaders_7b, log=log)

        self._has_router_3b = loader_router3b is not None

    def close(self) -> None:
        """Release all loaded slots (stops any managed llama-server)."""
        self.slot_3b.release()
        if self.slot_7b is not None:
            self.slot_7b.release()

    def evict_idle_models(self) -> list[str]:
        """Release 7B if idle past TTL or host RAM/VRAM is under pressure."""
        return self.memory_governor.evict_idle(
            {"slot_3b": self.slot_3b, "slot_7b": self.slot_7b})

    def yield_for_heavy_app(self, reason: str = "heavy-dcc-op"):
        """Context manager releasing 7B VRAM/RAM before Blender render / Unity build."""
        return self.memory_governor.yield_for_heavy_app(
            [self.slot_7b], reason=reason)

    def _slot_metrics(self) -> tuple[int, float]:
        swaps = self.slot_3b.swap_count
        wall = self.slot_3b.swap_wall_s
        if self.slot_7b is not None:
            swaps += self.slot_7b.swap_count
            wall += self.slot_7b.swap_wall_s
        return swaps, round(wall, 4)

    def _single_flight(self, fn: Callable) -> Callable:
        lock = self._infer_lock

        def wrapped(prompt: str, grammar: Optional[str] = None) -> str:
            with lock:
                return fn(prompt, grammar)

        return wrapped

    def _gui_model(self, key: str) -> tuple[str, Callable]:
        if key == "7b" and self.slot_7b is not None:
            self.memory_governor.touch("slot_7b")
            return "7b", self._single_flight(self.slot_7b.model("7b"))
        self.memory_governor.touch("slot_3b")
        return "3b", self._single_flight(self.slot_3b.model("3b"))

    def _coding_model(self) -> tuple[str, Callable]:
        if self.slot_7b is not None:
            self.memory_governor.touch("slot_7b")
            return "coding7b", self._single_flight(
                self.slot_7b.model("coding7b"))
        self.memory_governor.touch("slot_3b")
        if self._has_coding_3b:
            return "coding3b", self._single_flight(
                self.slot_3b.model("coding3b"))
        return "3b", self._single_flight(self.slot_3b.model("3b"))

    def run_gui(self, spec: GuiTaskSpec) -> OrchestraRunResult:
        """Execute a GUI or artifact task with practical-v2 routing."""
        t0 = time.monotonic()
        swaps0, swap_wall0 = self._slot_metrics()

        comp = spec.make_compositor()
        snap0 = comp.snapshot()
        router_counter = (
            CountingModel(self.slot_3b.model("router3b"))
            if self._has_router_3b else None)
        clf = classify_task(
            spec.prompt,
            explicit_category=spec.category,
            has_repo=False,
            has_stage_gate=(spec.predicted_check is not None
                            or bool(spec.stage_gate_ids)),
            snapshot_window_count=len(snap0.windows),
            router_model=router_counter,
        )

        res = OrchestraRunResult(
            task_name=spec.name,
            category=clf.category,
            classification=clf,
        )
        if router_counter is not None and router_counter.calls > 0:
            res.model_decodes += router_counter.calls
            res.tokens_in += router_counter.tokens_in
            res.tokens_out += router_counter.tokens_out

        # Safety invariant: NEVER run predicted_verify simulation on
        # artifact tasks (cloned compositor shares on_act file-write closures).
        if spec.allow_predicted_sim is not None:
            use_predicted = bool(spec.allow_predicted_sim)
        else:
            use_predicted = clf.category == "compound"

        def run_segment(label: str, req_key: str, prompt: str,
                        cur_comp) -> tuple[RunResult, Verdict]:
            actual_key, raw_model = self._gui_model(req_key)
            cm = CountingModel(raw_model)

            def verify_bool(_snap) -> bool:
                return bool(spec.verify(cur_comp))

            if use_predicted:
                def predicted(clone) -> bool:
                    return bool(
                        spec.verify(clone)
                        or (spec.predicted_check is not None
                            and spec.predicted_check(clone)))
            else:
                predicted = None

            rr = run_gui_agent(
                cur_comp,
                prompt,
                cm,
                max_steps=spec.max_steps,
                verify=verify_bool,
                batch=True,
                optimistic=False,
                append_only=True,
                rule_layer=spec.rule_layer,
                key_wait_containment=spec.key_wait_containment,
                weak_transition_gate=(use_predicted
                                      and spec.predicted_check is not None),
                weak_transition_ids=frozenset(spec.stage_gate_ids),
                predicted_verify=predicted,
                trajectory_callback=spec.trajectory_callback,
                chat_template=default_chat_template(),
                **V3_GATES,
            )
            verdict = spec.verify(cur_comp)
            seg_native = _count_native_steps(rr.history)
            res.model_decodes += cm.calls
            res.tokens_in += cm.tokens_in
            res.tokens_out += cm.tokens_out
            res.rule_steps += rr.rule_steps
            res.native_steps += seg_native
            res.history.extend(rr.history)
            res.segments.append({
                "label": label,
                "model": actual_key,
                "done": rr.done,
                "failed": rr.failed,
                "verified": bool(verdict),
                "decodes": rr.decodes,
                "rule_steps": rr.rule_steps,
                "native_steps": seg_native,
                "prompt_chars": rr.prompt_chars,
                "new_chars": rr.new_chars,
                "history": list(rr.history),
            })
            return rr, verdict

        def _is_verified_success(rr: RunResult, verdict: Verdict) -> bool:
            return bool(rr.done and not rr.failed and verdict.ok)

        # Segment 1: compound -> 7B-first; simple/artifact -> rules+3B first
        if clf.category == "compound":
            first_key = "7b"
            first_label = "v2-compound7b"
        else:
            first_key = "3b"
            first_label = "v2-simple3b"

        rr, verdict = run_segment(first_label, first_key, spec.prompt, comp)

        # Segment 2: clean-slate retry on 7B+rules (never mid-state handover!)
        if not _is_verified_success(rr, verdict):
            ban = ban_summary(rr.history)
            res.retries += 1
            res.rollbacks += 1
            if spec.reset_strategy is not None:
                spec.reset_strategy.reset()
            comp = spec.make_compositor()
            rr, verdict = run_segment(
                "v2-clean-slate7b", "7b",
                spec.prompt + "\n" + ban, comp)

        # Segment 3 (optional): guarded Tier-3 advisor ONLY if not local_only
        if not _is_verified_success(rr, verdict):
            if (self.config.api_enabled
                    and self.advisor_callable is not None):
                res.rollbacks += 1
                if spec.reset_strategy is not None:
                    spec.reset_strategy.reset()
                adv = request_advice(
                    self.config,
                    self.api_guard,
                    task_id=spec.name,
                    task=spec.prompt,
                    trigger="rollback_after_max_retries",
                    api_callable=self.advisor_callable,
                    error_log=verdict.reason or "; ".join(res.history[-6:]),
                    failed_attempts=[
                        f"{s['label']}: {' '.join(s['history'][-3:])}"
                        for s in res.segments
                    ],
                    summarizer=self.summarizer,
                    confirm=self.confirm_callable,
                )
                res.advisor_status = adv.status
                if adv.status in ("memo", "invalid_memo"):
                    res.advisor_calls += 1
                    if adv.context is not None:
                        res.advisor_tokens_in += adv.context.est_input_tokens
                    if adv.memo is not None:
                        res.advisor_tokens_out += adv.memo.est_output_tokens
                if adv.status == "memo" and adv.memo is not None:
                    res.retries += 1
                    comp = spec.make_compositor()
                    rr, verdict = run_segment(
                        "post-advisor7b", "7b",
                        spec.prompt + "\n\nAdvisor memo:\n" + adv.memo.text,
                        comp)
            elif self.config.mode == "local_only":
                # Record 14B fallback plan metadata without network I/O.
                plan = plan_fallback_14b(self.config,
                                         ram_gb=self.profile.ram_gb)
                res.fallback_14b_plan = {
                    "model": plan.model,
                    "est_ram_gb": plan.est_ram_gb,
                    "fits_ram": plan.fits_16gb,
                    "steps": list(plan.steps),
                }

        swaps1, swap_wall1 = self._slot_metrics()
        res.swap_count = swaps1 - swaps0
        res.swap_wall_s = round(swap_wall1 - swap_wall0, 4)
        res.ok = _is_verified_success(rr, verdict)
        res.verdict = verdict
        if not res.ok:
            res.failure_reason = (
                verdict.reason
                or (rr.errors[-1] if rr.errors else "postcondition not met"))
        res.wall_s = round(time.monotonic() - t0, 3)
        return res

    def run_coding(
        self,
        *,
        name: str,
        root: Path,
        task: str,
        issue: str = "",
        allowed_files: Optional[Sequence[str]] = None,
        test_files: Optional[Sequence[str]] = None,
        max_attempts: int = MAX_CODING_ATTEMPTS,
        chat_template: bool = True,
        compressed: bool = True,
        verify_cmd: Optional[Sequence[str]] = None,
        verify_timeout: int = 60,
        require_initial_fail: bool = False,
        rollback=None,
        tier0_templates: bool = False,
        templates: Sequence[Tier0TemplateFn] = DEFAULT_TIER0_TEMPLATES,
        decisions_context: str = "",
        repo_context: str = "",
        hint: str = "",
        repo_map: str = "",
    ) -> OrchestraRunResult:
        """Execute a coding task via the 7B-instruct ChatML SwapSlot."""
        t0 = time.monotonic()
        swaps0, swap_wall0 = self._slot_metrics()
        model_label, coding_model = self._coding_model()

        clf = classify_task(task, has_repo=True)
        cres: CodingResult = run_coding_task(
            root=root,
            task=task,
            model=coding_model,
            task_id=name,
            issue=issue,
            allowed_files=allowed_files,
            test_files=test_files,
            max_attempts=max_attempts,
            chat_template=chat_template,
            compressed=compressed,
            verify_cmd=verify_cmd,
            verify_timeout=verify_timeout,
            require_initial_fail=require_initial_fail,
            rollback=rollback,
            tier0_templates=tier0_templates,
            templates=templates,
            decisions_context=decisions_context,
            repo_context=repo_context,
            hint=hint,
            orchestrator_config=self.config,
            api_guard=self.api_guard,
            advisor_callable=self.advisor_callable,
            confirm_callable=self.confirm_callable,
            summarizer=self.summarizer,
            repo_map=repo_map,
            model_label=model_label,
        )

        swaps1, swap_wall1 = self._slot_metrics()
        res = OrchestraRunResult(
            task_name=name,
            category="coding",
            ok=cres.ok,
            verdict=cres.verdict,
            classification=clf,
            wall_s=round(time.monotonic() - t0, 3),
            rule_steps=cres.rule_steps,
            native_steps=0,
            model_decodes=cres.model_decodes,
            tokens_in=cres.tokens_in,
            tokens_out=cres.tokens_out,
            retries=cres.retries,
            rollbacks=cres.rollbacks,
            swap_count=swaps1 - swaps0,
            swap_wall_s=round(swap_wall1 - swap_wall0, 4),
            advisor_calls=cres.advisor_calls,
            advisor_status=cres.advisor_status,
            advisor_tokens_in=cres.advisor_tokens_in,
            advisor_tokens_out=cres.advisor_tokens_out,
            history=list(cres.history),
            segments=list(cres.segments),
            failure_reason=cres.failure_reason,
        )
        if not res.ok and self.config.mode == "local_only":
            plan = plan_fallback_14b(self.config, ram_gb=self.profile.ram_gb)
            res.fallback_14b_plan = {
                "model": plan.model,
                "est_ram_gb": plan.est_ram_gb,
                "fits_ram": plan.fits_16gb,
                "steps": list(plan.steps),
            }
        return res

    def run_blender(
        self,
        *,
        name: str,
        work_dir: Path,
        blend_path: Path,
        task: str,
        verify: Callable[[Optional[dict], Path], Verdict],
        blender_bin: str,
        tier0_ops: Optional[Sequence[dict]] = None,
        max_attempts: int = MAX_CODING_ATTEMPTS,
        chat_template: bool = True,
        timeout: int = 120,
        runner: Optional[Callable] = None,
    ) -> OrchestraRunResult:
        """Execute a Blender 3D task via Tier-0 bpy ops or 7B+ChatML SwapSlot."""
        t0 = time.monotonic()
        swaps0, swap_wall0 = self._slot_metrics()
        _, coding_model = self._coding_model()

        from .blender_bridge import run_blender_task  # lazy: not in first wave
        bres = run_blender_task(
            work_dir=work_dir,
            blend_path=blend_path,
            task=task,
            verify=verify,
            blender_bin=blender_bin,
            model=coding_model,
            tier0_ops=tier0_ops,
            max_attempts=max_attempts,
            chat_template=chat_template,
            timeout=timeout,
            runner=runner,
            orchestrator_config=self.config,
            api_guard=self.api_guard,
            advisor_callable=self.advisor_callable,
            confirm_callable=self.confirm_callable,
            task_id=name,
        )
        swaps1, swap_wall1 = self._slot_metrics()
        return OrchestraRunResult(
            task_name=name,
            category="blender",
            ok=bres.ok,
            verdict=bres.verdict,
            wall_s=round(time.monotonic() - t0, 3),
            rule_steps=bres.rule_steps,
            native_steps=bres.rule_steps,  # headless bpy native bypass
            model_decodes=bres.model_decodes,
            tokens_in=bres.tokens_in,
            tokens_out=bres.tokens_out,
            retries=bres.retries,
            rollbacks=bres.rollbacks,
            swap_count=swaps1 - swaps0,
            swap_wall_s=round(swap_wall1 - swap_wall0, 4),
            advisor_calls=bres.advisor_calls,
            history=list(bres.history),
            segments=list(bres.segments),
            failure_reason=bres.failure_reason,
        )

    def run_unity(
        self,
        *,
        name: str,
        project_root: Path,
        task: str,
        verify: Callable[[Path], Verdict],
        allowed_files: Sequence[str] = (),
        test_files: Sequence[str] = (),
        scene_relpath: Optional[str] = None,
        tier0_ops: Optional[Sequence[dict]] = None,
        check_meta_integrity: bool = True,
        max_attempts: int = MAX_CODING_ATTEMPTS,
        chat_template: bool = True,
    ) -> OrchestraRunResult:
        """Execute a Unity C#/YAML task via Tier-0 ops or 7B+ChatML SwapSlot."""
        t0 = time.monotonic()
        swaps0, swap_wall0 = self._slot_metrics()
        _, coding_model = self._coding_model()

        from .unity_bridge import run_unity_task  # lazy: not in first wave
        ures = run_unity_task(
            project_root=project_root,
            task=task,
            verify=verify,
            allowed_files=allowed_files,
            test_files=test_files,
            scene_relpath=scene_relpath,
            model=coding_model,
            tier0_ops=tier0_ops,
            check_meta_integrity=check_meta_integrity,
            max_attempts=max_attempts,
            chat_template=chat_template,
            orchestrator_config=self.config,
            api_guard=self.api_guard,
            advisor_callable=self.advisor_callable,
            confirm_callable=self.confirm_callable,
            task_id=name,
        )
        swaps1, swap_wall1 = self._slot_metrics()
        return OrchestraRunResult(
            task_name=name,
            category="unity",
            ok=ures.ok,
            verdict=ures.verdict,
            wall_s=round(time.monotonic() - t0, 3),
            rule_steps=ures.rule_steps,
            native_steps=ures.rule_steps,
            model_decodes=ures.model_decodes,
            tokens_in=ures.tokens_in,
            tokens_out=ures.tokens_out,
            retries=ures.retries,
            rollbacks=ures.rollbacks,
            swap_count=swaps1 - swaps0,
            swap_wall_s=round(swap_wall1 - swap_wall0, 4),
            advisor_calls=ures.advisor_calls,
            history=list(ures.history),
            segments=list(ures.segments),
            failure_reason=ures.failure_reason,
        )
