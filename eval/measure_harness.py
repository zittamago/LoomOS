"""S12 measurement harness: 3 conditions, same task set, separated
metrics, hash freeze + registry contamination check (mechanical)."""
from __future__ import annotations
import hashlib, json
CONDITIONS = ("no-pack","material-pack","explore-pack")
def freeze_hash(task_defs) -> str:
    return hashlib.sha256(json.dumps(task_defs, sort_keys=True,
        ensure_ascii=False).encode()).hexdigest()
def check_contamination(task_apps, trained_apps):
    bad = sorted(set(task_apps) & set(trained_apps))
    if bad: raise ValueError(f"contamination: {bad}")
    return True
def summarize(rows):
    out={}
    for cond in CONDITIONS:
        r=[x for x in rows if x["condition"]==cond]
        out[cond]={"n":len(r),"pass":sum(x["ok"] for x in r),
            "decodes":sum(x.get("decodes",0) for x in r),
            "native":sum(1 for x in r if x.get("route")=="native"),
            "gui":sum(1 for x in r if x.get("route")=="gui"),
            "false_success":sum(1 for x in r if x.get("false_success"))}
    return out
