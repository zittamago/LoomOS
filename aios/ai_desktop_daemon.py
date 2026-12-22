"""Persistent Separated AI Desktop Daemon & CLI for LoomOS.

Runs LoomOS's isolated headless Wayland + D-Bus + AT-SPI desktop as a persistent
background service (optionally via ``systemd --user``) completely detached from
the human user's desktop:

    python3 -m aios.ai_desktop_daemon start          # start background daemon
    python3 -m aios.ai_desktop_daemon status         # JSON health + task status
    python3 -m aios.ai_desktop_daemon snapshot       # live AT-SPI line-DSL tree
    python3 -m aios.ai_desktop_daemon preview --out /tmp/ai.png --max-width 640
    python3 -m aios.ai_desktop_daemon launch -- zenity --info --text="Hello AI"
    python3 -m aios.ai_desktop_daemon stop           # clean SIGTERM shutdown
    python3 -m aios.ai_desktop_daemon install-systemd [--enable]
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

from .isolated_desktop import (
    DEFAULT_PERSISTENT_STATE_DIR,
    DEFAULT_SHIM_PATH,
    DesktopConfig,
    IsolatedDesktop,
    _pid_alive,
    read_session_metadata,
    session_is_healthy,
)


def render_systemd_user_unit(
    *,
    python_bin: str = sys.executable,
    repo_dir: str = "",
    state_dir: str = DEFAULT_PERSISTENT_STATE_DIR,
    shim_path: str = DEFAULT_SHIM_PATH,
    width: int = 1280,
    height: int = 800,
) -> str:
    """Render a clean systemd --user unit file for the persistent AI desktop."""
    workdir = os.path.expanduser(repo_dir) if repo_dir else str(Path(__file__).resolve().parent.parent)
    sdir = os.path.expanduser(state_dir)
    shim = os.path.expanduser(shim_path)
    return (
        "[Unit]\n"
        "Description=LoomOS Isolated Headless AI Desktop (Wayland + AT-SPI)\n"
        "After=graphical-session.target\n"
        "\n"
        "[Service]\n"
        "Type=simple\n"
        f"WorkingDirectory={workdir}\n"
        f"ExecStart={python_bin} -u -m aios.ai_desktop_daemon "
        f"--state-dir {sdir} --shim {shim} --width {width} --height {height} run\n"
        "Restart=on-failure\n"
        "RestartSec=2\n"
        "KillSignal=SIGTERM\n"
        "TimeoutStopSec=10\n"
        "\n"
        "[Install]\n"
        "WantedBy=default.target\n"
    )


def run_foreground_daemon(
    *,
    state_dir: str = DEFAULT_PERSISTENT_STATE_DIR,
    shim_path: str = DEFAULT_SHIM_PATH,
    width: int = 1280,
    height: int = 800,
    wayland_display: str = "wayland-loomos",
) -> int:
    """Run the persistent AI desktop in the foreground until SIGTERM/SIGINT."""
    cfg = DesktopConfig(
        width=width,
        height=height,
        wayland_display=wayland_display,
        shim_path=os.path.expanduser(shim_path),
        state_dir=os.path.expanduser(state_dir),
        enable_preview=True,
    )
    stop_flag = {"stop": False}

    def _handle_sig(_signum, _frame):
        stop_flag["stop"] = True

    signal.signal(signal.SIGTERM, _handle_sig)
    signal.signal(signal.SIGINT, _handle_sig)

    desk = IsolatedDesktop(cfg)
    desk.start()
    try:
        while not stop_flag["stop"]:
            health = desk.health_check()
            if not health["healthy"]:
                sys.stderr.write(f"[loomos-ai-desktop] daemon unhealthy: {health}\n")
                sys.stderr.flush()
                return 2
            time.sleep(1.0)
    finally:
        desk.set_task_status("idle", "stopped", "AI desktop stopped cleanly")
        desk.close()
    return 0


def start_background_daemon(
    *,
    state_dir: str = DEFAULT_PERSISTENT_STATE_DIR,
    shim_path: str = DEFAULT_SHIM_PATH,
    width: int = 1280,
    height: int = 800,
    wayland_display: str = "wayland-loomos",
    timeout_s: float = 15.0,
) -> dict:
    """Spawn a detached persistent AI desktop daemon and wait until healthy."""
    sdir = os.path.expanduser(state_dir)
    meta = read_session_metadata(sdir)
    if session_is_healthy(meta):
        return {"ok": True, "already_running": True, "session": meta}

    os.makedirs(sdir, exist_ok=True)
    log_path = os.path.join(sdir, "daemon.log")
    cmd = [
        sys.executable, "-u", "-m", "aios.ai_desktop_daemon",
        "--state-dir", sdir,
        "--shim", os.path.expanduser(shim_path),
        "--width", str(width),
        "--height", str(height),
        "--wayland-display", wayland_display,
        "run",
    ]
    repo_root = str(Path(__file__).resolve().parent.parent)
    env = dict(os.environ)
    prev_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{repo_root}:{prev_pp}" if prev_pp else repo_root

    with open(log_path, "w", encoding="utf-8") as lf:
        proc = subprocess.Popen(
            cmd,
            cwd=repo_root,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=lf,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )

    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        meta = read_session_metadata(sdir)
        if session_is_healthy(meta):
            return {"ok": True, "already_running": False, "pid": proc.pid, "session": meta}
        if proc.poll() is not None:
            tail = Path(log_path).read_text(encoding="utf-8", errors="replace")[-1000:]
            return {"ok": False, "error": f"daemon exited ({proc.returncode}): {tail}"}
        time.sleep(0.2)
    return {"ok": False, "error": f"daemon startup timeout after {timeout_s}s; see {log_path}"}


def stop_background_daemon(
    *,
    state_dir: str = DEFAULT_PERSISTENT_STATE_DIR,
    timeout_s: float = 10.0,
) -> dict:
    """Cleanly stop the persistent AI desktop daemon via SIGTERM."""
    sdir = os.path.expanduser(state_dir)
    meta = read_session_metadata(sdir)
    if not meta:
        return {"ok": True, "was_running": False}
    dpid = int(meta.get("daemon_pid") or 0)
    if dpid and _pid_alive(dpid):
        try:
            os.kill(dpid, signal.SIGTERM)
        except OSError:
            pass
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline and _pid_alive(dpid):
            time.sleep(0.15)
        if _pid_alive(dpid):
            try:
                os.kill(dpid, signal.SIGKILL)
            except OSError:
                pass
    # Also ensure child daemons are not orphaned if daemon crashed before SIGTERM.
    for key in ("registryd_pid", "atspi_bus_pid", "mutter_pid", "dbus_pid"):
        pid = int(meta.get(key) or 0)
        if pid and _pid_alive(pid):
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
    sess_file = Path(sdir) / "session.json"
    if sess_file.exists():
        try:
            sess_file.unlink()
        except OSError:
            pass
    return {"ok": True, "was_running": True, "stopped_pid": dpid}


def get_daemon_status(state_dir: str = DEFAULT_PERSISTENT_STATE_DIR) -> dict:
    sdir = os.path.expanduser(state_dir)
    meta = read_session_metadata(sdir)
    if not session_is_healthy(meta):
        return {
            "running": False,
            "state_dir": sdir,
            "human_isolated": True,
            "session": meta,
        }
    desk = IsolatedDesktop.attach(sdir)
    return {
        "running": True,
        "state_dir": sdir,
        "health": desk.health_check(),
        "session": meta,
    }


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="LoomOS Separated AI Desktop Daemon")
    ap.add_argument("--state-dir", default=DEFAULT_PERSISTENT_STATE_DIR)
    ap.add_argument("--shim", default=DEFAULT_SHIM_PATH)
    ap.add_argument("--width", type=int, default=1280)
    ap.add_argument("--height", type=int, default=800)
    ap.add_argument("--wayland-display", default="wayland-loomos")

    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("run", help="Run AI desktop daemon in foreground (for systemd)")
    sub.add_parser("start", help="Start detached background AI desktop daemon")
    sub.add_parser("stop", help="Stop running AI desktop daemon cleanly")
    sub.add_parser("status", help="Show JSON health and task status")
    sub.add_parser("snapshot", help="Print current line-DSL AT-SPI snapshot of AI desktop")

    p_prev = sub.add_parser("preview", help="Capture live read-only PNG of AI desktop")
    p_prev.add_argument("--out", required=True, help="Output PNG path")
    p_prev.add_argument("--max-width", type=int, default=None)

    p_launch = sub.add_parser("launch", help="Launch a GUI command inside the AI desktop")
    p_launch.add_argument("app_cmd", nargs=argparse.REMAINDER)

    p_sys = sub.add_parser("install-systemd", help="Write systemd --user service unit")
    p_sys.add_argument("--enable", action="store_true", help="Also run systemctl --user enable")

    args = ap.parse_args(argv)

    if args.cmd == "run":
        return run_foreground_daemon(
            state_dir=args.state_dir,
            shim_path=args.shim,
            width=args.width,
            height=args.height,
            wayland_display=args.wayland_display,
        )
    if args.cmd == "start":
        res = start_background_daemon(
            state_dir=args.state_dir,
            shim_path=args.shim,
            width=args.width,
            height=args.height,
            wayland_display=args.wayland_display,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res.get("ok") else 1
    if args.cmd == "stop":
        res = stop_background_daemon(state_dir=args.state_dir)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0
    if args.cmd == "status":
        res = get_daemon_status(state_dir=args.state_dir)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res.get("running") else 1
    if args.cmd == "snapshot":
        desk = IsolatedDesktop.attach(args.state_dir)
        desk.bind_current_process()
        from .live import AtspiProvider, LiveCompositor
        from .serialize import to_lines
        live = LiveCompositor(AtspiProvider(), allow_destructive=False)
        print(to_lines(live.refresh()))
        return 0
    if args.cmd == "preview":
        desk = IsolatedDesktop.attach(args.state_dir)
        res = desk.capture_preview(args.out, max_width=args.max_width)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res.get("ok") else 1
    if args.cmd == "launch":
        cmd = list(args.app_cmd)
        if cmd and cmd[0] == "--":
            cmd = cmd[1:]
        if not cmd:
            sys.stderr.write("launch requires a command after --\n")
            return 2
        desk = IsolatedDesktop.attach(args.state_dir)
        proc = desk.launch(cmd)
        print(json.dumps({"ok": True, "pid": proc.pid, "cmd": cmd}))
        return 0
    if args.cmd == "install-systemd":
        unit_dir = Path(os.path.expanduser("~/.config/systemd/user"))
        unit_dir.mkdir(parents=True, exist_ok=True)
        unit_path = unit_dir / "loomos-ai-desktop.service"
        unit_txt = render_systemd_user_unit(
            state_dir=args.state_dir,
            shim_path=args.shim,
            width=args.width,
            height=args.height,
        )
        unit_path.write_text(unit_txt, encoding="utf-8")
        enabled = False
        if args.enable:
            subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)
            cp = subprocess.run(["systemctl", "--user", "enable", "loomos-ai-desktop.service"], check=False)
            enabled = (cp.returncode == 0)
        print(json.dumps({"ok": True, "unit_path": str(unit_path), "enabled": enabled}, indent=2))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
