#!/usr/bin/env python3
"""Unknown-app test runner wiring (definitions frozen).

Reuses run_tier1 machinery (cleanup, contained gates + existing
rule layer, llama-server callable, L1-L4 tags) and run_tier2
session setup.  Only collects backend state and restores the
gsettings keys the tasks touch.  Launch wait differs from
Tier2: poll until the pruned snapshot is non-empty (30s max),
no kill/relaunch -- these apps' single-instance behaviour is
unknown and the target label may legitimately be absent
(that absence is L1 evidence, not a launch failure).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import tier1_tasks as T1  # noqa: E402
import unknown_app_tasks as U  # noqa: E402
import run_tier1 as R  # noqa: E402
import run_tier2 as R2  # noqa: E402


def _read(path):
    try:
        return open(path, encoding="utf-8",
                    errors="replace").read()
    except OSError:
        return None


def _clipboard():
    try:
        r = subprocess.run(["wl-paste", "--no-newline"],
                           capture_output=True, text=True,
                           timeout=5)
        return r.stdout if r.returncode == 0 else None
    except Exception:
        return None


def _calendar_event():
    root = os.path.expanduser(
        "~/.local/share/evolution/calendar")
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            path = os.path.join(dirpath, name)
            try:
                if os.path.getsize(path) > 2_000_000:
                    continue
                text = _read(path)
            except OSError:
                continue
            if text and U._EVENT_TITLE in text:
                return U._EVENT_TITLE
    return None


def collect_state(app=None, display=""):
    gs = {}
    for schema, key in U.GSETTINGS_KEYS:
        gs[(schema, key)] = R.sh(
            f"gsettings get {schema} {key}").stdout.strip()
    files = {rel: _read(os.path.join(U.TESTDIR, rel))
             for rel in U.FILES}
    files["clipboard"] = _clipboard()
    files["calendar:event"] = _calendar_event()
    return {"gsettings": gs, "files": files,
            "display": display, "reset_done": True}


def _install():
    T1.APP_PATTERNS.update(U.APP_PATTERNS)
    R.APP_PROCESSES.update(U.APP_PROCESSES)
    R.TESTDIR = U.TESTDIR
    R.collect_state = collect_state
    orig_launch = R._launch

    def launch(task, probe):
        out = orig_launch(task, probe)
        proc, used, attempts, raw, lines, stats = out
        deadline = time.time() + 30
        while len((lines or "").splitlines()) <= 1 \
                and time.time() < deadline:
            time.sleep(1.0)
            raw, lines, stats = probe()
        return proc, used, attempts, raw, lines, stats

    R._launch = launch


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--model", action="store_true")
    ap.add_argument("--llama-url",
                    default="http://127.0.0.1:8080")
    ap.add_argument("--trajectory", default=None)
    ap.add_argument("tasks", nargs="*")
    args = ap.parse_args()
    _install()
    prior = R2._session_setup()
    before = {k: R.sh(f"gsettings get {k[0]} {k[1]}")
              .stdout.strip() for k in U.GSETTINGS_KEYS}
    tasks = [t for t in U.TASKS
             if not args.tasks or t.name in args.tasks]
    model = R.make_llama_model(args.llama_url) \
        if args.model else None
    writer = None
    if args.trajectory:
        from aios.trajectory import TrajectoryWriter
        writer = TrajectoryWriter(args.trajectory,
                                  append=True)
    try:
        for t in tasks:
            print(json.dumps(
                R.run_task(t, dry_run=not args.model,
                           model=model,
                           trajectory_callback=writer),
                ensure_ascii=False), flush=True)
    finally:
        if writer:
            writer.close()
        for (schema, key), val in before.items():
            if val:
                R.sh(f"gsettings set {schema} {key} {val}")
        R2._session_restore(prior)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
