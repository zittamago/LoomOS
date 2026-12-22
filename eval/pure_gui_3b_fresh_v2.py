#!/usr/bin/env python3
"""BLIND Fresh-v2 unknown-app generalization benchmark for Pure Qwen2.5-3B (10 tasks).

Strict scientific isolation:
  - 6 COMPLETELY UNSEEN GNOME applications never launched, inspected, or used
    in Dev-10, Fresh-8, or synthetic LoRA training:
      1. gnome-calendar   (org.gnome.calendar active-view: month -> week)
      2. gnome-logs       (org.gnome.Logs sort-order: descending-time -> ascending-time)
      3. simple-scan      (org.gnome.SimpleScan page-side: both -> front)
      4. gnome-boxes      (org.gnome.boxes view: list-view -> icon-view)
      5. snapshot         (org.gnome.Snapshot play-shutter-sound: true -> false)
      6. gnome-maps       (org.gnome.Maps show-scale: false -> true)
  - 4 COMPLETELY UNSEEN GNOME Settings tasks (Power & Multitasking panels,
    starting from neutral Network panel):
      7. show-battery-percentage (false -> true)
      8. enable-hot-corners      (true -> false)
      9. edge-tiling             (true -> false)
     10. power-button-action     ('suspend' -> 'nothing')
  - Pure 3B GUI operation ONLY: rule_layer=False, packs=(), zero native bypass.
  - Backend gsettings verification (false_success = 0 strictly enforced).
  - Full pre/post gsettings & toolkit-accessibility restoration; never touches ptyxis.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import run_tier1 as R  # noqa: E402
import run_tier2 as R2  # noqa: E402
import tier1_tasks as T1  # noqa: E402
from aios.agent import run_task as agent_run  # noqa: E402
from aios.live import AtspiProvider, LiveCompositor  # noqa: E402
from aios.serialize import to_lines  # noqa: E402

TESTDIR = os.path.expanduser("~/aios-pure3b-fresh-v2")

# Benchmark apps ONLY — never ptyxis or user shells!
BENCH_PROCESSES = (
    "gnome-calendar",
    "gnome-logs",
    "simple-scan",
    "gnome-boxes",
    "snapshot",
    "gnome-maps",
    "org.gnome.Maps",
    "gnome-control-center",
)

GSETTINGS_KEYS = [
    ("org.gnome.calendar", "active-view"),
    ("org.gnome.Logs", "sort-order"),
    ("org.gnome.SimpleScan", "page-side"),
    ("org.gnome.boxes", "view"),
    ("org.gnome.Snapshot", "play-shutter-sound"),
    ("org.gnome.Maps", "show-scale"),
    ("org.gnome.desktop.interface", "show-battery-percentage"),
    ("org.gnome.desktop.interface", "enable-hot-corners"),
    ("org.gnome.mutter", "edge-tiling"),
    ("org.gnome.settings-daemon.plugins.power", "power-button-action"),
    ("org.gnome.Settings", "last-panel"),
]


def _norm_gs(val: str) -> str:
    v = re.sub(r"^u?int(32|64)\s+", "", (val or "").strip())
    return v.strip("'")


def _eq_str(schema: str, key: str, want: str):
    def check(state: dict) -> bool:
        got = state.get("gsettings", {}).get((schema, key), "")
        return _norm_gs(got) == _norm_gs(want)
    return check


def _eq_bool(schema: str, key: str, want: bool):
    want_s = "true" if want else "false"
    return _eq_str(schema, key, want_s)


def _make_tasks():
    os.makedirs(TESTDIR, exist_ok=True)
    return [
        # 1. Calendar (unseen app): switch view month -> week
        T1.Tier1Task(
            "fresh2-calendar-week", "calendar",
            "Switch the Calendar view to Week view.",
            ("gsettings set org.gnome.calendar active-view 'month'",),
            ("gnome-calendar",),
            _eq_str("org.gnome.calendar", "active-view", "week"),
            "Calendar", max_steps=14,
            app_patterns=("gnome-calendar", "org.gnome.Calendar", "Calendar", "カレンダー"),
            title_patterns=None,
        ),
        # 2. Logs (unseen app): sort order descending -> ascending
        T1.Tier1Task(
            "fresh2-logs-sort", "logs",
            "Change the Logs sort order to oldest first (ascending time).",
            ("gsettings set org.gnome.Logs sort-order 'descending-time'",),
            ("gnome-logs",),
            _eq_str("org.gnome.Logs", "sort-order", "ascending-time"),
            "Logs", max_steps=14,
            app_patterns=("gnome-logs", "org.gnome.Logs", "Logs", "ログ"),
            title_patterns=None,
        ),
        # 3. Document Scanner (unseen app): scan side both -> front
        T1.Tier1Task(
            "fresh2-simplescan-side", "simplescan",
            "Set the scan side to Front (front page only) in Document Scanner preferences.",
            ("gsettings set org.gnome.SimpleScan page-side 'both'",),
            ("simple-scan",),
            _eq_str("org.gnome.SimpleScan", "page-side", "front"),
            "Document Scanner", max_steps=16,
            app_patterns=("simple-scan", "org.gnome.SimpleScan", "Document Scanner", "ドキュメントスキャナー"),
            title_patterns=None,
        ),
        # 4. Boxes (unseen app): view list-view -> icon-view
        T1.Tier1Task(
            "fresh2-boxes-view", "boxes",
            "Switch the Boxes view to Grid / Icon view.",
            ("gsettings set org.gnome.boxes view 'list-view'",),
            ("gnome-boxes",),
            _eq_str("org.gnome.boxes", "view", "icon-view"),
            "Boxes", max_steps=14,
            app_patterns=("gnome-boxes", "org.gnome.Boxes", "Boxes"),
            title_patterns=None,
        ),
        # 5. Camera / Snapshot (unseen app): disable shutter sound
        T1.Tier1Task(
            "fresh2-snapshot-shutter", "snapshot",
            "Turn off Play Shutter Sound in the Camera preferences.",
            ("gsettings set org.gnome.Snapshot play-shutter-sound true",),
            ("snapshot",),
            _eq_bool("org.gnome.Snapshot", "play-shutter-sound", False),
            "Camera", max_steps=16,
            app_patterns=("snapshot", "org.gnome.Snapshot", "Camera", "カメラ"),
            title_patterns=None,
        ),
        # 6. Maps (unseen app): show scale false -> true
        T1.Tier1Task(
            "fresh2-maps-scale", "maps",
            "Turn on Show Scale in Maps.",
            ("gsettings set org.gnome.Maps show-scale false",),
            ("gnome-maps",),
            _eq_bool("org.gnome.Maps", "show-scale", True),
            "Maps", max_steps=16,
            app_patterns=("gnome-maps", "org.gnome.Maps", "Maps", "地図"),
            title_patterns=None,
        ),
        # 7. Settings Power (unseen panel/key): show battery percentage
        T1.Tier1Task(
            "fresh2-settings-battery-pct", "settings",
            "Turn on Show Battery Percentage in Settings Power preferences.",
            (
                "gsettings set org.gnome.Settings last-panel 'network'",
                "gsettings set org.gnome.desktop.interface show-battery-percentage false",
            ),
            ("gnome-control-center",),
            _eq_bool("org.gnome.desktop.interface", "show-battery-percentage", True),
            "Settings", max_steps=16,
            app_patterns=("gnome-control-center", "Settings", "設定"),
            title_patterns=None,
        ),
        # 8. Settings Multitasking (unseen panel/key): disable Hot Corner
        T1.Tier1Task(
            "fresh2-settings-hot-corners", "settings",
            "Turn off Hot Corner in Settings Multitasking preferences.",
            (
                "gsettings set org.gnome.Settings last-panel 'network'",
                "gsettings set org.gnome.desktop.interface enable-hot-corners true",
            ),
            ("gnome-control-center",),
            _eq_bool("org.gnome.desktop.interface", "enable-hot-corners", False),
            "Settings", max_steps=16,
            app_patterns=("gnome-control-center", "Settings", "設定"),
            title_patterns=None,
        ),
        # 9. Settings Multitasking (unseen panel/key): disable Active Screen Edges
        T1.Tier1Task(
            "fresh2-settings-edge-tiling", "settings",
            "Turn off Active Screen Edges in Settings Multitasking preferences.",
            (
                "gsettings set org.gnome.Settings last-panel 'network'",
                "gsettings set org.gnome.mutter edge-tiling true",
            ),
            ("gnome-control-center",),
            _eq_bool("org.gnome.mutter", "edge-tiling", False),
            "Settings", max_steps=16,
            app_patterns=("gnome-control-center", "Settings", "設定"),
            title_patterns=None,
        ),
        # 10. Settings Power (unseen panel/combo): Power Button Behavior -> Nothing
        T1.Tier1Task(
            "fresh2-settings-power-button", "settings",
            "Set Power Button Behavior to Nothing in Settings Power preferences.",
            (
                "gsettings set org.gnome.Settings last-panel 'network'",
                "gsettings set org.gnome.settings-daemon.plugins.power power-button-action 'suspend'",
            ),
            ("gnome-control-center",),
            _eq_str("org.gnome.settings-daemon.plugins.power", "power-button-action", "nothing"),
            "Settings", max_steps=16,
            app_patterns=("gnome-control-center", "Settings", "設定"),
            title_patterns=None,
        ),
    ]


def collect_state():
    gs = {}
    for s, k in GSETTINGS_KEYS:
        gs[(s, k)] = R.sh(f"gsettings get {s} {k}").stdout.strip()
    return {"gsettings": gs}


def cleanup_bench_apps():
    for sig in ("TERM", "KILL"):
        for proc_name in BENCH_PROCESSES:
            pat = rf"(^|/){re.escape(proc_name)}( |$)"
            R.sh(f"pkill -{sig} -f {shlex.quote(pat)} || true")
        time.sleep(0.35)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--llama-url", default="http://127.0.0.1:8080")
    ap.add_argument("--trajectory", default=None)
    ap.add_argument("--flags-json", default="{}")
    ap.add_argument("--bilingual", action="store_true")
    ap.add_argument("--free-sel", action="store_true")
    ap.add_argument("--nav", action="store_true")
    ap.add_argument("--think", action="store_true")
    ap.add_argument("--no-nav-examples", action="store_true")
    ap.add_argument("tasks", nargs="*")
    args = ap.parse_args()

    extra_flags = json.loads(args.flags_json)
    if args.bilingual:
        extra_flags["bilingual_view"] = True
    if args.free_sel:
        extra_flags["allow_free_sel"] = True
    if args.nav:
        extra_flags["nav_guidance"] = True
    if args.think:
        extra_flags["think_line"] = True
    if args.no_nav_examples:
        extra_flags["nav_examples"] = False

    prior_session = R2._session_setup()
    before_gs = {
        (s, k): R.sh(f"gsettings get {s} {k}").stdout.strip()
        for s, k in GSETTINGS_KEYS
    }
    tasks = [t for t in _make_tasks() if not args.tasks or t.name in args.tasks]
    model = R.make_llama_model(args.llama_url)
    writer = None
    if args.trajectory:
        from aios.trajectory import TrajectoryWriter
        writer = TrajectoryWriter(args.trajectory, append=True)

    # Pure-model flags: rule_layer=False, zero packs, zero native bypass!
    pure_flags = dict(R.MODEL_FLAGS)
    pure_flags["rule_layer"] = False
    pure_flags.update(extra_flags)

    try:
        cleanup_bench_apps()
        for task in tasks:
            cleanup_bench_apps()
            for cmd in task.reset:
                R.sh(cmd)
            t0 = time.perf_counter()
            provider = AtspiProvider()
            live = LiveCompositor(
                provider, app=task.app_patterns,
                window_title=task.title_patterns,
                native_file_root=TESTDIR,
                allow_destructive=False,
            )
            proc = subprocess.Popen(
                task.launches[0],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            deadline = time.time() + 20.0
            while time.time() < deadline:
                time.sleep(1.0)
                try:
                    snap = live.refresh()
                    if len(to_lines(snap).splitlines()) > 2:
                        break
                except Exception:
                    pass
            try:
                res = agent_run(
                    live, task.prompt, model,
                    max_steps=task.max_steps,
                    verify=lambda _s, t=task: bool(t.check(collect_state())),
                    trajectory_callback=writer,
                    packs=(),
                    **pure_flags,
                )
            except Exception as exc:
                dt = time.perf_counter() - t0
                print(json.dumps({
                    "task": task.name, "ok": False, "false_success": False,
                    "error": f"{type(exc).__name__}: {exc}",
                    "wall_s": round(dt, 2),
                }, ensure_ascii=False), flush=True)
                continue
            finally:
                try:
                    proc.terminate()
                except Exception:
                    pass
            dt = time.perf_counter() - t0
            ok = bool(task.check(collect_state()))
            false_success = bool(res.done and not ok)
            print(json.dumps({
                "task": task.name,
                "ok": ok,
                "done": res.done,
                "failed": res.failed,
                "false_success": false_success,
                "decodes": res.decodes,
                "rule_steps": res.rule_steps,
                "steps": res.steps,
                "model_ms": round(res.model_ms, 1),
                "wall_s": round(dt, 2),
                "summary": res.summary[:100],
                "errors": res.errors[:4],
                "history": res.history[-8:],
            }, ensure_ascii=False), flush=True)
        cleanup_bench_apps()
    finally:
        if writer:
            writer.close()
        for (s, k), val in before_gs.items():
            if val:
                R.sh(f"gsettings set {s} {k} {shlex.quote(val)}")
        R2._session_restore(prior_session)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
