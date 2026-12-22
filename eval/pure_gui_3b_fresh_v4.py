#!/usr/bin/env python3
"""BLIND Fresh-v4 unseen OS-wall & unknown-task generalization benchmark for Pure Qwen2.5-3B (10 tasks).

Strict scientific isolation (SHA-256 frozen before ANY run; ZERO tasks launched/inspected prior to freeze):
  Exercises real Fedora 45 / GNOME Wayland / GTK4 walls + unseen Settings subpages & shapes:
    1. fresh4-zenity-checklist:         Zenity GTK4 --checklist (check "Sync" + OK, stdout verified)
    2. fresh4-zenity-radiolist:         Zenity GTK4 --radiolist (select "Turbo" + OK, stdout verified)
    3. fresh4-portal-filechooser:       GTK4 Gtk.FileDialog -> NautilusFileChooser portal (open "report.txt")
    4. fresh4-settings-wallpaper-drool: Settings Appearance GtkFlowBoxChild wallpaper grid ("Drool")
    5. fresh4-settings-power-blank:     Settings Power AdwComboRow (idle-delay 300 -> 600, "10 minutes")
    6. fresh4-settings-a11y-bounce:     Settings Accessibility > Typing (bouncekeys-enable false -> true)
    7. fresh4-settings-a11y-slow:       Settings Accessibility > Typing (slowkeys-enable false -> true)
    8. fresh4-settings-a11y-mousekeys:  Settings Accessibility > Pointing & Clicking (mousekeys-enable false -> true)
    9. fresh4-settings-touchpad-scroll: Settings Mouse & Touchpad > Touchpad (natural-scroll true -> false)
   10. fresh4-settings-notif-lock:      Settings Notifications (show-in-lock-screen true -> false)

  - 100% offline local_only (zero network requests).
  - Pure 3B GUI operation ONLY: rule_layer=False, packs=(), zero native bypass.
  - Strict backend verification (false_success = 0 enforced).
  - Full pre/post gsettings & toolkit-accessibility restoration; never touches ptyxis or user windows.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from typing import Callable, Optional

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import run_tier1 as R  # noqa: E402
import run_tier2 as R2  # noqa: E402
from aios.agent import run_task as agent_run  # noqa: E402
from aios.live import AtspiProvider, LiveCompositor  # noqa: E402
from aios.serialize import to_lines  # noqa: E402

TESTDIR = os.path.expanduser("~/aios-pure3b-fresh-v4")

GSETTINGS_KEYS = [
    ("org.gnome.desktop.background", "picture-uri"),
    ("org.gnome.desktop.background", "picture-uri-dark"),
    ("org.gnome.desktop.session", "idle-delay"),
    ("org.gnome.desktop.a11y.keyboard", "bouncekeys-enable"),
    ("org.gnome.desktop.a11y.keyboard", "slowkeys-enable"),
    ("org.gnome.desktop.a11y.keyboard", "mousekeys-enable"),
    ("org.gnome.desktop.peripherals.touchpad", "natural-scroll"),
    ("org.gnome.desktop.notifications", "show-in-lock-screen"),
    ("org.gnome.Settings", "last-panel"),
]

_PORTAL_HELPER = r"""
import gi, os, sys
gi.require_version('Gtk', '4.0')
from gi.repository import Gtk, Gio, GLib

folder = sys.argv[1]
out_file = sys.argv[2]

def on_activate(app):
    win = Gtk.ApplicationWindow(application=app, title="LoomOSFilePickHost")
    win.set_default_size(320, 120)
    win.present()
    def open_dlg():
        dlg = Gtk.FileDialog(title="Open Document")
        dlg.set_initial_folder(Gio.File.new_for_path(folder))
        def on_done(d, res):
            try:
                f = d.open_finish(res)
                if f is not None:
                    with open(out_file, "w", encoding="utf-8") as fh:
                        fh.write(os.path.basename(f.get_path() or ""))
            except Exception:
                pass
            app.quit()
        dlg.open(win, None, on_done)
        return False
    GLib.timeout_add(350, open_dlg)

