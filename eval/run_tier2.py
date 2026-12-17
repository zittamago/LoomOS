#!/usr/bin/env python3
"""Tier 2 runner: heterogeneous toolkits on dynabook.

Reuses run_tier1's machinery (cleanup, launch/probe, contained
v3 gates + rule layer, llama-server callable, L1-L4 tags) with
Tier2 task definitions and backend state collection:
test-dir files, ~/Downloads/result.txt, Firefox places.sqlite
bookmark URLs, Chromium Bookmarks JSON -- all as synthetic
``files`` entries so task checks stay pure State functions.

Usage (graphical session env):
    python3 eval/run_tier2.py --dry-run [task ...]
    python3 eval/run_tier2.py --model --llama-url http://127.0.0.1:8080
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import tier1_tasks as T1  # noqa: E402
import tier2_tasks as T2  # noqa: E402
import run_tier1 as R  # noqa: E402


def _read(path):
    try:
        return open(path, encoding="utf-8", errors="replace").read()
    except OSError:
        return None


def _firefox_bookmarks():
    db = os.path.join(T2.TESTDIR, "ff-profile", "places.sqlite")
    if not os.path.exists(db):
        return None
    # Probe 2026-12-17: places.sqlite is locked while Firefox
    # runs, so a direct ro query fails and verify never sees
    # the bookmark the star already saved.  Copy db+wal aside.
    import shutil
    import tempfile
    try:
        tmp = tempfile.mkdtemp(prefix="aios-places-")
        copy = os.path.join(tmp, "places.sqlite")
        shutil.copyfile(db, copy)
        for suffix in ("-wal", "-shm"):
            if os.path.exists(db + suffix):
                shutil.copyfile(db + suffix, copy + suffix)
        db = copy
    except OSError:
        pass
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True,
                              timeout=2)
        rows = con.execute(
            "SELECT p.url FROM moz_bookmarks b "
            "JOIN moz_places p ON b.fk = p.id").fetchall()
        con.close()
        return "\n".join(r[0] for r in rows)
    except Exception:
        return None


def _vivaldi_bookmarks():
    for path in glob.glob(os.path.join(
            T2.TESTDIR, "viv-profile", "**", "Bookmarks"),
            recursive=True):
        text = _read(path)
        if text:
            return text
    return None


def collect_state(app=None, display=""):
    files = {}
    for rel in T2.FILES:
        files[rel] = _read(os.path.join(T2.TESTDIR, rel))
    dl = None
    for directory in T2.DOWNLOAD_DIRS:
        for path in sorted(glob.glob(
                os.path.join(directory, "result*.txt"))):
            dl = _read(path)
            if dl is not None:
                break
        if dl is not None:
            break
    files["download:result.txt"] = dl
    files["bookmark:firefox"] = _firefox_bookmarks()
    files["bookmark:vivaldi"] = _vivaldi_bookmarks()
    return {"gsettings": {}, "files": files, "display": display,
            "reset_done": True}


def _install():
    """Point run_tier1 machinery at Tier2 apps/state (runtime)."""
    T1.APP_PATTERNS.update(T2.APP_PATTERNS)
    R.APP_PROCESSES.update(T2.APP_PROCESSES)
    # Writer and Calc share the soffice process/app name, so
    # run_tier1.known_app (first pattern match) classified the
    # Calc window as 'writer' and post-launch cleanup killed
    # it (Tier2 src4-src6: calc kept=0, L1).  Title-specific
    # classification first.
    orig_known = R.known_app

    def known_app(info):
        title = str(info.get("title") or "").casefold()
        if "libreoffice calc" in title:
            return "calc"
        if "libreoffice writer" in title:
            return "writer"
        return orig_known(info)

    R.known_app = known_app
    R.TESTDIR = T2.TESTDIR
    R.collect_state = collect_state
    # Heterogeneous apps cold-start slower than GNOME apps:
    # Calc CSV import registered on AT-SPI only after 44.5s
    # cold on dynabook (probe 2026-12-17), Writer ~26s.  Poll
    # the probe until the target label surfaces or 75s pass.
    import time
    orig_launch = R._launch

    def launch(task, probe):
        out = orig_launch(task, probe)
        proc, used, attempts, raw, lines, stats = out
        # Wait for the target in the *pruned* lines the model
        # will see, not raw labels: Calc import raw contained
        # 'answer' while the pruned snapshot was empty.
        # Rerun 2026-12-17: Calc still kept=0 after the wait
        # (single-instance forwarding to a dying soffice), so
        # halfway through, kill the app and relaunch once.
        import subprocess
        deadline = time.time() + 90
        relaunched = False
        while not (lines and T1.probe_present(task, lines)
                   and len(lines.splitlines()) > 1) \
                and time.time() < deadline:
            if not relaunched and time.time() > deadline - 45:
                relaunched = True
                proc_name = T2.APP_PROCESSES.get(task.app)
                if proc_name and used:
                    subprocess.run(
                        ["pkill", "-f", proc_name],
                        capture_output=True, timeout=10)
                    time.sleep(2.0)
                    proc = subprocess.Popen(
                        used, stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL)
                    attempts = attempts + [list(used)]
            time.sleep(1.0)
            raw, lines, stats = probe()
        return proc, used, attempts, raw, lines, stats

    R._launch = launch


def _session_setup():
    """Wake the session + enable toolkit accessibility.

    Probe 2026-12-17: dynabook screensaver was active
    (LockedHint=yes) during earlier Tier2 runs; no window
    had ACTIVE/FOCUSED state and synthetic typing inserted
    nothing anywhere.  ScreenSaver.SetActive(false) from
    the user session wakes it and windows become ACTIVE.
    toolkit-accessibility=false keeps LibreOffice off the
    AT-SPI bus entirely.  Returns prior accessibility value
    for restore; screensaver is left awake (re-locking the
    user's session from a benchmark would be hostile).
    """
    import subprocess
    prior = None
    try:
        prior = subprocess.run(
            ["gsettings", "get", "org.gnome.desktop.interface",
             "toolkit-accessibility"], capture_output=True,
            text=True, timeout=10).stdout.strip()
        subprocess.run(
            ["gsettings", "set", "org.gnome.desktop.interface",
             "toolkit-accessibility", "true"], timeout=10)
    except Exception:
        pass
    try:
        subprocess.run(
            ["gdbus", "call", "--session", "--dest",
             "org.gnome.ScreenSaver", "--object-path",
             "/org/gnome/ScreenSaver", "--method",
             "org.gnome.ScreenSaver.SetActive", "false"],
            capture_output=True, timeout=10)
    except Exception:
        pass
    return prior


def _session_restore(prior):
    if prior in ("true", "false"):
        import subprocess
        try:
            subprocess.run(
                ["gsettings", "set",
                 "org.gnome.desktop.interface",
                 "toolkit-accessibility", prior], timeout=10)
        except Exception:
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--model", action="store_true")
    ap.add_argument("--llama-url", default="http://127.0.0.1:8080")
    ap.add_argument("--trajectory", default=None)
    ap.add_argument("tasks", nargs="*")
    args = ap.parse_args()
    _install()
    prior_accessibility = _session_setup()
    tasks = [t for t in T2.TASKS
             if not args.tasks or t.name in args.tasks]
    model = R.make_llama_model(args.llama_url) if args.model else None
    writer = None
    if args.trajectory:
        from aios.trajectory import TrajectoryWriter
        writer = TrajectoryWriter(args.trajectory, append=True)
    try:
        for t in tasks:
            print(json.dumps(
                R.run_task(t, dry_run=not args.model, model=model,
                           trajectory_callback=writer),
                ensure_ascii=False), flush=True)
    finally:
        if writer is not None:
            writer.close()
        _session_restore(prior_accessibility)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
