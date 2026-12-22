"""1-shot Architecture & Contract-First DAG Planner (design/implementation split).

Separates multi-file architectural planning (run ONCE per epic) from
single-file 7B local implementation (run across N units):

1. ``validate_contract_first_plan(units)`` deterministically enforces:
   - Full ``validate_dag`` invariants (postcondition mandatory, acyclic,
     ordered scope overlaps).
   - Small-unit cap: each ``coding`` unit touches at most 2 files
     (keeps 7B inside its measured high-accuracy sweet spot).
   - Contract-first ordering: units referencing ``contract_files`` must
     depend (directly or transitively) on the ``contract`` unit that owns
     those files.
   - Multi-unit epics (>=2 coding units) must terminate with a ``verify``
     integration unit.
2. ``design_project_dag(...)`` supports two strictly separated paths:
   - ``local_only`` (default): yields resident 7B via ``MemoryGovernor``,
     loads an injectable one-shot architect model (e.g., temporary 14B
     CPU-mmap swap per ``plan_fallback_14b`` or dedicated 7B planner),
     validates with 1 reasoned retry, and **immediately unloads** via
     ``.close()`` so 16GB RAM returns to 3B+7B execution.
   - ``api_architect`` (opt-in): optionally requests a <=300-token
     architectural review memo via ``aios.orchestrator.request_advice``
     under all 4 breakwaters (never fires in ``local_only``).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional, Sequence

from .blackboard import (DagValidationError, ProjectUnit, reachable,
                         validate_dag)
from .memory_guard import MemoryGovernor
from .orchestrator import (ApiGuard, OrchestratorConfig, plan_fallback_14b,
                           request_advice)
from .repo_map import ArchRule, build_repo_map, verify_arch_rules

ARCHITECT_PROMPT = """\
You are a software architect decomposing a multi-file goal into a small,
contract-first task DAG for a local 7B coding worker.
Reply with JSON ONLY:
{{
  "decisions": [{{"area": "global", "summary": "..."}}],
  "arch_rules": [{{"kind": "forbid_import", "source_prefix": "domain/", "target_prefix": "ui/", "reason": "..."}}],
  "units": [
    {{"unit_id": "u1-contract", "title": "...", "kind": "contract",
      "goal": "...", "allowed_scope": ["contracts.py"],
      "depends_on": [],
      "postcondition": {{"kind": "file", "target": "contracts.py"}}}},
    {{"unit_id": "u2-impl", "title": "...", "kind": "coding",
      "goal": "...", "allowed_scope": ["mod.py"],
      "contract_files": ["contracts.py"],
      "depends_on": ["u1-contract"],
      "postcondition": {{"kind": "tests"}}}},
    {{"unit_id": "u3-verify", "title": "...", "kind": "verify",
      "goal": "Run full integration tests", "allowed_scope": [],
      "depends_on": ["u2-impl"],
      "postcondition": {{"kind": "tests"}}}}
  ]
}}
Rules:
- Every unit MUST have a machine-checkable postcondition.
- Each `coding` unit may touch AT MOST 2 files in `allowed_scope`.
- Define shared interfaces/schemas FIRST in a `contract` unit, and list
  them in `contract_files` of downstream `coding` units.
- Any multi-unit coding epic (>=2 coding units) MUST end with a `verify` unit.
- No cycles; unordered units must not share files in `allowed_scope`.

GOAL: {goal}

