"""Verifier contract (Gemini review, 2026-12-16).

Every subtask -- GUI, CLI, or Python -- reports completion through one
shape so a DAG orchestrator can decide the next node without trusting
a model's self-declared ``done``:

    Verdict(ok: bool, artifact: str | None, reason: str)

- ``ok``: deterministic postcondition held.
- ``artifact``: reference to what was produced or observed
  (``file:/path#sha256=...``, ``gsettings:schema/key=value``,
  ``gui:<node-id>=<value>``, ``exit:0``), or a short diff summary.
- ``reason``: empty on success; on failure, why, in one line.

Adapters below cover the four verifier kinds Tier 1 needs.  Command
execution is injectable (``runner``) so tests never touch a desktop.
A verifier must never raise on a failed check: exceptions become
``ok=False`` verdicts, because a crashing verifier kills the DAG.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
from dataclasses import dataclass
from typing import Callable, Optional, Sequence


@dataclass(frozen=True)
class Verdict:
    ok: bool
    artifact: Optional[str] = None
    reason: str = ""

    def __bool__(self) -> bool:
        return self.ok

    def to_dict(self) -> dict:
        return {"ok": self.ok, "artifact": self.artifact,
                "reason": self.reason}


def _fail(reason: str, artifact: Optional[str] = None) -> Verdict:
    return Verdict(False, artifact, reason)


# --- GUI postcondition -------------------------------------------------

def verify_gui(snapshot, node_id: str, *, value=None, checked=None,
               label_contains=None) -> Verdict:
    """Postcondition on a semantic-tree snapshot node."""
    try:
        node = snapshot.find(node_id)
    except Exception as e:  # snapshot shape errors are failures, not crashes
        return _fail(f"snapshot lookup failed: {e!r}")
    if node is None:
        return _fail(f"node {node_id} not in snapshot")
    observed = node.value if node.value is not None else node.checked
    artifact = f"gui:{node_id}={observed!r}"
    if value is not None and node.value != value:
        return _fail(f"{node_id} value {node.value!r} != {value!r}", artifact)
    if checked is not None and node.checked != checked:
        return _fail(f"{node_id} checked {node.checked!r} != {checked!r}",
                     artifact)
    if label_contains is not None and label_contains not in (node.label or ""):
        return _fail(f"{node_id} label {node.label!r} lacks "
                     f"{label_contains!r}", artifact)
    return Verdict(True, artifact)


def verify_predicate(fn: Callable[[], bool], artifact: str,
                     reason: str = "postcondition not met") -> Verdict:
    """Wrap any deterministic predicate (e.g. a tier1 task check)."""
    try:
        ok = bool(fn())
    except Exception as e:
        return _fail(f"check raised: {e!r}", artifact)
    return Verdict(True, artifact) if ok else _fail(reason, artifact)


# --- File existence / content / hash -----------------------------------

def verify_file(path: str, *, exists: bool = True, contains=None,
                equals=None, sha256=None) -> Verdict:
    artifact = f"file:{path}"
    if not os.path.exists(path):
        if not exists:
            return Verdict(True, artifact + " (absent)")
        return _fail(f"file missing: {path}", artifact)
    if not exists:
        return _fail(f"file should be absent: {path}", artifact)
    if os.path.isdir(path):
        return Verdict(True, artifact + "/")
    try:
        data = open(path, "rb").read()
    except OSError as e:
        return _fail(f"file unreadable: {e}", artifact)
    digest = hashlib.sha256(data).hexdigest()
    artifact = f"file:{path}#sha256={digest[:16]}"
    if sha256 is not None and digest != sha256:
        return _fail(f"sha256 {digest[:16]} != {sha256[:16]}", artifact)
    if contains is not None or equals is not None:
        text = data.decode("utf-8", errors="replace")
        if equals is not None and text != equals:
            return _fail("file content mismatch", artifact)
        if contains is not None and contains not in text:
            return _fail(f"file lacks {contains!r}", artifact)
    return Verdict(True, artifact)


# --- gsettings ----------------------------------------------------------

def _default_runner(argv: Sequence[str]):
    return subprocess.run(list(argv), capture_output=True, text=True,
                          timeout=30)


def verify_gsettings(schema: str, key: str, want: str,
                     runner: Callable = _default_runner) -> Verdict:
    """``want`` is the exact ``gsettings get`` output (quotes included)."""
    artifact = f"gsettings:{schema}/{key}"
    try:
        r = runner(["gsettings", "get", schema, key])
    except Exception as e:
        return _fail(f"gsettings runner failed: {e!r}", artifact)
    if getattr(r, "returncode", 1) != 0:
        return _fail(f"gsettings get exit {r.returncode}: "
                     f"{(getattr(r, 'stderr', '') or '').strip()[:120]}",
                     artifact)
    got = (r.stdout or "").strip()
    artifact = f"{artifact}={got}"
    if got != want:
        return _fail(f"{schema} {key} is {got!r}, want {want!r}", artifact)
    return Verdict(True, artifact)


# --- CLI exit code -------------------------------------------------------

def verify_cli(argv: Sequence[str], *, want_exit: int = 0,
               stdout_contains=None,
               runner: Callable = _default_runner) -> Verdict:
    artifact = f"cli:{' '.join(argv)}"
    try:
        r = runner(list(argv))
    except Exception as e:
        return _fail(f"cli runner failed: {e!r}", artifact)
    artifact = f"{artifact} exit:{r.returncode}"
    if r.returncode != want_exit:
        return _fail(f"exit {r.returncode} != {want_exit}: "
                     f"{(getattr(r, 'stderr', '') or '').strip()[:120]}",
                     artifact)
    if stdout_contains is not None \
            and stdout_contains not in (r.stdout or ""):
        return _fail(f"stdout lacks {stdout_contains!r}", artifact)
    return Verdict(True, artifact)


def all_of(*verdicts: Verdict) -> Verdict:
    """Combine verdicts; first failure wins, artifacts are joined."""
    arts = "; ".join(v.artifact for v in verdicts if v.artifact) or None
    for v in verdicts:
        if not v.ok:
            return Verdict(False, arts, v.reason)
    return Verdict(True, arts)
