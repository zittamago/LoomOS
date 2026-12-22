#!/usr/bin/env python3
"""Fresh unseen real-desktop GUI generalization holdout (8 tasks, pure 3B).

ZERO UI/AT-SPI inspection was performed before freezing code and LoRA weights.
Every task uses a fresh unseen Fedora GNOME application or fresh unseen
Settings panel/key completely disjoint from both:
  - the 10-task dev benchmark (eval/pure_gui_3b_dev.py), and
  - the synthetic exploration-prior LoRA training data.

Evaluates pure Qwen2.5-3B GUI operation with:
  - rule_layer=False (zero rule crutches, zero native bypasses)
  - packs=() (zero setup packs)
  - 100% local_only execution (zero network I/O)
  - Backend gsettings verification (false_success = 0)
  - Strict pre/post gsettings, toolkit-accessibility, and window cleanup
    (benchmark apps ONLY — never terminates ptyxis or user windows).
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

TESTDIR = os.path.expanduser("~/aios-pure3b-fresh")

# Benchmark apps ONLY — never include ptyxis or user windows!
BENCH_PROCESSES = {
    "sysmon": "gnome-system-monitor",
    "weather": "gnome-weather",
    "contacts": "gnome-contacts",
    "web": "epiphany",
    "settings": "gnome-control-center",
}

APP_PATTERNS = {
    "sysmon": ("gnome-system-monitor", "System Monitor", "システムモニター"),
    "weather": ("gnome-weather", "org.gnome.Weather", "Weather", "天気", "gjs"),
    "contacts": ("gnome-contacts", "Contacts", "連絡先"),
    "web": ("epiphany", "Web", "ウェブ", "GNOME Web"),
    "settings": ("gnome-control-center", "Settings", "設定"),
}

TITLE_PATTERNS = {
    "sysmon": ("System Monitor", "システムモニター", "Preferences", "設定"),
    "weather": ("Weather", "天気", "Preferences", "設定"),
    "contacts": ("Contacts", "連絡先", "Preferences", "設定"),
    "web": ("Web", "ウェブ", "Preferences", "設定", "New Tab", "新しいタブ"),
    "settings": ("Settings", "設定", "Preferences", "サウンド", "通知", "マウス",
                 "タッチパッド", "外観", "ディスプレイ", "システム"),
}


def _norm_gs(val: str) -> str:
    v = re.sub(r"^u?int(32|64)\s+", "", (val or "").strip())
    return v.strip("'")


def _eq_str(schema: str, key: str, want: str):
    def check(state: dict) -> bool:
        got = state.get("gsettings", {}).get((schema, key), "")
        return _norm_gs(got) == _norm_gs(want)
    return check


def _eq_float(schema: str, key: str, want: float, tol: float = 0.1):
    def check(state: dict) -> bool:
        got = _norm_gs(state.get("gsettings", {}).get((schema, key), ""))
        try:
            return abs(float(got) - want) <= tol
        except ValueError:
            return False
    return check


def _make_tasks():
    os.makedirs(TESTDIR, exist_ok=True)
    return [
        # 1. Fresh app: System Monitor (Main Menu -> Preferences -> toggle)
        T1.Tier1Task(
            "fresh-sysmon-stacked-cpu", "sysmon",
            "Turn on Draw CPU chart as stacked area chart in the System Monitor preferences.",
            ("gsettings set org.gnome.gnome-system-monitor cpu-stacked-area-chart false",),
            ("gnome-system-monitor",),
            _eq_str("org.gnome.gnome-system-monitor", "cpu-stacked-area-chart", "true"),
            "System Monitor", max_steps=16,
            app_patterns=APP_PATTERNS["sysmon"],
            title_patterns=TITLE_PATTERNS["sysmon"],
        ),
        # 2. Fresh app: Weather (Main Menu -> Temperature Unit -> Fahrenheit)
        T1.Tier1Task(
            "fresh-weather-fahrenheit", "weather",
            "Set the temperature unit to Fahrenheit in Weather.",
            ("gsettings set org.gnome.GWeather4 temperature-unit 'centigrade'",),
            ("gnome-weather",),
            _eq_str("org.gnome.GWeather4", "temperature-unit", "fahrenheit"),
            "Weather", max_steps=16,
            app_patterns=APP_PATTERNS["weather"],
            title_patterns=TITLE_PATTERNS["weather"],
        ),
        # 3. Fresh app: Contacts (Main Menu -> Preferences -> Sort by surname)
        T1.Tier1Task(
            "fresh-contacts-surname", "contacts",
            "Sort contacts by surname (last name) in the Contacts preferences.",
            ("gsettings set org.gnome.Contacts sort-on-surname false",),
            ("gnome-contacts",),
            _eq_str("org.gnome.Contacts", "sort-on-surname", "true"),
            "Contacts", max_steps=16,
            app_patterns=APP_PATTERNS["contacts"],
            title_patterns=TITLE_PATTERNS["contacts"],
        ),
        # 4. Fresh app: GNOME Web / Epiphany (Main Menu -> Preferences -> Start in Incognito)
        T1.Tier1Task(
            "fresh-web-incognito", "web",
            "Enable Start in Incognito Mode in the Web preferences.",
            ("gsettings set org.gnome.Epiphany start-in-incognito-mode false",),
            ("epiphany",),
            _eq_str("org.gnome.Epiphany", "start-in-incognito-mode", "true"),
            "Web", max_steps=16,
            app_patterns=APP_PATTERNS["web"],
            title_patterns=TITLE_PATTERNS["web"],
        ),
        # 5. Fresh Settings panel: Sound -> Over-Amplification toggle
        T1.Tier1Task(
            "fresh-settings-overamp", "settings",
            "Turn on Over-Amplification (allow volume above 100%) in the Settings sound preferences.",
            ("gsettings set org.gnome.desktop.sound allow-volume-above-100-percent false",),
            ("gnome-control-center",),
            _eq_str("org.gnome.desktop.sound", "allow-volume-above-100-percent", "true"),
            "Settings", max_steps=16,
            app_patterns=APP_PATTERNS["settings"],
            title_patterns=TITLE_PATTERNS["settings"],
        ),
        # 6. Fresh Settings panel: Notifications -> Do Not Disturb (show-banners=false)
        T1.Tier1Task(
            "fresh-settings-dnd", "settings",
            "Turn on Do Not Disturb in the Settings notifications preferences.",
            ("gsettings set org.gnome.desktop.notifications show-banners true",),
            ("gnome-control-center",),
            _eq_str("org.gnome.desktop.notifications", "show-banners", "false"),
            "Settings", max_steps=16,
            app_patterns=APP_PATTERNS["settings"],
            title_patterns=TITLE_PATTERNS["settings"],
        ),
        # 7. Fresh Settings tab + negative float slider: Touchpad -> Pointer Speed -0.5
        T1.Tier1Task(
            "fresh-settings-touchpad-speed", "settings",
            "Set the touchpad pointer speed to -0.5 in the Settings touchpad preferences.",
            ("gsettings set org.gnome.desktop.peripherals.touchpad speed 0.0",),
            ("gnome-control-center",),
            _eq_float("org.gnome.desktop.peripherals.touchpad", "speed", -0.5, tol=0.12),
            "Settings", max_steps=16,
            app_patterns=APP_PATTERNS["settings"],
            title_patterns=TITLE_PATTERNS["settings"],
        ),
        # 8. Fresh Settings tab + toggle: Touchpad -> Tap to Click off
        T1.Tier1Task(
            "fresh-settings-touchpad-tap", "settings",
            "Turn off Tap to Click in the Settings touchpad preferences.",
            ("gsettings set org.gnome.desktop.peripherals.touchpad tap-to-click true",),
            ("gnome-control-center",),
            _eq_str("org.gnome.desktop.peripherals.touchpad", "tap-to-click", "false"),
            "Settings", max_steps=16,
            app_patterns=APP_PATTERNS["settings"],
            title_patterns=TITLE_PATTERNS["settings"],
        ),
    ]


GSETTINGS_KEYS = [
    ("org.gnome.gnome-system-monitor", "cpu-stacked-area-chart"),
    ("org.gnome.GWeather4", "temperature-unit"),
    ("org.gnome.Contacts", "sort-on-surname"),
    ("org.gnome.Epiphany", "start-in-incognito-mode"),
    ("org.gnome.desktop.sound", "allow-volume-above-100-percent"),
    ("org.gnome.desktop.notifications", "show-banners"),
    ("org.gnome.desktop.peripherals.touchpad", "speed"),
    ("org.gnome.desktop.peripherals.touchpad", "tap-to-click"),
]


def collect_state():
    gs = {}
    for s, k in GSETTINGS_KEYS:
        gs[(s, k)] = R.sh(f"gsettings get {s} {k}").stdout.strip()
    return {"gsettings": gs}


def cleanup_bench_apps():
    """Terminate ONLY our 5 benchmark apps (never ptyxis/user windows)."""
    for sig in ("TERM", "KILL"):
        for proc_name in BENCH_PROCESSES.values():
            pat = rf"(^|/){proc_name}( |$)"
            R.sh(f"pkill -{sig} -f {shlex.quote(pat)} || true")
        R.sh(f"pkill -{sig} -f 'org\\.gnome\\.Weather' || true")
        time.sleep(0.4)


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
