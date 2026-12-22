#!/usr/bin/env python3
"""Unknown-app set EN runner wiring (definitions frozen).
Same machinery as run_unknown_bm, gsettings backend state."""
from __future__ import annotations
import argparse, json, os, shlex, sys, time
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import tier1_tasks as T1
import unknown_en_tasks as U
import run_tier1 as R
import run_tier2 as R2

def _read(path):
    try: return open(path, encoding="utf-8", errors="replace").read()
    except OSError: return None

def _schema(schema):
    if "{uuid}" in schema:
        uuid = R.sh("gsettings get org.gnome.Ptyxis "
                    "default-profile-uuid").stdout.strip().strip("'")
        return schema.replace("{uuid}", uuid)
    return schema

def collect_state(app=None, display=""):
    gs = {(s,k): R.sh(f"gsettings get {_schema(s)} {k}").stdout.strip()
          for s,k in U.GSETTINGS_KEYS}
    files = {rel: _read(os.path.join(U.TESTDIR, rel)) for rel in U.FILES}
    import subprocess
    try:
        files["clipboard"] = subprocess.run(
            ["wl-paste", "--no-newline"], capture_output=True,
            text=True, timeout=5).stdout
    except Exception:
        files["clipboard"] = ""
    return {"gsettings": gs, "files": files, "display": display,
            "reset_done": True}

def _install():
    T1.APP_PATTERNS.update(U.APP_PATTERNS)
    R.APP_PROCESSES.update(U.APP_PROCESSES)
    R.TESTDIR = U.TESTDIR
    R.collect_state = collect_state
    orig_launch = R._launch
    def launch(task, probe):
        out = orig_launch(task, probe)
        proc, used, attempts, raw, lines, stats = out
        deadmine = time.time() + 30
        while len((lines or "").splitlines()) <= 1 and time.time() < deadmine:
            time.sleep(1.0)
            raw, lines, stats = probe()
        return proc, used, attempts, raw, lines, stats
    R._launch = launch

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--model", action="store_true")
    ap.add_argument("--llama-url", default="http://127.0.0.1:8080")
    ap.add_argument("--trajectory", default=None)
    ap.add_argument("tasks", nargs="*")
    args = ap.parse_args()
    _install()
    prior = R2._session_setup()
    before = {k: R.sh(f"gsettings get {_schema(k[0])} {k[1]}").stdout.strip()
              for k in U.GSETTINGS_KEYS}
    tasks = [t for t in U.TASKS if not args.tasks or t.name in args.tasks]
    model = R.make_llama_model(args.llama_url) if args.model else None
    writer = None
    if args.trajectory:
        from aios.trajectory import TrajectoryWriter
        writer = TrajectoryWriter(args.trajectory, append=True)
    try:
        print(json.dumps({"periodic_cleanup":
            R.periodic_cleanup(0, force=True)},
            ensure_ascii=False, default=str), file=sys.stderr)
        for i, t in enumerate(tasks, 1):
            print(json.dumps(R.run_task(
                t, dry_run=not args.model, model=model,
                trajectory_callback=writer), ensure_ascii=False),
                flush=True)
            pc = R.periodic_cleanup(i, every=4)
            if pc is not None:
                print(json.dumps({"periodic_cleanup": pc},
                    ensure_ascii=False, default=str),
                    file=sys.stderr)
    finally:
        if writer: writer.close()
        for (schema, key), val in before.items():
            if val: R.sh(f"gsettings set {_schema(schema)} {key} "
                     f"{shlex.quote(val)}")
        R2._session_restore(prior)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
