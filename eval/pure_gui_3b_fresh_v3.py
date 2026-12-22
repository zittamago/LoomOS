#!/usr/bin/env python3
"""BLIND Fresh-v3 unknown-app & deep-subpage generalization benchmark for Pure Qwen2.5-3B (10 tasks).

Strict scientific isolation (SHA-256 frozen before ANY run; ZERO apps launched/inspected prior to freeze):
  - 4 tasks across 2 COMPLETELY UNSEEN offline GNOME applications (never launched/inspected/trained):
      1. loupe  (Image Viewer, local .webp): org.gnome.Loupe show-properties (false -> true)
      2. papers (Document Viewer, local .pdf): org.gnome.Papers.Default dual-page (false -> true)
      3. papers (Document Viewer, local .pdf): org.gnome.Papers.Default continuous (true -> false)
      4. papers (Document Viewer, local .pdf): org.gnome.Papers.Default show-sidebar (true -> false)
  - 6 tasks across 4 COMPLETELY UNSEEN Settings panels & 5 deep subpages (starting from neutral Network):
      5. System > Date & Time:    org.gnome.desktop.interface clock-show-weekday (false -> true)
      6. System > Date & Time:    org.gnome.desktop.interface clock-show-seconds (false -> true)
      7. Wellbeing (GNOME 48+):   org.gnome.desktop.screen-time-limits history-enabled (false -> true)
      8. Privacy & Security > File History & Trash:
                                  org.gnome.desktop.privacy remember-recent-files (true -> false)
      9. Accessibility > Pointing & Clicking:
                                  org.gnome.desktop.interface locate-pointer (false -> true)
     10. Accessibility > Typing:  org.gnome.desktop.a11y.keyboard stickykeys-enable (false -> true)
  - 100% offline local_only (local .webp / .pdf + local gsettings; zero network requests).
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

TESTDIR = os.path.expanduser("~/aios-pure3b-fresh-v3")

# Benchmark apps ONLY — never ptyxis or user shells!
BENCH_PROCESSES = (
    "loupe",
    "papers",
    "gnome-control-center",
)

GSETTINGS_KEYS = [
    ("org.gnome.Loupe", "show-properties"),
    ("org.gnome.Papers.Default", "dual-page"),
    ("org.gnome.Papers.Default", "continuous"),
    ("org.gnome.Papers.Default", "show-sidebar"),
    ("org.gnome.desktop.interface", "clock-show-weekday"),
    ("org.gnome.desktop.interface", "clock-show-seconds"),
    ("org.gnome.desktop.screen-time-limits", "history-enabled"),
    ("org.gnome.desktop.privacy", "remember-recent-files"),
    ("org.gnome.desktop.interface", "locate-pointer"),
    ("org.gnome.desktop.a11y.keyboard", "stickykeys-enable"),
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
    img_path = "/usr/share/backgrounds/fedora-workstation/flight_dark.webp"
    pdf_path = "/usr/share/doc/fontconfig/fontconfig-user.pdf"
    return [
        # 1. Image Viewer (unseen offline app): show image properties
        T1.Tier1Task(
            "fresh3-loupe-properties", "loupe",
            "Show image properties in Image Viewer.",
            ("gsettings set org.gnome.Loupe show-properties false",),
            ("loupe", img_path),
            _eq_bool("org.gnome.Loupe", "show-properties", True),
            "Image Viewer", max_steps=14,
            app_patterns=("loupe", "org.gnome.Loupe", "Image Viewer", "画像ビューアー"),
            title_patterns=None,
        ),
        # 2. Document Viewer (unseen offline app): enable Dual Page view
        T1.Tier1Task(
            "fresh3-papers-dual-page", "papers",
            "Enable Dual Page view in Document Viewer.",
            ("gsettings set org.gnome.Papers.Default dual-page false",),
            ("papers", pdf_path),
            _eq_bool("org.gnome.Papers.Default", "dual-page", True),
            "Document Viewer", max_steps=16,
            app_patterns=("papers", "org.gnome.Papers", "Document Viewer", "ドキュメントビューアー"),
            title_patterns=None,
        ),
        # 3. Document Viewer (unseen offline app): disable Continuous scrolling
        T1.Tier1Task(
            "fresh3-papers-continuous", "papers",
            "Turn off Continuous scrolling in Document Viewer.",
            ("gsettings set org.gnome.Papers.Default continuous true",),
            ("papers", pdf_path),
            _eq_bool("org.gnome.Papers.Default", "continuous", False),
            "Document Viewer", max_steps=16,
            app_patterns=("papers", "org.gnome.Papers", "Document Viewer", "ドキュメントビューアー"),
            title_patterns=None,
        ),
        # 4. Document Viewer (unseen offline app): hide sidebar
        T1.Tier1Task(
            "fresh3-papers-sidebar", "papers",
            "Hide the sidebar in Document Viewer.",
            ("gsettings set org.gnome.Papers.Default show-sidebar true",),
            ("papers", pdf_path),
            _eq_bool("org.gnome.Papers.Default", "show-sidebar", False),
            "Document Viewer", max_steps=14,
            app_patterns=("papers", "org.gnome.Papers", "Document Viewer", "ドキュメントビューアー"),
            title_patterns=None,
        ),
        # 5. Settings System > Date & Time (unseen 2-level subpage): Weekday
        T1.Tier1Task(
            "fresh3-settings-clock-weekday", "settings",
            "Turn on Weekday in Settings Date & Time preferences.",
            (
                "gsettings set org.gnome.Settings last-panel 'network'",
                "gsettings set org.gnome.desktop.interface clock-show-weekday false",
            ),
            ("gnome-control-center",),
            _eq_bool("org.gnome.desktop.interface", "clock-show-weekday", True),
            "Settings", max_steps=16,
            app_patterns=("gnome-control-center", "Settings", "設定"),
            title_patterns=None,
        ),
        # 6. Settings System > Date & Time (unseen 2-level subpage): Seconds
        T1.Tier1Task(
            "fresh3-settings-clock-seconds", "settings",
            "Turn on Seconds in Settings Date & Time preferences.",
            (
                "gsettings set org.gnome.Settings last-panel 'network'",
                "gsettings set org.gnome.desktop.interface clock-show-seconds false",
            ),
            ("gnome-control-center",),
            _eq_bool("org.gnome.desktop.interface", "clock-show-seconds", True),
            "Settings", max_steps=16,
            app_patterns=("gnome-control-center", "Settings", "設定"),
            title_patterns=None,
        ),
        # 7. Settings Wellbeing (brand-new GNOME 48+ unseen panel): Screen Time History
        T1.Tier1Task(
            "fresh3-settings-wellbeing-history", "settings",
            "Turn on Screen Time History in Settings Wellbeing preferences.",
            (
                "gsettings set org.gnome.Settings last-panel 'network'",
                "gsettings set org.gnome.desktop.screen-time-limits history-enabled false",
            ),
            ("gnome-control-center",),
            _eq_bool("org.gnome.desktop.screen-time-limits", "history-enabled", True),
            "Settings", max_steps=16,
            app_patterns=("gnome-control-center", "Settings", "設定"),
            title_patterns=None,
        ),
        # 8. Settings Privacy & Security > File History & Trash (unseen 2-level panel)
        T1.Tier1Task(
            "fresh3-settings-privacy-recent", "settings",
            "Turn off File History in Settings Privacy & Security preferences.",
            (
                "gsettings set org.gnome.Settings last-panel 'network'",
                "gsettings set org.gnome.desktop.privacy remember-recent-files true",
            ),
            ("gnome-control-center",),
            _eq_bool("org.gnome.desktop.privacy", "remember-recent-files", False),
            "Settings", max_steps=16,
            app_patterns=("gnome-control-center", "Settings", "設定"),
            title_patterns=None,
        ),
        # 9. Settings Accessibility > Pointing & Clicking (unseen 2-level panel): Locate Pointer
        T1.Tier1Task(
            "fresh3-settings-a11y-locate-pointer", "settings",
            "Turn on Locate Pointer in Settings Accessibility Pointing & Clicking preferences.",
            (
                "gsettings set org.gnome.Settings last-panel 'network'",
                "gsettings set org.gnome.desktop.interface locate-pointer false",
            ),
            ("gnome-control-center",),
            _eq_bool("org.gnome.desktop.interface", "locate-pointer", True),
            "Settings", max_steps=16,
            app_patterns=("gnome-control-center", "Settings", "設定"),
            title_patterns=None,
        ),
        # 10. Settings Accessibility > Typing (unseen 2-level panel): Sticky Keys
        T1.Tier1Task(
            "fresh3-settings-a11y-sticky-keys", "settings",
            "Turn on Sticky Keys in Settings Accessibility Typing preferences.",
            (
                "gsettings set org.gnome.Settings last-panel 'network'",
                "gsettings set org.gnome.desktop.a11y.keyboard stickykeys-enable false",
            ),
            ("gnome-control-center",),
            _eq_bool("org.gnome.desktop.a11y.keyboard", "stickykeys-enable", True),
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


def _count_bench_procs() -> int:
    total = 0
    for proc_name in BENCH_PROCESSES:
        out = R.sh(f"pgrep -xc {shlex.quote(proc_name)} || true").stdout.strip()
        try:
            total += int(out or "0")
        except ValueError:
            pass
    return total


def cleanup_bench_apps():
    for sig in ("TERM", "KILL"):
        for proc_name in BENCH_PROCESSES:
            R.sh(f"pkill -{sig} -x {shlex.quote(proc_name)} || true")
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
    ap.add_argument("--where", action="store_true")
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
    if args.where:
        extra_flags["where_header"] = True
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
        before_procs = _count_bench_procs()
        cleanup_bench_apps()
        after_pre_clean = _count_bench_procs()
        print(json.dumps({
            "hygiene_before": before_procs,
            "hygiene_after_pre_clean": after_pre_clean,
            "verified_clean": after_pre_clean == 0,
        }), flush=True)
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
                list(task.launches[0]),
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
        after_procs = _count_bench_procs()
        print(json.dumps({
            "hygiene_after": after_procs,
            "verified_clean": after_procs == 0,
        }), flush=True)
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
