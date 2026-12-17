#!/usr/bin/env python3
"""Classify model decodes in a trajectory JSONL: actuator vs policy.

A decode step is a step event whose actions came from the model
(no rule_name / rule field).  Classification, deterministic:
- actuator: step errored in execution (error text matching
  grab_focus / candidate / refused / ambiguous / no AT-SPI /
  timeout / not found) -- the chosen action could not be actuated.
- policy: everything else -- action applied (or rejected by a
  gate/verify/containment) but did not close the task; the
  choice itself was the problem.
- terminal: done/fail attempts (policy subset, reported apart).
Rule steps are counted separately and never as decodes.
Usage: classify_decodes.py trajectory.jsonl [...]
"""
from __future__ import annotations
import json, re, sys
from collections import Counter, defaultdict

ACTUATOR_RE = re.compile(
    r"grab_focus|candidate|refused|ambiguous|no AT-SPI|timeout|"
    r"not found|do_action|set_text|clipboard|hang", re.I)

def classify(path):
    per = defaultdict(Counter)
    for line in open(path, encoding="utf-8", errors="replace"):
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if ev.get("type") != "step":
            continue
        task = ev.get("task") or "?"
        if ev.get("rule") or ev.get("rule_name"):
            per[task]["rule"] += 1
            continue
        err = ev.get("error") or ""
        verbs = [a.get("verb") for a in ev.get("actions") or []]
        if err and ACTUATOR_RE.search(str(err)):
            per[task]["actuator"] += 1
        elif verbs and all(v in ("done", "fail") for v in verbs):
            per[task]["terminal"] += 1
        else:
            per[task]["policy"] += 1
    return per

def main(argv):
    total = Counter()
    for path in argv[1:]:
        per = classify(path)
        for task in sorted(per):
            c = per[task]
            total.update(c)
            print(f"{task}: actuator={c['actuator']} "
                  f"policy={c['policy']} terminal={c['terminal']} "
                  f"rule={c['rule']}")
    print(f"TOTAL: actuator={total['actuator']} "
          f"policy={total['policy']} terminal={total['terminal']} "
          f"rule={total['rule']}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
