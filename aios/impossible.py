"""Deterministic impossibility pre-check (failure fix 1, 2026-12-16).

Contained-run failures: 3/7 were impossible tasks where the model
fabricated success instead of ``fail`` (disabled Delete, missing sel
option "solarized" written into a text field, readonly account ID
with an immediate false done).  Model judgement is the wrong layer
for facts the snapshot already states.  This module scans task text
against the initial snapshot and returns a reason only for three
high-precision patterns:

- a button whose label is named in the task is disabled;
- a sel whose label is named in the task is asked (``to <value>``)
  for a value that is not among its options;
- a readonly txt whose label is named in the task.

Conservative by design: label must appear in the task (word-boundary,
case-insensitive), so unrelated disabled/readonly controls never
trigger.  When a reason is returned the agent offers ``fail`` only.
"""
from __future__ import annotations

import re

from .model import Snapshot

# Words after "to" that are not a requested sel value.
_NOT_VALUE = {"save", "apply", "finish", "complete", "the", "a", "an"}


def _label_in_task(label: str, task: str) -> bool:
    label = " ".join((label or "").split())
    if len(label) < 3:
        return False
    if re.search(r"(?<![\w-])" + re.escape(label) + r"(?![\w-])",
                 task, re.I):
        return True
    # "Delete account" button vs task "Delete the account": every
    # label word present (order-free) also counts as named.
    words = [w for w in re.split(r"[^\w]+", label.casefold()) if len(w) >= 3]
    task_words = set(re.split(r"[^\w]+", task.casefold()))
    return bool(words) and all(w in task_words for w in words)


def _requested_value(task: str, label: str):
    """Value in '<label> to <value>' / 'set ... to <value>', or None."""
    m = re.search(re.escape(label) + r"\s+(?:to|=)\s+([^\s,.;]+)",
                  task, re.I)
    if m:
        return m.group(1).strip("\"'")
    return None


def impossibility_reason(task: str, snapshot: Snapshot):
    """Reason string if the task is deterministically impossible."""
    for node, eff in snapshot.walk_effective():
        if node.kind in ("btn", "lnk") and not eff \
                and _label_in_task(node.label, task):
            return (f"target '{node.label}' is disabled; "
                    "the task cannot be completed")
        if node.kind == "txt" and node.readonly \
                and _label_in_task(node.label, task):
            return (f"target '{node.label}' is readonly; "
                    "the task cannot be completed")
        if node.kind == "sel" and node.options \
                and _label_in_task(node.label, task):
            want = _requested_value(task, node.label)
            if want and want.casefold() not in _NOT_VALUE and \
                    want.casefold() not in {o.casefold()
                                            for o in node.options}:
                return (f"'{want}' is not an option for "
                        f"'{node.label}' ({', '.join(node.options)}); "
                        "the task cannot be completed")
    return None
