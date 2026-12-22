#!/usr/bin/env python3
"""Pure-model Qwen2.5-3B real-desktop GUI dev benchmark (10 GUI-solvable tasks).

Measures Qwen2.5-3B's *autonomous* GUI operation capability on real Fedora/GNOME
applications with:
  - rule_layer=False (zero rule crutches, zero native bypasses)
  - packs=() (zero setup packs)
  - 100% GUI-solvable targets from already-seen dev apps/keys ONLY
    (never touches fresh holdout apps/keys)
  - Backend gsettings verification (false success = 0)
  - Full pre/post gsettings & toolkit-accessibility restoration
  - Strict inter-task cleanup of benchmark apps only (never kills ptyxis/user apps)

Usage (on dynabook inside graphical session):
    python3 eval/pure_gui_3b_dev.py --llama-url http://127.0.0.1:8080 \
        --trajectory ~/aios-pure3b-baseline-traj.jsonl [task-name ...]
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
from aios.agent import default_chat_template, run_task as agent_run  # noqa: E402
from aios.live import AtspiProvider, LiveCompositor  # noqa: E402
from aios.serialize import to_lines  # noqa: E402

TESTDIR = os.path.expanduser("~/aios-pure3b-dev")

# Benchmark apps ONLY — never include ptyxis or user shells!
BENCH_PROCESSES = {
    "settings": "gnome-control-center",
    "editor": "gnome-text-editor",
    "files": "nautilus",
    "calculator": "gnome-calculator",
}

APP_PATTERNS = {
    "settings": ("gnome-control-center", "Settings", "設定"),
    "editor": ("gnome-text-editor", "Text Editor", "テキストエディター"),
    "files": ("nautilus", "Files", "ファイル"),
    "calculator": ("gnome-calculator", "Calculator", "電卓"),
}

TITLE_PATTERNS = {
    "settings": ("Settings", "設定", "Preferences", "外観", "ディスプレイ",
                 "マウス", "システム", "日付と時刻", "電源"),
    "editor": ("Text Editor", "テキストエディター", "note-3b.txt", "設定",
               "Preferences"),
    "files": ("Files", "ファイル", "aios-pure3b-dev", "設定", "Preferences"),
    "calculator": ("Calculator", "電卓", "設定", "Preferences"),
}


def _norm_gs(val: str) -> str:
    v = re.sub(r"^u?int(32|64)\s+", "", (val or "").strip())
    return v.strip("'")


def _eq_str(schema: str, key: str, want: str):
    def check(state: dict) -> bool:
        got = state.get("gsettings", {}).get((schema, key), "")
        return _norm_gs(got) == _norm_gs(want)
    return check


def _eq_float(schema: str, key: str, want: float, tol: float = 0.08):
    def check(state: dict) -> bool:
        got = _norm_gs(state.get("gsettings", {}).get((schema, key), ""))
        try:
            return abs(float(got) - want) <= tol
        except ValueError:
            return False
    return check


def _eq_int(schema: str, key: str, want: int, tol: int = 100):
    def check(state: dict) -> bool:
        got = _norm_gs(state.get("gsettings", {}).get((schema, key), ""))
        try:
            return abs(float(got) - want) <= tol
        except ValueError:
            return False
    return check


def _make_tasks():
    os.makedirs(TESTDIR, exist_ok=True)
    note = os.path.join(TESTDIR, "note-3b.txt")
    return [
        # 1. Settings -> Appearance -> Dark style (nav + toggle)
        T1.Tier1Task(
            "settings-dark-mode", "settings",
            "Set the color scheme to dark in the Settings appearance preferences.",
            ("gsettings set org.gnome.desktop.interface color-scheme 'default'",),
            ("gnome-control-center",),
            _eq_str("org.gnome.desktop.interface", "color-scheme", "prefer-dark"),
            "Settings", max_steps=16,
            app_patterns=APP_PATTERNS["settings"],
            title_patterns=TITLE_PATTERNS["settings"],
        ),
        # 2. Settings -> System -> Date & Time -> 12h clock (deep nav + radio)
        T1.Tier1Task(
            "settings-clock-12h", "settings",
            "Set the clock format to 12h (AM/PM) in the Settings date and time preferences.",
            ("gsettings set org.gnome.desktop.interface clock-format '24h'",),
            ("gnome-control-center",),
            _eq_str("org.gnome.desktop.interface", "clock-format", "12h"),
            "Settings", max_steps=16,
            app_patterns=APP_PATTERNS["settings"],
            title_patterns=TITLE_PATTERNS["settings"],
        ),
        # 3. Settings -> Mouse & Touchpad -> Pointer speed 0.5 (nav + float slider)
        T1.Tier1Task(
            "settings-mouse-speed", "settings",
            "Set the mouse pointer speed to 0.5 in the Settings mouse preferences.",
            ("gsettings set org.gnome.desktop.peripherals.mouse speed 0.0",),
            ("gnome-control-center",),
            _eq_float("org.gnome.desktop.peripherals.mouse", "speed", 0.5, tol=0.1),
            "Settings", max_steps=16,
            app_patterns=APP_PATTERNS["settings"],
            title_patterns=TITLE_PATTERNS["settings"],
        ),
        # 4. Settings -> Displays -> Night Light -> temp 2700 (nav + subpage + slider)
        T1.Tier1Task(
            "settings-night-light-temp", "settings",
            "Set the night light color temperature to 2700 in the Settings display preferences.",
            (
                "gsettings set org.gnome.settings-daemon.plugins.color night-light-enabled true",
                "gsettings set org.gnome.settings-daemon.plugins.color night-light-temperature 4700",
            ),
            ("gnome-control-center",),
            _eq_int("org.gnome.settings-daemon.plugins.color", "night-light-temperature", 2700, tol=150),
            "Settings", max_steps=16,
            app_patterns=APP_PATTERNS["settings"],
            title_patterns=TITLE_PATTERNS["settings"],
        ),
        # 5. Settings -> System -> Date & Time -> week start Monday (deep nav + closed combo)
        T1.Tier1Task(
            "settings-week-start-monday", "settings",
            "Set the first day of the week to Monday in the Settings date and time preferences.",
            ("gsettings set org.gnome.desktop.calendar week-start-day 'sunday'",),
            ("gnome-control-center",),
            _eq_str("org.gnome.desktop.calendar", "week-start-day", "monday"),
            "Settings", max_steps=16,
            app_patterns=APP_PATTERNS["settings"],
            title_patterns=TITLE_PATTERNS["settings"],
        ),
        # 6. Text Editor -> Main Menu -> Preferences -> Show Map (menu + dialog + toggle)
        T1.Tier1Task(
            "editor-show-map", "editor",
            "Turn on Display Overview Map (show map) in the Text Editor preferences.",
            (
                f"mkdir -p {shlex.quote(TESTDIR)} && printf 'hello\\n' > {shlex.quote(note)}",
                "gsettings set org.gnome.TextEditor show-map false",
            ),
            ("gnome-text-editor", note),
            _eq_str("org.gnome.TextEditor", "show-map", "true"),
            "Text Editor", max_steps=16,
            app_patterns=APP_PATTERNS["editor"],
            title_patterns=TITLE_PATTERNS["editor"],
        ),
        # 7. Text Editor -> Main Menu -> Preferences -> Indent style Spaces (menu + dialog + combo)
        T1.Tier1Task(
            "editor-indent-spaces", "editor",
            "Set the indentation style (character) to Spaces in the Text Editor preferences.",
            (
                f"mkdir -p {shlex.quote(TESTDIR)} && printf 'hello\\n' > {shlex.quote(note)}",
                "gsettings set org.gnome.TextEditor indent-style 'tab'",
            ),
            ("gnome-text-editor", note),
            _eq_str("org.gnome.TextEditor", "indent-style", "space"),
            "Text Editor", max_steps=16,
            app_patterns=APP_PATTERNS["editor"],
            title_patterns=TITLE_PATTERNS["editor"],
        ),
        # 8. Files -> Main Menu -> Preferences -> Click policy Single (menu + dialog + radio)
        T1.Tier1Task(
            "files-click-single", "files",
            "Set the action to open items (click policy) to single click in the Files preferences.",
            (
                f"mkdir -p {shlex.quote(TESTDIR)}",
                "gsettings set org.gnome.nautilus.preferences click-policy 'double'",
            ),
            ("nautilus", TESTDIR),
            _eq_str("org.gnome.nautilus.preferences", "click-policy", "single"),
            "Files", max_steps=16,
            app_patterns=APP_PATTERNS["files"],
            title_patterns=TITLE_PATTERNS["files"],
        ),
        # 9. Files -> Main Menu -> Preferences -> Show thumbnails Never (menu + dialog + combo)
        T1.Tier1Task(
            "files-thumbnails-never", "files",
            "Set show image thumbnails to Never in the Files preferences.",
            (
                f"mkdir -p {shlex.quote(TESTDIR)}",
                "gsettings set org.gnome.nautilus.preferences show-image-thumbnails 'local-only'",
            ),
            ("nautilus", TESTDIR),
            _eq_str("org.gnome.nautilus.preferences", "show-image-thumbnails", "never"),
            "Files", max_steps=16,
            app_patterns=APP_PATTERNS["files"],
            title_patterns=TITLE_PATTERNS["files"],
        ),
        # 10. Calculator -> Main Menu -> Preferences -> Angle units Radians (menu + dialog + combo)
        T1.Tier1Task(
            "calc-angle-radians", "calculator",
            "Set the angle units to Radians in the Calculator preferences.",
            ("gsettings set org.gnome.calculator angle-units 'degrees'",),
            ("gnome-calculator",),
            _eq_str("org.gnome.calculator", "angle-units", "radians"),
            "Calculator", max_steps=16,
            app_patterns=APP_PATTERNS["calculator"],
            title_patterns=TITLE_PATTERNS["calculator"],
        ),
    ]


GSETTINGS_KEYS = [
    ("org.gnome.desktop.interface", "color-scheme"),
    ("org.gnome.desktop.interface", "clock-format"),
    ("org.gnome.desktop.peripherals.mouse", "speed"),
    ("org.gnome.settings-daemon.plugins.color", "night-light-enabled"),
    ("org.gnome.settings-daemon.plugins.color", "night-light-temperature"),
    ("org.gnome.desktop.calendar", "week-start-day"),
    ("org.gnome.TextEditor", "show-map"),
    ("org.gnome.TextEditor", "indent-style"),
    ("org.gnome.nautilus.preferences", "click-policy"),
    ("org.gnome.nautilus.preferences", "show-image-thumbnails"),
    ("org.gnome.calculator", "angle-units"),
]


def collect_state():
    gs = {}
    for s, k in GSETTINGS_KEYS:
        gs[(s, k)] = R.sh(f"gsettings get {s} {k}").stdout.strip()
    return {"gsettings": gs}


def cleanup_bench_apps():
    """Terminate ONLY our 4 benchmark apps (never ptyxis/user windows)."""
    for sig in ("TERM", "KILL"):
        for proc_name in BENCH_PROCESSES.values():
            pat = rf"(^|/){proc_name}( |$)"
            R.sh(f"pkill -{sig} -f {shlex.quote(pat)} || true")
        time.sleep(0.4)
    R.clear_editor_draft_state()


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
            # Wait for non-empty snapshot up to 20s
            deadline = time.time() + 20.0
            lines = ""
            while time.time() < deadline:
                time.sleep(1.0)
                try:
                    snap = live.refresh()
                    lines = to_lines(snap)
                    if len(lines.splitlines()) > 2:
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
