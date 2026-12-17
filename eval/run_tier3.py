#!/usr/bin/env python3
"""Tier3/Tier3b holdout runner wiring (definitions frozen).
Only collects named state keys; does not change tasks.
main(module) lets run_tier3b.py reuse the wiring with the
Tier3b definitions module (same interface)."""
from __future__ import annotations
import argparse, glob, json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import tier1_tasks as T1, tier2_tasks as T2, tier3_holdout as T3
import run_tier1 as R, run_tier2 as R2

def _read(p):
    try: return open(p, encoding="utf-8", errors="replace").read()
    except OSError: return None

def collect_state(app=None, display=""):
    gs={}
    for schema,key in T3.GSETTINGS_KEYS:
        gs[(schema,key)]=R.sh(f"gsettings get {schema} {key}").stdout.strip()
    files={}
    for rel in T3.FILES:
        if rel=="download:result.txt": continue
        files[rel]=_read(os.path.join(T3.TESTDIR, rel))
    dl=None
    for d in T2.DOWNLOAD_DIRS:
        for p in sorted(glob.glob(os.path.join(d,"result*.txt"))):
            dl=_read(p)
            if dl is not None: break
        if dl is not None: break
    files["download:result.txt"]=dl
    return {"gsettings":gs,"files":files,"display":display,"reset_done":True}

def _install():
    R2._install()  # tier2 launch wait, known_app, session machinery base
    T1.APP_PATTERNS.update(T3.APP_PATTERNS)
    R.APP_PROCESSES.update(T3.APP_PROCESSES)
    R.TESTDIR=T3.TESTDIR
    R.collect_state=collect_state
    # launch wait in R2 references T2.APP_PROCESSES; patch by updating it
    T2.APP_PROCESSES.update(T3.APP_PROCESSES)

def main(module=None):
    global T3
    if module is not None:
        T3 = module
    ap=argparse.ArgumentParser()
    ap.add_argument("--dry-run",action="store_true"); ap.add_argument("--model",action="store_true")
    ap.add_argument("--llama-url",default="http://127.0.0.1:8080")
    ap.add_argument("--trajectory",default=None); ap.add_argument("tasks",nargs="*")
    args=ap.parse_args(); _install()
    prior=R2._session_setup()
    # record gsettings to restore after
    before={k:R.sh(f"gsettings get {k[0]} {k[1]}").stdout.strip() for k in T3.GSETTINGS_KEYS}
    tasks=[t for t in T3.TASKS if not args.tasks or t.name in args.tasks]
    model=R.make_llama_model(args.llama_url) if args.model else None
    writer=None
    if args.trajectory:
        from aios.trajectory import TrajectoryWriter
        writer=TrajectoryWriter(args.trajectory,append=True)
    try:
        for t in tasks:
            print(json.dumps(R.run_task(t,dry_run=not args.model,model=model,trajectory_callback=writer),ensure_ascii=False),flush=True)
    finally:
        if writer: writer.close()
        for (schema,key),val in before.items():
            if val: R.sh(f"gsettings set {schema} {key} {val}")
        R2._session_restore(prior)
    return 0
if __name__=="__main__":
    raise SystemExit(main())
