"""16GB orchestra: planner (rare, larger) + operator (per-step, small).

The planner decomposes a task into a checklist of subgoals, each with
optional commit-gate ids (buttons the operator may not press until the
final subgoal). The operator executes one subgoal at a time through
run_task. Verification is deterministic when a verify callable exists;
a model verifier is only a fallback (see ORCHESTRA-16GB.md).

Planner output contract (JSON, GBNF-constrainable):
  {"subgoals": [{"task": "...", "gate": ["b-save"]}, ...]}

Decomposition is enforced, not requested (2026-12-16: the 7B planner
returned a single subgoal for settings-full and orchestra-7b-1.5b
scored 2/4).  planner_grammar() makes a one-subgoal plan undecodable
unless it is an explicit terminal plan ("DONE: ..." already satisfied
/ "FAIL: ..." impossible); validate_plan() applies the same rule to
unconstrained output, and run_orchestra retries the planner once with
the rejection reason before falling back.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Callable, Optional

from .agent import Model, RunResult, run_task
from .commit import gate_for_subgoal
from .compositor import MockCompositor
from .model import Snapshot
from .serialize import to_lines

PLANNER_PROMPT = """You decompose a desktop task into a checklist for a small operator model.
Reply with JSON only: {{"subgoals": [{{"task": "...", "gate": ["<button-id>", ...]}}, ...]}}
Rules:
- At least 2 subgoals, at most 8. One concrete change or one screen
  transition per subgoal, in order. Name exact values. Never return
  the whole task as a single subgoal.
- Put commit buttons (Save/Apply/OK) in "gate" of every subgoal except
  the last; the final subgoal presses the commit button and finishes.
- Only two single-subgoal plans are allowed: already satisfied on
  screen -> {{"task": "DONE: <why>", "gate": []}}; impossible (target
  disabled/missing) -> {{"task": "FAIL: <reason>", "gate": []}}.

Task: {task}
Snapshot:
{snapshot}
"""


@dataclass
class Subgoal:
    task: str
    gate: frozenset = frozenset()


@dataclass
class OrchestraResult:
    done: bool = False
    failed: bool = False
    subgoals: list = field(default_factory=list)
    planner_calls: int = 0
    planner_retries: int = 0
    planner_grammar_used: bool = False
    operator: Optional[RunResult] = None  # aggregated counters
    history: list = field(default_factory=list)
    errors: list = field(default_factory=list)


def parse_plan(text: str) -> list[Subgoal]:
    """Parse planner JSON; tolerant of surrounding prose/code fences."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("planner output has no JSON object")
    data = json.loads(text[start:end + 1])
    raw = data["subgoals"]
    if not isinstance(raw, list) or not 1 <= len(raw) <= 8:
        raise ValueError("subgoals must be a list of 1..8")
    plan = []
    for item in raw:
        task = str(item["task"]).strip()
        if not task:
            raise ValueError("empty subgoal task")
        gate = frozenset(str(g) for g in item.get("gate", []))
        plan.append(Subgoal(task, gate))
    return plan


def planner_grammar(snapshot: Snapshot, min_subgoals: int = 2,
                    max_subgoals: int = 8) -> str:
    """GBNF for the planner contract with decomposition forced.

    A plan is either >=min_subgoals subgoals, or exactly one terminal
    subgoal whose task starts "DONE: "/"FAIL: ".  Gate ids are limited
    to buttons/links present in the snapshot, so the planner cannot
    invent gate targets either.
    """
    if not 2 <= min_subgoals <= max_subgoals <= 8:
        raise ValueError("want 2 <= min_subgoals <= max_subgoals <= 8")
    q = json.dumps  # GBNF string literal for a piece of JSON text
    gate_ids = [n.id for n, eff in snapshot.walk_effective()
                if eff and n.kind in ("btn", "lnk")
                and n.pressable]
    if gate_ids:
        gate_id = " | ".join(q(json.dumps(i)) for i in gate_ids)
        gate_list = f'{q("[")} ws (gate-id (ws {q(",")} ws gate-id)*)? ws {q("]")}'
    else:
        gate_id = q('""')
        gate_list = f'{q("[")} ws {q("]")}'
    multi = " | ".join(
        "subgoal" + f' (ws {q(",")} ws subgoal)' * (k - 1)
        for k in range(min_subgoals, max_subgoals + 1))
    lines = [
        f'root ::= {q("{")} ws {q(chr(34)+"subgoals"+chr(34))} ws {q(":")} '
        f'ws {q("[")} ws plan ws {q("]")} ws {q("}")}',
        f"plan ::= terminal | {multi}",
        f'terminal ::= {q("{")} ws {q(chr(34)+"task"+chr(34))} ws {q(":")} '
        f'ws terminal-task (ws {q(",")} ws {q(chr(34)+"gate"+chr(34))} '
        f'ws {q(":")} ws {q("[")} ws {q("]")})? ws {q("}")}',
        f'terminal-task ::= {q(chr(34))} ({q("DONE: ")} | {q("FAIL: ")}) '
        f'chars {q(chr(34))}',
        f'subgoal ::= {q("{")} ws {q(chr(34)+"task"+chr(34))} ws {q(":")} '
        f'ws string (ws {q(",")} ws {q(chr(34)+"gate"+chr(34))} ws {q(":")} '
        f'ws gate-list)? ws {q("}")}',
        f"gate-list ::= {gate_list}",
        f"gate-id ::= {gate_id}",
        f'string ::= {q(chr(34))} chars {q(chr(34))}',
        'chars ::= ([^"\\\\\\n] | "\\\\" (["\\\\/bfnrt] | "u" [0-9a-fA-F] [0-9a-fA-F] [0-9a-fA-F] [0-9a-fA-F]))*',
        r'ws ::= [ \t\n]*',
    ]
    return chr(10).join(lines) + chr(10)


