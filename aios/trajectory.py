"""Trajectory logging: JSONL record of every agent turn.

Purpose (2026-12-16): trajectory logs are the raw material for three
later loops -- failure classification without re-running a 10-minute
measurement, cloud-AI setup packs generated from observed failures,
and distillation data (verified trajectories only).  So each step is
recorded as one self-contained JSONL line::

    {"type": "step", "task": ..., "step": 3,
     "snapshot": {"rev": 4, "hash": "<sha256>", "lines": [...],
                  "nodes": [{id, kind, label, value, ...}, ...]},
     "actions": [{verb, target, arg, amount, line}, ...],
     "applied": 2, "raw": [...], "error": null,
     "verdict": "ok" | "error" | "done" | "fail",
     "tags": ["commit_early", ...]}

plus a ``run_start`` line and a final ``verdict`` line carrying the
run outcome and the aggregated failure tags.

Redaction is not optional: logs are exactly the artifact that may
leave the device (setup-time cloud optimisation), so secret node
values never appear -- not in snapshot lines/nodes (serialize.py
already masks them), not in ``set`` args aimed at secret nodes, not
in raw model output, errors, history, summary, or the task text
(known secret values, plus a quoted literal following a
password/passcode keyword in the task).  A secret value the runtime
has never seen in a snapshot and that is not keyword-marked in the
task cannot be recognised; that residual risk is why redaction also
runs again before any upload (setup_payload.assert_redacted).

Failure tags are deterministic heuristics over the step, computed by
``detect_step_tags`` -- they label candidates for classification,
they are not verdicts:

- ``dummy_mutation_then_done``: a no-op state action (set/sel/chk/scr
  to the current value) followed by done/commit with no real change
  in between (Gemini's predicted dummy-mutation escape).
- ``toggle_oscillation``: same chk flipped back and forth
  (on->off->on or off->on->off in applied actions).
- ``set_value_mismatch``: applied set/sel whose read-back value in
  the after-snapshot differs from the intended arg, or whose arg is
  a copy of the field label that the task never asked for (the
  observed ``set t-name "Display name"`` corruption).
- ``target_absent_in_pruned_tree``: an action (parsed or raw) naming
  a node absent from the snapshot the model was shown.  The runtime
  cannot distinguish "pruned away" from "hallucinated" -- both mean
  the presented tree did not contain the target.
- ``fail_escape``: fail attempted/applied with no deterministic
  impossibility and no real progress -- fail as the new escape hatch
  once done/wait/close are contained.
- ``commit_early``: strong-commit act (commit.py classification)
  rejected by a gate, or applied before any real state change.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Callable, Iterable, Optional, Sequence

from .actions import Action
from .commit import auto_gate_ids
from .model import Snapshot
from .serialize import to_lines

FAILURE_TAGS = (
    "dummy_mutation_then_done",
    "toggle_oscillation",
    "set_value_mismatch",
    "target_absent_in_pruned_tree",
    "fail_escape",
    "commit_early",
)

STATE_VERBS = ("set", "sel", "chk", "scr")
REDACTED = "***"

# Quoted literal after a password-ish keyword in free task text:
# 'set the password to "hunter2"' / 'パスワードを"hunter2"に'.
_TASK_SECRET_RE = re.compile(
    r"((?:password|passcode|passwd|pin|パスワード|暗証番号)[^\"\n]{0,24})"
    r'"(?:[^"\\]|\\.)*"', re.I)
# set/sel line aimed at a node id, for redacting raw/history lines.
_SET_LINE_RE = re.compile(r'^(\s*(?:set|sel)\s+(\S+)\s+)"(?:[^"\\]|\\.)*"')
_RAW_TARGET_RE = re.compile(
    r"^\s*(?:act|set|sel|chk|scr|win)\s+([A-Za-z][A-Za-z0-9_-]*)")
_RAW_SET_RE = re.compile(
    r'^\s*(?:set|sel)\s+([A-Za-z][A-Za-z0-9_-]*)\s+"((?:[^"\\]|\\.)*)"')


# ------------------------------------------------------------------
# Redaction
# ------------------------------------------------------------------

def secret_values(snapshot: Snapshot) -> set[str]:
    """Non-empty values of secret nodes (never to be logged)."""
    return {n.value for n in snapshot.walk()
            if n.secret and n.value}


def secret_ids(snapshot: Snapshot) -> set[str]:
    return {n.id for n in snapshot.walk() if n.secret}


def redact_text(text: str, secrets: Iterable[str] = ()) -> str:
    out = text or ""
    for secret in sorted({s for s in secrets if s}, key=len,
                         reverse=True):
        out = out.replace(secret, REDACTED)
    return out


def redact_task(task: str, secrets: Iterable[str] = ()) -> str:
    out = redact_text(task, secrets)
    return _TASK_SECRET_RE.sub(r'\1"' + REDACTED + '"', out)


def redact_line(line: str, secret_node_ids: Iterable[str] = (),
                secrets: Iterable[str] = ()) -> str:
    """Redact one action/history/raw line."""
    ids = set(secret_node_ids)
    m = _SET_LINE_RE.match(line or "")
    if m and m.group(2) in ids:
        line = m.group(1) + f'"{REDACTED}"' + line[m.end():]
    return redact_text(line, secrets)


def learn_secrets_from_raw(lines: Sequence[str],
                           secret_node_ids: Iterable[str]) -> set[str]:
    """Values the model tried to write into secret nodes.

    Those strings are secrets from now on (they may be the intended
    password from the task), so later events redact them everywhere.
    """
    ids = set(secret_node_ids)
    found = set()
    for line in lines:
        m = _RAW_SET_RE.match(line or "")
        if m and m.group(1) in ids:
            try:
                found.add(json.loads(f'"{m.group(2)}"'))
            except json.JSONDecodeError:
                found.add(m.group(2))
    return {s for s in found if s}


# ------------------------------------------------------------------
# Snapshot / action records
# ------------------------------------------------------------------

def snapshot_record(snapshot: Snapshot,
                    secrets: Iterable[str] = ()) -> dict:
    """Hash + lines + flat nodes, secret values masked throughout."""
    known = set(secrets) | secret_values(snapshot)
    lines = [redact_text(ln, known)
             for ln in to_lines(snapshot).splitlines()]
    if len(lines) <= 1:
        # Empty snapshot must be explicit in the log, not just
        # '@rev N' (Tier2 Calc: label analysis was blocked
        # because empty looked like a capture bug).
        lines.append("(no windows in snapshot)")
    nodes = []
    for node in snapshot.walk():
        rec: dict = {"id": node.id, "kind": node.kind,
                     "label": redact_text(node.label, known)}
        if node.value is not None:
            rec["value"] = REDACTED if node.secret else redact_text(
                node.value, known)
        if node.options:
            rec["options"] = [redact_text(o, known)
                              for o in node.options]
        if node.checked is not None:
            rec["checked"] = node.checked
        if not node.enabled:
            rec["enabled"] = False
        if node.focused:
            rec["focused"] = True
        if getattr(node, "accessible_id", ""):
            # Set CK: aid attribution (CJ show-map flip could
            # not be attributed to aid vs pack label because
            # trajectory dropped accessible_id).  Internal
            # identifier, never shown to the model.
            rec["accessible_id"] = redact_text(
                node.accessible_id, known)
        if node.secret:
            rec["secret"] = True
        if node.destructive:
            rec["destructive"] = True
        if node.readonly:
            rec["readonly"] = True
        if node.kind == "scr":
            rec["scroll"] = node.scroll
            rec["scroll_max"] = node.scroll_max
        nodes.append(rec)
    digest = hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()
    return {"rev": snapshot.rev, "hash": digest, "lines": lines,
            "nodes": nodes}


def action_record(action: Action, secret_node_ids: Iterable[str] = (),
                  secrets: Iterable[str] = ()) -> dict:
    arg = action.arg
    if arg is not None and action.verb in ("set", "sel") \
            and action.target in set(secret_node_ids):
        arg = REDACTED
    elif arg is not None:
        arg = redact_text(arg, secrets)
    return {
        "verb": action.verb, "target": action.target, "arg": arg,
        "amount": action.amount,
        "line": redact_line(action.to_line(), secret_node_ids, secrets),
    }


# ------------------------------------------------------------------
# Failure-tag detection
# ------------------------------------------------------------------

def is_noop_state(action: Action, snapshot: Snapshot) -> bool:
    """State action that changes nothing on ``snapshot``."""
    if action.verb not in STATE_VERBS:
        return False
    node = snapshot.find(action.target or "")
    if node is None:
        return False
    if action.verb in ("set", "sel"):
        return node.value == action.arg
    if action.verb == "chk":
        return node.checked is (action.arg == "on")
    pos = (action.amount if action.absolute
           else node.scroll + (action.amount or 0))
    return max(0, min(pos or 0, node.scroll_max)) == node.scroll


def is_real_state_change(action: Action, snapshot: Snapshot) -> bool:
    # native (rule-only API bypass) changes system state outside
    # the snapshot tree: real progress, never a dummy/escape.
    if action.verb == "native":
        return True
    return action.verb in STATE_VERBS \
        and snapshot.find(action.target or "") is not None \
        and not is_noop_state(action, snapshot)


def detect_step_tags(*, task: str, before: Snapshot,
                     after: Optional[Snapshot],
                     actions: Sequence[Action],
                     applied: Sequence[Action],
                     raw_lines: Sequence[str] = (),
                     error: Optional[str] = None,
                     impossible: bool = False,
                     real_progress_before: bool = False,
                     dummy_pending_before: bool = False,
                     chk_history: Optional[dict] = None) -> list[str]:
    """Deterministic failure tags for one turn (see module docstring).

    ``actions`` is everything the model emitted (parsed), ``applied``
    the prefix that actually took effect.  ``chk_history`` maps chk
    target -> applied on/off values from earlier turns.
    """
    tags: list[str] = []
    err = error or ""
    commit_ids = auto_gate_ids(before)

    def add(tag: str) -> None:
        if tag not in tags:
            tags.append(tag)

    # target absent from the presented tree (parsed or raw lines;
    # parse_batch rejects unknown ids before actions exist).
    targets = [a.target for a in actions if a.target]
    for line in raw_lines:
        m = _RAW_TARGET_RE.match(line or "")
        if m:
            targets.append(m.group(1))
    if any(before.find(t) is None for t in targets) \
            or "unknown node id" in err:
        add("target_absent_in_pruned_tree")

    # commit before any real change, or gate-rejected commit.
    real_before_commit = real_progress_before
    for a in actions:
        if is_real_state_change(a, before):
            real_before_commit = True
        if a.verb == "act" and a.target in commit_ids:
            if not real_before_commit or "gated" in err:
                add("commit_early")
    if "gated" in err and any(a.verb == "act" for a in actions):
        # Gate rejection of a commit-family/lookalike button that
        # auto_gate_ids may not classify (e.g. planner-gated ids are
        # excluded: only tag when the error is about committing).
        if "commit" in err or "Save" in err:
            add("commit_early")

    # dummy mutation then done/commit, same batch or pending.
    dummy_here = any(is_noop_state(a, before) for a in applied)
    real_here = any(is_real_state_change(a, before) for a in applied)
    terminal_done = any(a.verb == "done" for a in actions)
    commit_here = any(a.verb == "act" and a.target in commit_ids
                      for a in actions)
    if (dummy_here or dummy_pending_before) and not real_here \
            and (terminal_done or commit_here):
        add("dummy_mutation_then_done")

    # toggle oscillation over applied chk history + this turn.
    history = {k: list(v) for k, v in (chk_history or {}).items()}
    for a in applied:
        if a.verb == "chk" and a.target:
            seq = history.setdefault(a.target, [])
            seq.append(a.arg == "on")
            if len(seq) >= 3 and seq[-1] == seq[-3] != seq[-2]:
                add("toggle_oscillation")

    # set/sel read-back mismatch, or label copied as the value.
    for a in applied:
        if a.verb not in ("set", "sel"):
            continue
        node_before = before.find(a.target or "")
        if after is not None:
            node_after = after.find(a.target or "")
            if node_after is not None and node_after.value != a.arg:
                add("set_value_mismatch")
        if node_before is not None and a.arg \
                and a.arg == node_before.label and a.arg not in task:
            add("set_value_mismatch")

    # fail with no deterministic blocker and no real progress.
    if any(a.verb == "fail" for a in actions) and not impossible \
            and not real_progress_before and not real_here:
        add("fail_escape")
    if "fail rejected" in err:
        add("fail_escape")

    return [t for t in FAILURE_TAGS if t in tags]


# ------------------------------------------------------------------
# Event builders (agent -> callback)
# ------------------------------------------------------------------

def make_step_event(*, task: str, step: int, before: Snapshot,
                    after: Optional[Snapshot],
                    actions: Sequence[Action],
                    applied: Sequence[Action],
                    raw_lines: Sequence[str], error: Optional[str],
                    verdict: str, tags: Sequence[str],
                    secrets: Iterable[str] = (),
                    secret_node_ids: Iterable[str] = (),
                    rule_name: str = "",
                    rule_reason: str = "") -> dict:
    known = set(secrets)
    ids = set(secret_node_ids) | secret_ids(before)
    if after is not None:
        ids |= secret_ids(after)
    return {
        "type": "step", "v": 1,
        "task": redact_task(task, known),
        "step": step,
        "snapshot": snapshot_record(before, known),
        "after_rev": after.rev if after is not None else None,
        "after_hash": (snapshot_record(after, known)["hash"]
                       if after is not None else None),
        "actions": [action_record(a, ids, known) for a in actions],
        "applied": len(applied),
        "raw": [redact_line(ln, ids, known) for ln in raw_lines],
        "error": redact_text(error, known) if error else None,
        "verdict": verdict,
        "tags": list(tags),
        "rule": rule_name or None,
        # Set CK: identification attribution (dialog-row
        # via aid/label/containment/...) lives in the rule
        # reason; without it a flip cannot be attributed.
        "rule_reason": (redact_text(rule_reason, known)
                        if rule_reason else None),
    }


# ------------------------------------------------------------------
# JSONL writer / reader / summary
# ------------------------------------------------------------------

class TrajectoryWriter:
    """Append-only JSONL sink; callable, so it *is* the callback::

        with TrajectoryWriter("traj.jsonl") as w:
            run_task(comp, task, model, trajectory_callback=w)

    Each event is flushed immediately: a crashed measurement still
    leaves every completed step on disk.
    """

    def __init__(self, path, append: bool = False):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = open(self.path, "a" if append else "w",
                        encoding="utf-8")
        self.events_written = 0

    def write(self, event: dict) -> None:
        self._fh.write(json.dumps(event, ensure_ascii=False) + "\n")
        self._fh.flush()
        self.events_written += 1

    __call__ = write

    def close(self) -> None:
        if not self._fh.closed:
            self._fh.close()

    def __enter__(self) -> "TrajectoryWriter":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def read_trajectories(path) -> list[dict]:
    """Parse a trajectory JSONL file (blank lines skipped)."""
    records = []
    with open(path, encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"{path}:{lineno}: bad trajectory JSON: {exc}"
                ) from exc
    return records


def summarize_trajectories(records_or_path) -> dict:
    """Counts over trajectory records (or a JSONL path).

    ``tag_counts`` is per-step, ``run_tag_counts`` per finished run;
    both always carry every known tag (0 when absent) so summaries
    diff cleanly across measurements.
    """
    if isinstance(records_or_path, (str, Path)):
        records = read_trajectories(records_or_path)
    else:
        records = list(records_or_path)
    steps = [r for r in records if r.get("type") == "step"]
    verdicts = [r for r in records if r.get("type") == "verdict"]
    tag_counts = Counter({t: 0 for t in FAILURE_TAGS})
    run_tag_counts = Counter({t: 0 for t in FAILURE_TAGS})
    verb_counts: Counter = Counter()
    for r in steps:
        tag_counts.update(r.get("tags") or ())
        verb_counts.update(a.get("verb") for a in r.get("actions") or ())
    for r in verdicts:
        run_tag_counts.update(r.get("tags") or ())
    return {
        "records": len(records),
        "runs": len(verdicts),
        "run_starts": sum(1 for r in records
                          if r.get("type") == "run_start"),
        "steps": len(steps),
        "done_runs": sum(1 for r in verdicts if r.get("done")),
        "failed_runs": sum(1 for r in verdicts if r.get("failed")),
        "error_steps": sum(1 for r in steps if r.get("error")),
        "step_verdicts": dict(Counter(r.get("verdict") for r in steps)),
        "action_verbs": dict(verb_counts),
        "tag_counts": dict(tag_counts),
        "run_tag_counts": dict(run_tag_counts),
        "tasks": len({r.get("task") for r in records if r.get("task")}),
    }