CURRENT REPO MAP:
{repo_map}
"""


def validate_contract_first_plan(
    units: Sequence[ProjectUnit],
    *,
    max_files_per_coding_unit: int = 2,
    require_final_verify_for_multi: bool = True,
) -> list[str]:
    """Deterministically enforce contract-first multi-file DAG invariants."""
    topo = validate_dag(units)
    by_id = {u.unit_id: u for u in units}
    dep_adj = {u.unit_id: set(u.depends_on) for u in units}
    ancestors = {uid: reachable(dep_adj, uid) for uid in by_id}

    # Map each contract file -> owning contract unit_id
    contract_owners: dict[str, str] = {}
    for u in units:
        if u.kind == "contract":
            for f in u.allowed_scope:
                contract_owners[f] = u.unit_id

    coding_ids: list[str] = []
    verify_ids: list[str] = []
    for u in units:
        if u.kind == "coding":
            coding_ids.append(u.unit_id)
            if len(u.allowed_scope) > max_files_per_coding_unit:
                raise DagValidationError(
                    f"unit {u.unit_id!r} touches {len(u.allowed_scope)} files "
                    f"(max {max_files_per_coding_unit} per coding unit; split it)")
            for cf in u.contract_files:
                owner = contract_owners.get(cf)
                if owner and owner not in ancestors[u.unit_id]:
                    raise DagValidationError(
                        f"unit {u.unit_id!r} uses contract {cf!r} owned by "
                        f"{owner!r} without depending on it")
        elif u.kind == "verify":
            verify_ids.append(u.unit_id)

    if require_final_verify_for_multi and len(coding_ids) >= 2:
        if not verify_ids:
            raise DagValidationError(
                "multi-file epic (>=2 coding units) must end with a 'verify' "
                "integration unit")
        # At least one verify unit must transitively cover all coding units.
        covered = any(
            all(cid in ancestors[vid] for cid in coding_ids)
            for vid in verify_ids)
        if not covered:
            raise DagValidationError(
                "final 'verify' unit must depend (directly or transitively) "
                "on every coding unit")

    return topo


@dataclass
class ArchitectPlan:
    decisions: list[dict] = field(default_factory=list)
    arch_rules: list[ArchRule] = field(default_factory=list)
    dropped_arch_rules: list[str] = field(default_factory=list)
    units: list[ProjectUnit] = field(default_factory=list)
    topo_order: list[str] = field(default_factory=list)
    planner_calls: int = 0
    source: str = "local"          # local | local_14b_swap | api_reviewed
    fallback_14b_plan: Optional[dict] = None
    advisor_memo: str = ""
    advisor_status: str = ""


def _parse_architect_json(text: str) -> tuple[list[dict], list[ArchRule], list[ProjectUnit]]:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise DagValidationError("architect output contains no JSON object")
    data = json.loads(text[start:end + 1])
    raw_units = data.get("units")
    if not isinstance(raw_units, list) or not raw_units:
        raise DagValidationError("architect JSON needs non-empty 'units' list")
    units = [ProjectUnit.from_spec_dict(item) for item in raw_units]
    decisions = [
        {"area": str(d.get("area", "global")),
         "summary": str(d.get("summary", "")).strip()}
        for d in (data.get("decisions") or [])
        if isinstance(d, dict) and str(d.get("summary", "")).strip()
    ]
    rules: list[ArchRule] = []
    for r in (data.get("arch_rules") or []):
        if isinstance(r, dict) and r.get("kind"):
            rules.append(ArchRule(
                kind=str(r["kind"]),
                source_prefix=str(r.get("source_prefix", "")),
                target_prefix=str(r.get("target_prefix", "")),
                max_lines=int(r.get("max_lines", 300)),
                reason=str(r.get("reason", "")),
            ))
    return decisions, rules, units


def design_project_dag(
    project_root: Path,
    goal: str,
    architect_loader: Callable[[], Callable[[str, str], str]],
    *,
    yield_slots: Sequence[object] = (),
    memory_governor: Optional[MemoryGovernor] = None,
    config: Optional[OrchestratorConfig] = None,
    api_guard: Optional[ApiGuard] = None,
    advisor_callable: Optional[Callable[[str], str]] = None,
    confirm_callable: Optional[Callable[[dict], bool]] = None,
    max_retries: int = 1,
    is_14b_swap: bool = False,
    task_id: str = "architect-plan",
) -> ArchitectPlan:
    """Run one-shot architecture planning, validate DAG, and immediately unload.

    Guarantees:
    - Resident 7B slots in ``yield_slots`` are released BEFORE loading the
      architect model (prevents 16GB shared-RAM OOM on 14B CPU swap).
    - Architect model's ``.close()`` is ALWAYS called in ``finally`` so its
      memory is freed immediately once planning finishes.
    - External advisor review fires ONLY when ``config.mode == "api_architect"``
      AND ``api_enabled`` AND confirmed (ZERO network calls in ``local_only``).
    """
    cfg = config or OrchestratorConfig(mode="local_only")
    gov = memory_governor or MemoryGovernor()
    rmap = build_repo_map(Path(project_root))
    map_lines = rmap.to_compact_lines(max_files=40) or "(empty project)"

    adv_memo = ""
    adv_status = ""
    if (cfg.mode == "api_architect" and cfg.api_enabled
            and advisor_callable is not None):
        guard = api_guard or ApiGuard(cfg)
        adv = request_advice(
            cfg, guard,
            task_id=task_id, task=goal, trigger="architect_plan",
            api_callable=advisor_callable, repo_map=map_lines,
            confirm=confirm_callable)
        adv_status = adv.status
        if adv.status == "memo" and adv.memo is not None:
            adv_memo = adv.memo.text

    prompt = ARCHITECT_PROMPT.format(goal=goal.strip(), repo_map=map_lines)
    if adv_memo:
        prompt += f"\n\nARCHITECT REVIEW MEMO (follow):\n{adv_memo}\n"

    fb14 = (plan_fallback_14b(cfg) if is_14b_swap else None)
    last_err: Optional[Exception] = None
    calls = 0

    with gov.yield_for_heavy_app(yield_slots, reason="architect-1shot-plan"):
        arch_model = architect_loader()
        try:
            for attempt in range(max_retries + 1):
                calls += 1
                raw = arch_model(prompt, "") or ""
                try:
                    decisions, rules, units = _parse_architect_json(raw)
                    topo = validate_contract_first_plan(units)
                    # Filter out proposed ArchRules that already contradict the
                    # existing baseline repository (e.g., an architect emitting
                    # `ui/ !-> domain/` when the starter UI imports domain/).
                    accepted_rules: list[ArchRule] = []
                    dropped_rules: list[str] = []
                    for r in rules:
                        av = verify_arch_rules(Path(project_root), (r,), repo_map=rmap)
                        if av.ok:
                            accepted_rules.append(r)
                        else:
                            dropped_rules.append(
                                f"{r.kind}:{r.source_prefix}->{r.target_prefix} ({av.reason[:120]})"
                            )
                    return ArchitectPlan(
                        decisions=decisions,
                        arch_rules=accepted_rules,
                        dropped_arch_rules=dropped_rules,
                        units=units,
                        topo_order=topo,
                        planner_calls=calls,
                        source=("api_reviewed" if adv_memo
                                else "local_14b_swap" if is_14b_swap
                                else "local"),
                        fallback_14b_plan=(
                            {"model": fb14.model, "est_ram_gb": fb14.est_ram_gb,
                             "fits_16gb": fb14.fits_16gb}
                            if fb14 is not None else None),
                        advisor_memo=adv_memo,
                        advisor_status=adv_status,
                    )
                except Exception as exc:
                    last_err = exc
                    if attempt < max_retries:
                        prompt += (
                            f"\nYour previous DAG was rejected: {exc}\n"
                            "Fix the error and reply with valid JSON only.\n")
        finally:
            closer = getattr(arch_model, "close", None)
            if callable(closer):
                closer()

    raise DagValidationError(
        f"architect DAG rejected after {calls} call(s): {last_err}")