def validate_plan(plan: list[Subgoal], snapshot: Snapshot) -> None:
    """Semantic half of the grammar, for unconstrained planner output.

    Raises ValueError with a reason suitable for one retry prompt.
    """
    ids = {n.id for n in snapshot.walk()}
    for sub in plan:
        if len(sub.task) > 160:
            raise ValueError(f"subgoal too long ({len(sub.task)} chars); "
                             "one concrete change per subgoal")
        unknown = sub.gate - ids
        if unknown:
            raise ValueError(f"gate ids not on screen: {sorted(unknown)}")
    if len(plan) == 1:
        if not plan[0].task.startswith(("DONE:", "FAIL:")):
            raise ValueError(
                "single-subgoal plan rejected: decompose into at least "
                "2 subgoals (one change / screen transition each), or "
                "use a single DONE:/FAIL: terminal subgoal")
        if plan[0].gate:
            raise ValueError("terminal DONE:/FAIL: subgoal must not gate")
        return
    for sub in plan:
        if sub.task.startswith(("DONE:", "FAIL:")):
            raise ValueError("DONE:/FAIL: is only allowed as the sole subgoal")
    if plan[-1].gate:
        raise ValueError("final subgoal must not gate the commit button "
                         "it has to press")
    for a, b in zip(plan, plan[1:]):
        if a.task == b.task:
            raise ValueError(f"duplicate consecutive subgoal: {a.task!r}")


def run_orchestra(compositor: MockCompositor, task: str,
                  planner: Model, operator: Model,
                  verify: Optional[Callable[[Snapshot], bool]] = None,
                  max_steps_per_subgoal: int = 6,
                  use_planner_grammar: bool = True,
                  enforce_decomposition: bool = True,
                  trajectory_callback: Optional[
                      Callable[[dict], None]] = None) -> OrchestraResult:
    """Plan once (one retry on a rejected plan), then execute subgoals
    with the commit gate applied.

    ``trajectory_callback`` (opt-in, default None = unchanged) is
    forwarded to every operator subgoal's run_task, so each subgoal
    emits its own run_start/step/verdict trajectory events."""
    snap = compositor.snapshot()
    prompt = PLANNER_PROMPT.format(task=task, snapshot=to_lines(snap))
    grammar = (planner_grammar(snap)
               if use_planner_grammar and enforce_decomposition else "")
    result = OrchestraResult(planner_grammar_used=bool(grammar))
    plan = None
    for attempt in range(2 if enforce_decomposition else 1):
        result.planner_calls += 1
        try:
            candidate = parse_plan(planner(prompt, grammar))
            if enforce_decomposition:
                validate_plan(candidate, snap)
            plan = candidate
            break
        except Exception as exc:
            result.errors.append(f"planner attempt {attempt + 1} rejected: {exc}")
            if attempt == 0:
                result.planner_retries += 1
                prompt += (f"\nYour previous plan was rejected: {exc}\n"
                           "Reply with a corrected JSON plan only.\n")
    if plan is None:  # planner failure -> single-subgoal fallback
        plan = [Subgoal(task)]
    result.subgoals = plan

    agg = RunResult()
    for i, sub in enumerate(plan):
        last = i == len(plan) - 1
        op_task = sub.task
        if op_task.startswith("DONE:"):
            op_task = "Already done. Finish without acting."
        elif op_task.startswith("FAIL:"):
            op_task = ("Fail with this reason, do not act: "
                       + op_task[len("FAIL:"):].strip())
        r = run_task(compositor, op_task, operator,
                     max_steps=max_steps_per_subgoal,
                     verify=verify if last else None,
                     batch=True, optimistic=False, append_only=True,
                     # Runtime auto-gate (commit.py) unions with the
                     # planner's gate ids, recomputed from the live
                     # snapshot so mid-task dialogs are covered too.
                     blocked_act_ids=gate_for_subgoal(
                         compositor.snapshot(), sub.gate, is_final=last),
                     trajectory_callback=trajectory_callback)
        for k in ("decodes", "grammar_decodes", "optimistic_hits",
                  "fallbacks", "actions_applied", "prompt_chars",
                  "new_chars", "compactions"):
            setattr(agg, k, getattr(agg, k) + getattr(r, k))
        agg.batch_sizes += r.batch_sizes
        agg.history += r.history
        agg.errors += r.errors
        agg.done, agg.failed = r.done, r.failed
        if r.failed:
            break
    result.operator = agg
    result.history = agg.history
    result.errors += agg.errors
    result.done = agg.done and (verify is None
                                or verify(compositor.snapshot()))
    result.failed = agg.failed
    return result
