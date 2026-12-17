#!/usr/bin/env python3
"""Extract policy-failure snapshots as text-only oracle packets.

Usage: oracle_ceiling.py trajectory.jsonl [...] > packets.md

A policy failure is a model decode step (no rule) that did not
error in the actuator and was not a terminal done/fail -- the
same split as eval/classify_decodes.py.  Each packet contains
only what the operator saw: task text (from run_start when
present) and the snapshot lines.  The model's chosen action is
withheld by default so a strong model / human judges whether
the correct next action is identifiable from the snapshot
alone; --show-action reveals it for post-hoc comparison.
"""
from __future__ import annotations
import argparse, json, re, sys
from collections import defaultdict

ACTUATOR_RE = re.compile(
    r"grab_focus|candidate|refused|ambiguous|no AT-SPI|timeout|"
    r"not found|do_action|set_text|clipboard|hang", re.I)


def packets(path):
    tasks = {}
    out = []
    for line in open(path, encoding="utf-8", errors="replace"):
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if ev.get("type") == "run_start":
            tasks[ev.get("task") or "?"] = ev.get("task_text") or ""
            continue
        if ev.get("type") != "step":
            continue
        if ev.get("rule") or ev.get("rule_name"):
            continue
        err = ev.get("error") or ""
        verbs = [a.get("verb") for a in ev.get("actions") or []]
        if err and ACTUATOR_RE.search(str(err)):
            continue
        if verbs and all(v in ("done", "fail") for v in verbs):
            continue
        snap = ev.get("snapshot") or {}
        out.append({
            "task": ev.get("task") or "?",
            "task_text": tasks.get(ev.get("task") or "?", ""),
            "step": ev.get("step"),
            "rev": snap.get("rev"),
            "lines": snap.get("lines") or [],
            "action": ev.get("raw") or verbs,
        })
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--show-action", action="store_true")
    ap.add_argument("--first-per-task", action="store_true",
                    help="only the first policy failure per task")
    args = ap.parse_args(argv)
    seen = defaultdict(int)
    for path in args.paths:
        for p in packets(path):
            seen[p["task"]] += 1
            if args.first_per_task and seen[p["task"]] > 1:
                continue
            print(f"## {p['task']} step={p['step']} rev={p['rev']}")
            if p["task_text"]:
                print(f"Task: {p['task_text']}")
            print("```")
            print("\n".join(p["lines"]) or "(no snapshot lines)")
            print("```")
            if args.show_action:
                print(f"Model action (withheld from oracle): {p['action']}")
            print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