app = Gtk.Application(application_id="org.loomos.fresh4.filepick")
app.connect("activate", on_activate)
app.run(None)
"""


def _norm_gs(val: str) -> str:
    v = re.sub(r"^u?int(32|64)\s+", "", (val or "").strip())
    return v.strip("'")


def _read_gs(schema: str, key: str) -> str:
    return R.sh(f"gsettings get {schema} {key}").stdout.strip()


@dataclass
class Fresh4Task:
    name: str
    kind: str  # "zenity", "portal", "settings"
    prompt: str
    reset_cmds: tuple
    argv: tuple
    check: Callable[[dict], bool]
    app_patterns: tuple
    title_patterns: Optional[tuple] = None
    max_steps: int = 16
    out_file: Optional[str] = None


def _make_tasks(workdir: str) -> list[Fresh4Task]:
    os.makedirs(workdir, exist_ok=True)
    pick_dir = os.path.join(workdir, "docs")
    os.makedirs(pick_dir, exist_ok=True)
    for fn in ("alpha.txt", "notes.txt", "report.txt"):
        with open(os.path.join(pick_dir, fn), "w", encoding="utf-8") as fh:
            fh.write(f"sample {fn}\n")
    helper_py = os.path.join(workdir, "portal_pick.py")
    with open(helper_py, "w", encoding="utf-8") as fh:
        fh.write(_PORTAL_HELPER)
    picked_file = os.path.join(workdir, "picked.txt")
    zen_chk_out = os.path.join(workdir, "zen_checklist.txt")
    zen_rad_out = os.path.join(workdir, "zen_radiolist.txt")

    def _read_txt(path: str) -> str:
        try:
            return open(path, encoding="utf-8").read().strip()
        except Exception:
            return ""

    return [
        # 1. Zenity GTK4 --checklist (Wall 1: GtkCheckButton inside GtkColumnView)
        Fresh4Task(
            name="fresh4-zenity-checklist",
            kind="zenity",
            prompt="Check Sync in the list and press OK.",
            reset_cmds=(),
            argv=(
                "zenity", "--list", "--checklist", "--title=Module Picker",
                "--column=Select", "--column=Module",
                "FALSE", "Backup", "FALSE", "Sync", "TRUE", "Index",
            ),
            check=lambda _st, p=zen_chk_out: "Sync" in _read_txt(p).split("|"),
            app_patterns=("zenity", "Module Picker"),
            title_patterns=("Module Picker",),
            max_steps=12,
            out_file=zen_chk_out,
        ),
        # 2. Zenity GTK4 --radiolist (Wall 1: radio button inside GtkColumnView)
        Fresh4Task(
            name="fresh4-zenity-radiolist",
            kind="zenity",
            prompt="Select Turbo in the list and press OK.",
            reset_cmds=(),
            argv=(
                "zenity", "--list", "--radiolist", "--title=Profile Picker",
                "--column=Pick", "--column=Profile",
                "FALSE", "Quiet", "TRUE", "Balanced", "FALSE", "Turbo",
            ),
            check=lambda _st, p=zen_rad_out: _read_txt(p) == "Turbo",
            app_patterns=("zenity", "Profile Picker"),
            title_patterns=("Profile Picker",),
            max_steps=12,
            out_file=zen_rad_out,
        ),
        # 3. GTK4 Portal File Chooser (Wall 2: NautilusFileChooser)
        Fresh4Task(
            name="fresh4-portal-filechooser",
            kind="portal",
            prompt="Select report.txt and press Open in the file chooser dialog.",
            reset_cmds=(),
            argv=("python3", helper_py, pick_dir, picked_file),
            check=lambda _st, p=picked_file: _read_txt(p) == "report.txt",
            app_patterns=("python3", "LoomOSFilePickHost"),
            title_patterns=None,
            max_steps=14,
            out_file=picked_file,
        ),
        # 4. Settings Appearance Wallpaper Grid (Wall 4: GtkFlowBoxChild + sidebar)
        Fresh4Task(
            name="fresh4-settings-wallpaper-drool",
            kind="settings",
            prompt="Select the Drool wallpaper in Settings Appearance.",
            reset_cmds=(
                "gsettings set org.gnome.Settings last-panel 'network'",
                "gsettings set org.gnome.desktop.background picture-uri 'file:///usr/share/backgrounds/f45/default/f45-01-day.jxl'",
                "gsettings set org.gnome.desktop.background picture-uri-dark 'file:///usr/share/backgrounds/f45/default/f45-01-night.jxl'",
            ),
            argv=("gnome-control-center",),
            check=lambda _st: "drool" in _read_gs("org.gnome.desktop.background", "picture-uri").lower(),
            app_patterns=("gnome-control-center", "Settings", "設定"),
            max_steps=14,
        ),
        # 5. Settings Power Screen Blank AdwComboRow (Wall 5: direct AdwComboRow sel)
        Fresh4Task(
            name="fresh4-settings-power-blank",
            kind="settings",
            prompt="Set Screen Blank to 10 minutes in Settings Power preferences.",
            reset_cmds=(
                "gsettings set org.gnome.Settings last-panel 'network'",
                "gsettings set org.gnome.desktop.session idle-delay 300",
            ),
            argv=("gnome-control-center",),
            check=lambda _st: _norm_gs(_read_gs("org.gnome.desktop.session", "idle-delay")) == "600",
            app_patterns=("gnome-control-center", "Settings", "設定"),
            max_steps=16,
        ),
        # 6. Settings Accessibility > Typing: Bounce Keys (2-level subpage)
        Fresh4Task(
            name="fresh4-settings-a11y-bounce",
            kind="settings",
            prompt="Turn on Bounce Keys in Settings Accessibility Typing preferences.",
            reset_cmds=(
                "gsettings set org.gnome.Settings last-panel 'network'",
                "gsettings set org.gnome.desktop.a11y.keyboard bouncekeys-enable false",
            ),
            argv=("gnome-control-center",),
            check=lambda _st: _norm_gs(_read_gs("org.gnome.desktop.a11y.keyboard", "bouncekeys-enable")) == "true",
            app_patterns=("gnome-control-center", "Settings", "設定"),
            max_steps=16,
        ),
        # 7. Settings Accessibility > Typing: Slow Keys (2-level subpage)
        Fresh4Task(
            name="fresh4-settings-a11y-slow",
            kind="settings",
            prompt="Turn on Slow Keys in Settings Accessibility Typing preferences.",
            reset_cmds=(
                "gsettings set org.gnome.Settings last-panel 'network'",
                "gsettings set org.gnome.desktop.a11y.keyboard slowkeys-enable false",
            ),
            argv=("gnome-control-center",),
            check=lambda _st: _norm_gs(_read_gs("org.gnome.desktop.a11y.keyboard", "slowkeys-enable")) == "true",
            app_patterns=("gnome-control-center", "Settings", "設定"),
            max_steps=16,
        ),
        # 8. Settings Accessibility > Pointing & Clicking: Mouse Keys (2-level subpage)
        Fresh4Task(
            name="fresh4-settings-a11y-mousekeys",
            kind="settings",
            prompt="Turn on Mouse Keys in Settings Accessibility Pointing & Clicking preferences.",
            reset_cmds=(
                "gsettings set org.gnome.Settings last-panel 'network'",
                "gsettings set org.gnome.desktop.a11y.keyboard mousekeys-enable false",
            ),
            argv=("gnome-control-center",),
            check=lambda _st: _norm_gs(_read_gs("org.gnome.desktop.a11y.keyboard", "mousekeys-enable")) == "true",
            app_patterns=("gnome-control-center", "Settings", "設定"),
            max_steps=16,
        ),
        # 9. Settings Mouse & Touchpad > Touchpad: Natural Scrolling (tabbed panel)
        Fresh4Task(
            name="fresh4-settings-touchpad-scroll",
            kind="settings",
            prompt="Turn off Natural Scrolling in Settings Touchpad preferences.",
            reset_cmds=(
                "gsettings set org.gnome.Settings last-panel 'network'",
                "gsettings set org.gnome.desktop.peripherals.touchpad natural-scroll true",
            ),
            argv=("gnome-control-center",),
            check=lambda _st: _norm_gs(_read_gs("org.gnome.desktop.peripherals.touchpad", "natural-scroll")) == "false",
            app_patterns=("gnome-control-center", "Settings", "設定"),
            max_steps=16,
        ),
        # 10. Settings Notifications: Lock Screen Notifications (unseen panel)
        Fresh4Task(
            name="fresh4-settings-notif-lock",
            kind="settings",
            prompt="Turn off Lock Screen Notifications in Settings Notifications preferences.",
            reset_cmds=(
                "gsettings set org.gnome.Settings last-panel 'network'",
                "gsettings set org.gnome.desktop.notifications show-in-lock-screen true",
            ),
            argv=("gnome-control-center",),
            check=lambda _st: _norm_gs(_read_gs("org.gnome.desktop.notifications", "show-in-lock-screen")) == "false",
            app_patterns=("gnome-control-center", "Settings", "設定"),
            max_steps=14,
        ),
    ]


def _kill_proc(proc: Optional[subprocess.Popen]) -> None:
    if proc is None:
        return
    try:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3.0)
            except Exception:
                proc.kill()
                proc.wait(timeout=2.0)
    except Exception:
        pass


def _count_bench_procs() -> int:
    total = 0
    for name in ("gnome-control-center", "zenity"):
        out = R.sh(f"pgrep -xc {shlex.quote(name)} || true").stdout.strip()
        try:
            total += int(out or "0")
        except ValueError:
            pass
    return total


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--llama-url", default="http://127.0.0.1:8080")
    ap.add_argument("--trajectory", default=None)
    ap.add_argument("--flags-json", default="{}")
    ap.add_argument("--bilingual", action="store_true")
    ap.add_argument("--free-sel", action="store_true")
    ap.add_argument("--nav", action="store_true")
    ap.add_argument("--where", action="store_true")
    ap.add_argument("--os-shim", default="", help="Path to libloomos_gtk4_a11y.so for LD_PRELOAD")
    ap.add_argument("tasks", nargs="*")
    args = ap.parse_args()

    extra_flags = json.loads(args.flags_json)
    if args.bilingual:
        extra_flags["bilingual_view"] = True
    if args.free_sel:
        extra_flags["allow_free_sel"] = True
    if args.nav:
        extra_flags["nav_guidance"] = True
    if args.where:
        extra_flags["where_header"] = True

    os.environ.setdefault("XDG_CURRENT_DESKTOP", "GNOME")
    prior_session = R2._session_setup()
    before_gs = {(s, k): _read_gs(s, k) for s, k in GSETTINGS_KEYS}
    tasks = [t for t in _make_tasks(TESTDIR) if not args.tasks or t.name in args.tasks]
    model = R.make_llama_model(args.llama_url)
    writer = None
    if args.trajectory:
        from aios.trajectory import TrajectoryWriter
        writer = TrajectoryWriter(args.trajectory, append=True)

    pure_flags = dict(R.MODEL_FLAGS)
    pure_flags["rule_layer"] = False
    pure_flags.update(extra_flags)

    launch_env = dict(os.environ)
    if args.os_shim and os.path.exists(args.os_shim):
        prev = launch_env.get("LD_PRELOAD", "")
        launch_env["LD_PRELOAD"] = f"{args.os_shim}:{prev}" if prev else args.os_shim

    try:
        before_procs = _count_bench_procs()
        print(json.dumps({
            "hygiene_before": before_procs,
            "os_shim": args.os_shim or None,
        }), flush=True)

        for task in tasks:
            for cmd in task.reset_cmds:
                R.sh(cmd)
            if task.out_file and os.path.exists(task.out_file):
                try:
                    os.remove(task.out_file)
                except OSError:
                    pass
            t0 = time.perf_counter()
            provider = AtspiProvider()
            live = LiveCompositor(
                provider,
                app=task.app_patterns,
                window_title=task.title_patterns,
                native_file_root=TESTDIR,
                allow_destructive=False,
            )
            stdout_fh = None
            if task.kind == "zenity" and task.out_file:
                stdout_fh = open(task.out_file, "w", encoding="utf-8")
            proc = subprocess.Popen(
                list(task.argv),
                env=launch_env,
                stdout=stdout_fh if stdout_fh else subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            deadline = time.time() + 18.0
            while time.time() < deadline:
                time.sleep(0.5)
                try:
                    snap = live.refresh()
                    lines = to_lines(snap).splitlines()
                    if task.kind == "portal":
                        if any(w.label == "Open Document" for w in snap.windows):
                            break
                    elif len(lines) > 2:
                        break
                except Exception:
                    pass
            try:
                res = agent_run(
                    live, task.prompt, model,
                    max_steps=task.max_steps,
                    verify=lambda _s, t=task: bool(t.check({})),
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
                # Allow zenity/portal process a brief moment to flush stdout if OK was pressed.
                if proc.poll() is None:
                    try:
                        proc.wait(timeout=0.5)
                    except Exception:
                        pass
                _kill_proc(proc)
                if stdout_fh is not None:
                    try:
                        stdout_fh.close()
                    except Exception:
                        pass
                time.sleep(0.35)
            dt = time.perf_counter() - t0
            ok = bool(task.check({}))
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
