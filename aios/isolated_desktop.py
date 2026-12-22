"""Isolated headless Wayland + AT-SPI desktop session for LoomOS AI agents.

Separates the desktop the AI operates from the human user's desktop:
- Private HOME / XDG_CONFIG_HOME / XDG_DATA_HOME / XDG_RUNTIME_DIR
  (zero mutation of the user's real dconf/gsettings or desktop files).
  Supports both ``ephemeral`` temp sessions (default, cleaned up on exit)
  and ``persistent`` daemon sessions (``state_dir=~/.local/share/loomos/ai-desktop``)
  that clients can attach to in <50ms via ``IsolatedDesktop.attach(state_dir)``.
- Private session D-Bus daemon (``dbus-daemon --session``).
- Private headless Wayland compositor (``mutter --headless --no-x11
  --virtual-monitor 1280x800``) rendering zero pixels to the human monitor.
- Private AT-SPI accessibility bus + ``at-spi2-registryd`` so ``AtspiProvider``
  sees ONLY applications launched inside the AI desktop (zero contamination
  from human browsers, terminals, or dialogs).
- Optional ``LD_PRELOAD`` of ``libloomos_gtk4_a11y.so`` propagated to both
  launched apps and D-Bus activated services inside the isolated session.
- Optional read-only live preview capture (``capture_preview()``) via
  ``org.gnome.Mutter.ScreenCast`` -> PipeWire -> GStreamer PNG so a human
  overview card or Selvage bar can peek at the AI desktop on demand while
  drawing zero AI windows on the human monitor.

Cross-platform safe: module imports cleanly on Windows/macOS for unit tests;
``start()`` spawns Linux daemons only when actually invoked.
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping, Optional, Sequence

DEFAULT_PERSISTENT_STATE_DIR = "~/.local/share/loomos/ai-desktop"
DEFAULT_SHIM_PATH = "~/.local/lib/libloomos_gtk4_a11y.so"
SESSION_FILENAME = "session.json"
STATUS_FILENAME = "status.json"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _atomic_write_json(path: str | Path, data: dict) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + f".tmp.{os.getpid()}")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, p)


@dataclass
class DesktopConfig:
    width: int = 1280
    height: int = 800
    wayland_display: str = "wayland-loomos"
    shim_path: str = ""
    keep_temp: bool = False
    startup_timeout_s: float = 12.0
    extra_env: dict[str, str] = field(default_factory=dict)
    state_dir: str = ""          # non-empty -> persistent AI desktop directory
    enable_preview: bool = True  # link host pipewire-0 for read-only ScreenCast PNG preview
    session_name: str = "loomos-ai-desktop"


def build_isolated_env(
    base_env: Mapping[str, str],
    *,
    root_dir: str,
    dbus_address: str,
    wayland_display: str = "wayland-loomos",
    shim_path: str = "",
    extra_env: Optional[Mapping[str, str]] = None,
) -> dict[str, str]:
    """Construct a clean environment strictly detached from the human desktop."""
    env = dict(base_env)
    # Strip every display/session pointer that could leak to the human desktop.
    for leak_key in (
        "DISPLAY",
        "WAYLAND_DISPLAY",
        "XAUTHORITY",
        "DBUS_SESSION_BUS_ADDRESS",
        "AT_SPI_BUS_ADDRESS",
        "SESSION_MANAGER",
        "DESKTOP_AUTOSTART_ID",
        "GNOME_SETUP_DISPLAY",
    ):
        env.pop(leak_key, None)

    home = os.path.join(root_dir, "home")
    runtime = os.path.join(root_dir, "runtime")
    env["HOME"] = home
    env["XDG_RUNTIME_DIR"] = runtime
    env["XDG_CONFIG_HOME"] = os.path.join(home, ".config")
    env["XDG_DATA_HOME"] = os.path.join(home, ".local", "share")
    env["XDG_CACHE_HOME"] = os.path.join(home, ".cache")
    env["DBUS_SESSION_BUS_ADDRESS"] = dbus_address
    env["WAYLAND_DISPLAY"] = wayland_display
    env["XDG_CURRENT_DESKTOP"] = "GNOME"
    env["XDG_SESSION_TYPE"] = "wayland"
    env["GDK_BACKEND"] = "wayland"
    env["GTK_A11Y"] = "atspi"
    env["NO_AT_BRIDGE"] = "0"
    env.setdefault("LANG", "ja_JP.UTF-8")

    if shim_path:
        prev = env.get("LD_PRELOAD", "")
        env["LD_PRELOAD"] = f"{shim_path}:{prev}" if prev else shim_path

    if extra_env:
        env.update(extra_env)
    return env


def read_session_metadata(state_dir: str | Path) -> Optional[dict]:
    """Read session.json from a persistent AI desktop state directory."""
    p = Path(os.path.expanduser(str(state_dir))) / SESSION_FILENAME
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def session_is_healthy(meta: Optional[dict]) -> bool:
    """Return True if session.json points to live mutter + dbus daemons & socket."""
    if not isinstance(meta, dict):
        return False
    mutter_pid = int(meta.get("mutter_pid") or 0)
    dbus_pid = int(meta.get("dbus_pid") or 0)
    wsock = str(meta.get("wayland_socket") or "")
    if not (mutter_pid and dbus_pid and wsock):
        return False
    return _pid_alive(mutter_pid) and _pid_alive(dbus_pid) and os.path.exists(wsock)


_PREVIEW_CAPTURE_SCRIPT = r'''
import os, subprocess, sys
import gi
gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
from gi.repository import Gio, GLib

out_path = sys.argv[1]
timeout_ms = int(float(sys.argv[2]) * 1000)

bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
res = bus.call_sync(
    "org.gnome.Mutter.ScreenCast",
    "/org/gnome/Mutter/ScreenCast",
    "org.gnome.Mutter.ScreenCast",
    "CreateSession",
    GLib.Variant("(a{sv})", ({},)),
    GLib.VariantType("(o)"),
    Gio.DBusCallFlags.NONE, 5000, None,
)
sess_path = res.unpack()[0]
try:
    res2 = bus.call_sync(
        "org.gnome.Mutter.ScreenCast",
        sess_path,
        "org.gnome.Mutter.ScreenCast.Session",
        "RecordMonitor",
        GLib.Variant("(sa{sv})", ("Meta-0", {"cursor-mode": GLib.Variant("u", 0)})),
        GLib.VariantType("(o)"),
        Gio.DBusCallFlags.NONE, 5000, None,
    )
    stream_path = res2.unpack()[0]
    node_ids = []
    loop = GLib.MainLoop()

    def _on_sig(_conn, _sender, _path, _iface, _sig, params):
        node_ids.append(params.unpack()[0])
        loop.quit()

    sub_id = bus.signal_subscribe(
        "org.gnome.Mutter.ScreenCast",
        "org.gnome.Mutter.ScreenCast.Stream",
        "PipeWireStreamAdded",
        stream_path,
        None,
        Gio.DBusSignalFlags.NONE,
        _on_sig,
    )
    try:
        bus.call_sync(
            "org.gnome.Mutter.ScreenCast",
            sess_path,
            "org.gnome.Mutter.ScreenCast.Session",
            "Start",
            None, None, Gio.DBusCallFlags.NONE, 5000, None,
        )
        GLib.timeout_add(min(timeout_ms, 5000), loop.quit)
        loop.run()
    finally:
        bus.signal_unsubscribe(sub_id)

    if not node_ids:
        sys.stderr.write("PipeWireStreamAdded did not arrive\n")
        sys.exit(2)

    nid = node_ids[0]
    cmd = [
        "gst-launch-1.0", "-q",
        "pipewiresrc", f"path={nid}", "num-buffers=1", "do-timestamp=true",
        "!", "videoconvert",
        "!", "pngenc",
        "!", "filesink", f"location={out_path}",
    ]
    cp = subprocess.run(cmd, capture_output=True, text=True, timeout=max(5, int(timeout_ms / 1000)))
    if cp.returncode != 0 or not os.path.exists(out_path):
        sys.stderr.write(f"gst-launch failed rc={cp.returncode}: {cp.stderr[-400:]}\n")
        sys.exit(3)
finally:
    try:
        bus.call_sync(
            "org.gnome.Mutter.ScreenCast",
            sess_path,
            "org.gnome.Mutter.ScreenCast.Session",
            "Stop",
            None, None, Gio.DBusCallFlags.NONE, 3000, None,
        )
    except Exception:
        pass
'''


class IsolatedDesktop:
    """Context manager managing a private headless Wayland + AT-SPI AI desktop.

    Supports two lifecycles:
    1. **Owned session** (``IsolatedDesktop(config).start()``): spawns private
       D-Bus, ``mutter --headless``, AT-SPI bus, and ``at-spi2-registryd``.
       When ``config.state_dir`` is set, preserves state across runs.
    2. **Attached client** (``IsolatedDesktop.attach(state_dir)``): connects in
       <50ms to an already-running persistent AI desktop daemon; ``close()``
       stops only apps launched by this client and leaves the daemon alive.
    """

    def __init__(self, config: Optional[DesktopConfig] = None):
        self.config = config or DesktopConfig()
        self.root_dir: Optional[str] = None
        self.dbus_address: str = ""
        self.a11y_address: str = ""
        self.env: dict[str, str] = {}
        self.preview_available: bool = False
        self.started_at: str = ""
        self._daemons: list[subprocess.Popen] = []
        self._daemon_pids: dict[str, int] = {}
        self._apps: list[subprocess.Popen] = []
        self._started: bool = False
        self._attached: bool = False
        self._persistent: bool = bool(self.config.state_dir)
        self._saved_environ: Optional[dict[str, str]] = None

    @classmethod
    def attach(cls, state_dir: str | Path = DEFAULT_PERSISTENT_STATE_DIR) -> "IsolatedDesktop":
        """Attach as a lightweight client to an already-running persistent AI desktop."""
        root = os.path.expanduser(str(state_dir))
        meta = read_session_metadata(root)
        if not session_is_healthy(meta):
            raise RuntimeError(
                f"Persistent AI desktop at {root!r} is not running or unhealthy "
                f"(run `python3 -m aios.ai_desktop_daemon start`)."
            )
        assert meta is not None
        cfg = DesktopConfig(
            width=int(meta.get("width", 1280)),
            height=int(meta.get("height", 800)),
            wayland_display=str(meta.get("wayland_display", "wayland-loomos")),
            shim_path=str(meta.get("shim_path", "")),
            keep_temp=True,
            state_dir=root,
            enable_preview=bool(meta.get("preview_available", False)),
            session_name=str(meta.get("session_name", "loomos-ai-desktop")),
        )
        desk = cls(cfg)
        desk.root_dir = root
        desk.dbus_address = str(meta["dbus_address"])
        desk.a11y_address = str(meta.get("a11y_address", ""))
        desk.preview_available = bool(meta.get("preview_available", False))
        desk.started_at = str(meta.get("started_at", ""))
        desk._daemon_pids = {
            "daemon": int(meta.get("daemon_pid") or 0),
            "dbus": int(meta.get("dbus_pid") or 0),
            "mutter": int(meta.get("mutter_pid") or 0),
            "atspi_bus": int(meta.get("atspi_bus_pid") or 0),
            "registryd": int(meta.get("registryd_pid") or 0),
        }
        shim = os.path.expanduser(cfg.shim_path) if cfg.shim_path else ""
        if shim and not os.path.exists(shim):
            shim = ""
        desk.env = build_isolated_env(
            os.environ,
            root_dir=root,
            dbus_address=desk.dbus_address,
            wayland_display=cfg.wayland_display,
            shim_path=shim,
        )
        desk._started = True
        desk._attached = True
        desk._persistent = True
        return desk

    def start(self) -> "IsolatedDesktop":
        if self._started:
            return self
        if self.config.state_dir:
            root = os.path.expanduser(self.config.state_dir)
            os.makedirs(root, exist_ok=True)
            self._persistent = True
            self.config.keep_temp = True
            # Refuse to clobber an already-running healthy daemon on the same state_dir.
            existing = read_session_metadata(root)
            if session_is_healthy(existing):
                raise RuntimeError(
                    f"AI desktop already running at {root!r} (mutter_pid={existing.get('mutter_pid')}); "
                    f"use IsolatedDesktop.attach({root!r}) instead."
                )
        else:
            root = tempfile.mkdtemp(prefix="loomos-ai-desktop-")
        self.root_dir = root
        home = os.path.join(root, "home")
        runtime = os.path.join(root, "runtime")
        for d in (
            runtime,
            os.path.join(home, ".config"),
            os.path.join(home, ".local", "share"),
            os.path.join(home, ".cache"),
        ):
            os.makedirs(d, exist_ok=True)
        os.chmod(runtime, 0o700)

        # Clean stale Wayland sockets from any previous crashed persistent run.
        for stale in (
            self.config.wayland_display,
            f"{self.config.wayland_display}.lock",
        ):
            sp = os.path.join(runtime, stale)
            if os.path.lexists(sp):
                try:
                    os.unlink(sp)
                except OSError:
                    pass

        # Optional read-only PipeWire transport link for on-demand ScreenCast PNG preview
        # (does NOT touch human display, human D-Bus, or human dconf!).
        self.preview_available = False
        if self.config.enable_preview and hasattr(os, "getuid"):
            host_pw = f"/run/user/{os.getuid()}/pipewire-0"
            iso_pw = os.path.join(runtime, "pipewire-0")
            if os.path.exists(host_pw):
                try:
                    if os.path.lexists(iso_pw):
                        os.unlink(iso_pw)
                    os.symlink(host_pw, iso_pw)
                    self.preview_available = True
                except OSError:
                    self.preview_available = False

        try:
            # 1. Private D-Bus session daemon (must inherit isolated HOME /
            # XDG_* so D-Bus activated services like ca.desrt.dconf NEVER read
            # or mutate the human user's ~/.config/dconf/user!).
            dbus_env = build_isolated_env(
                os.environ,
                root_dir=root,
                dbus_address="",
                wayland_display=self.config.wayland_display,
                shim_path="",
                extra_env=self.config.extra_env,
            )
            dbus_env.pop("DBUS_SESSION_BUS_ADDRESS", None)
            r_fd, w_fd = os.pipe()
            dbus_proc = subprocess.Popen(
                ["dbus-daemon", "--session", "--nofork", f"--print-address={w_fd}"],
                env=dbus_env,
                pass_fds=(w_fd,),
                stdout=subprocess.DEVNULL,
                stderr=open(os.path.join(root, "dbus.log"), "w", encoding="utf-8"),
            )
            os.close(w_fd)
            self._daemons.append(dbus_proc)
            self._daemon_pids["dbus"] = dbus_proc.pid
            deadline = time.monotonic() + self.config.startup_timeout_s
            with os.fdopen(r_fd, "rb") as rf:
                addr_bytes = rf.readline()
            self.dbus_address = addr_bytes.decode("utf-8", errors="replace").strip()
            if not self.dbus_address:
                raise RuntimeError("isolated dbus-daemon failed to print address")

            shim = os.path.expanduser(self.config.shim_path) if self.config.shim_path else ""
            if shim and not os.path.exists(shim):
                shim = ""

            self.env = build_isolated_env(
                os.environ,
                root_dir=root,
                dbus_address=self.dbus_address,
                wayland_display=self.config.wayland_display,
                shim_path=shim,
                extra_env=self.config.extra_env,
            )

            # Daemons themselves do NOT need LD_PRELOAD (only GUI apps do).
            daemon_env = dict(self.env)
            daemon_env.pop("LD_PRELOAD", None)

            # 2. Private headless Mutter Wayland compositor
            mutter_cmd = [
                "mutter",
                "--headless",
                "--no-x11",
                "--virtual-monitor",
                f"{self.config.width}x{self.config.height}",
                "--wayland-display",
                self.config.wayland_display,
            ]
            mutter_proc = subprocess.Popen(
                mutter_cmd,
                env=daemon_env,
                stdout=subprocess.DEVNULL,
                stderr=open(os.path.join(root, "mutter.log"), "w", encoding="utf-8"),
            )
            self._daemons.append(mutter_proc)
            self._daemon_pids["mutter"] = mutter_proc.pid

            wsock = os.path.join(runtime, self.config.wayland_display)
            while time.monotonic() < deadline:
                if os.path.exists(wsock):
                    break
                if mutter_proc.poll() is not None:
                    raise RuntimeError(f"headless mutter exited early ({mutter_proc.returncode})")
                time.sleep(0.1)
            if not os.path.exists(wsock):
                raise RuntimeError(f"headless mutter socket not ready: {wsock}")

            # 3. Propagate isolated Wayland/A11y env into the private D-Bus activation env
            act_vars = [
                "WAYLAND_DISPLAY",
                "XDG_RUNTIME_DIR",
                "XDG_CURRENT_DESKTOP",
                "XDG_SESSION_TYPE",
                "GDK_BACKEND",
                "GTK_A11Y",
                "NO_AT_BRIDGE",
            ]
            if shim:
                act_vars.append("LD_PRELOAD")
            subprocess.run(
                ["dbus-update-activation-environment", *act_vars],
                env=self.env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
            )

            # 4. Private AT-SPI bus launcher + registryd
            bus_launcher = subprocess.Popen(
                ["/usr/libexec/at-spi-bus-launcher", "--launch-immediately"],
                env=daemon_env,
                stdout=subprocess.DEVNULL,
                stderr=open(os.path.join(root, "atspi_bus.log"), "w", encoding="utf-8"),
            )
            self._daemons.append(bus_launcher)
            self._daemon_pids["atspi_bus"] = bus_launcher.pid

            while time.monotonic() < deadline:
                cp = subprocess.run(
                    [
                        "gdbus", "call", "--session",
                        "--dest", "org.a11y.Bus",
                        "--object-path", "/org/a11y/bus",
                        "--method", "org.a11y.Bus.GetAddress",
                    ],
                    env=daemon_env,
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
                if cp.returncode == 0 and "unix:" in cp.stdout:
                    self.a11y_address = cp.stdout.strip().strip("(),'\"")
                    break
                time.sleep(0.15)
            if not self.a11y_address:
                raise RuntimeError("isolated AT-SPI bus failed to publish address")

            reg_proc = subprocess.Popen(
                ["/usr/libexec/at-spi2-registryd"],
                env=daemon_env,
                stdout=subprocess.DEVNULL,
                stderr=open(os.path.join(root, "registryd.log"), "w", encoding="utf-8"),
            )
            self._daemons.append(reg_proc)
            self._daemon_pids["registryd"] = reg_proc.pid
            time.sleep(0.3)

            # 5. Enable accessibility inside isolated dconf + org.a11y.Status
            subprocess.run(
                ["gsettings", "set", "org.gnome.desktop.interface",
                 "toolkit-accessibility", "true"],
                env=daemon_env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
            )
            subprocess.run(
                [
                    "gdbus", "call", "--session",
                    "--dest", "org.a11y.Bus",
                    "--object-path", "/org/a11y/bus",
                    "--method", "org.freedesktop.DBus.Properties.Set",
                    "org.a11y.Status", "IsEnabled", "<true>",
                ],
                env=daemon_env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
            )
            self.started_at = _utc_now()
            self._daemon_pids["daemon"] = os.getpid()
            self._started = True
            self._write_session_metadata(shim)
            self.set_task_status("idle", "ready", "AI desktop ready (human desktop isolated)")
            return self
        except Exception:
            self.close()
            raise

    def _write_session_metadata(self, shim_path: str) -> None:
        if not self.root_dir:
            return
        meta = {
            "session_name": self.config.session_name,
            "persistent": self._persistent,
            "human_isolated": True,
            "started_at": self.started_at,
            "root_dir": self.root_dir,
            "wayland_display": self.config.wayland_display,
            "wayland_socket": os.path.join(self.root_dir, "runtime", self.config.wayland_display),
            "dbus_address": self.dbus_address,
            "a11y_address": self.a11y_address,
            "width": self.config.width,
            "height": self.config.height,
            "shim_path": shim_path,
            "preview_available": self.preview_available,
            "daemon_pid": self._daemon_pids.get("daemon", os.getpid()),
            "dbus_pid": self._daemon_pids.get("dbus", 0),
            "mutter_pid": self._daemon_pids.get("mutter", 0),
            "atspi_bus_pid": self._daemon_pids.get("atspi_bus", 0),
            "registryd_pid": self._daemon_pids.get("registryd", 0),
        }
        _atomic_write_json(os.path.join(self.root_dir, SESSION_FILENAME), meta)

    def set_task_status(
        self,
        task_id: str,
        state: str,
        summary: str = "",
        *,
        active_app: str = "",
        preview_path: str = "",
    ) -> dict:
        """Atomically publish lightweight status for Selvage bar / Overview cards."""
        payload = {
            "updated_at": _utc_now(),
            "session_name": self.config.session_name,
            "human_isolated": True,
            "task_id": task_id,
            "state": state,
            "summary": summary[:240],
            "active_app": active_app,
            "preview_path": preview_path,
        }
        if self.root_dir:
            _atomic_write_json(os.path.join(self.root_dir, STATUS_FILENAME), payload)
        return payload

    def read_task_status(self) -> Optional[dict]:
        if not self.root_dir:
            return None
        p = Path(self.root_dir) / STATUS_FILENAME
        if not p.exists():
            return None
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return None

    def health_check(self) -> dict:
        """Verify all core isolated desktop daemons are alive."""
        alive = {
            name: _pid_alive(pid)
            for name, pid in self._daemon_pids.items()
            if name != "daemon" and pid > 0
        }
        wsock = (
            os.path.join(self.root_dir, "runtime", self.config.wayland_display)
            if self.root_dir else ""
        )
        sock_ok = bool(wsock and os.path.exists(wsock))
        healthy = bool(
            self._started
            and sock_ok
            and alive.get("dbus", False)
            and alive.get("mutter", False)
        )
        return {
            "healthy": healthy,
            "started": self._started,
            "attached": self._attached,
            "persistent": self._persistent,
            "human_isolated": True,
            "root_dir": self.root_dir,
            "wayland_display": self.config.wayland_display,
            "wayland_socket_ok": sock_ok,
            "preview_available": self.preview_available,
            "daemons_alive": alive,
            "client_apps_running": sum(1 for p in self._apps if p.poll() is None),
            "task_status": self.read_task_status(),
        }

    def capture_preview(
        self,
        dest_png: str | Path,
        *,
        max_width: Optional[int] = None,
        timeout: float = 12.0,
    ) -> dict:
        """Capture a read-only PNG frame of the hidden AI virtual monitor.

        Uses ``org.gnome.Mutter.ScreenCast`` -> PipeWire -> ``gst-launch-1.0``.
        Never renders any window onto the human display.
        """
        t0 = time.perf_counter()
        if not self._started:
            return {"ok": False, "error": "IsolatedDesktop is not started"}
        if not self.preview_available:
            return {"ok": False, "error": "PipeWire preview transport unavailable"}
        dest = Path(dest_png).resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
        cp = self.run_cmd(
            [sys.executable, "-c", _PREVIEW_CAPTURE_SCRIPT, str(dest), str(timeout)],
            timeout=timeout + 3.0,
            with_shim=False,
        )
        if cp.returncode != 0 or not dest.exists():
            return {
                "ok": False,
                "error": (cp.stderr or cp.stdout or f"capture rc={cp.returncode}").strip()[:400],
                "wall_s": round(time.perf_counter() - t0, 3),
            }
        width, height = self.config.width, self.config.height
        try:
            from PIL import Image
            with Image.open(dest) as im:
                width, height = im.size
                if max_width and width > max_width:
                    new_h = max(1, int(round(height * (max_width / float(width)))))
                    resized = im.resize((max_width, new_h), Image.Resampling.LANCZOS)
                    resized.save(dest, format="PNG")
                    width, height = resized.size
        except Exception:
            pass
        return {
            "ok": True,
            "path": str(dest),
            "width": width,
            "height": height,
            "bytes": dest.stat().st_size,
            "wall_s": round(time.perf_counter() - t0, 3),
        }

    def bind_current_process(self) -> None:
        """Point the current Python process's D-Bus/Wayland env at this desktop.

        Must be called BEFORE ``Atspi.get_desktop(0)`` is invoked so libatspi
        connects to the isolated AT-SPI bus rather than the human session.
        Does NOT set LD_PRELOAD on the current process.  Original environment
        variables are saved and automatically restored on ``close()``.
        """
        if not self._started:
            raise RuntimeError("IsolatedDesktop is not started")
        if self._saved_environ is None:
            self._saved_environ = dict(os.environ)
        for k in ("DISPLAY", "XAUTHORITY", "AT_SPI_BUS_ADDRESS",
                  "SESSION_MANAGER", "GNOME_SETUP_DISPLAY"):
            os.environ.pop(k, None)
        for k, v in self.env.items():
            if k != "LD_PRELOAD":
                os.environ[k] = v

    def unbind_current_process(self) -> None:
        """Restore the process environment saved before ``bind_current_process()``."""
        if self._saved_environ is not None:
            saved = self._saved_environ
            self._saved_environ = None
            os.environ.clear()
            os.environ.update(saved)

    def launch(
        self,
        argv: Sequence[str],
        *,
        cwd: Optional[str] = None,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        extra_env: Optional[Mapping[str, str]] = None,
    ) -> subprocess.Popen:
        """Launch a GUI application strictly inside this isolated AI desktop."""
        if not self._started:
            raise RuntimeError("IsolatedDesktop is not started")
        env = dict(self.env)
        if extra_env:
            env.update(extra_env)
        proc = subprocess.Popen(
            list(argv),
            cwd=cwd,
            env=env,
            stdout=stdout,
            stderr=stderr,
        )
        self._apps.append(proc)
        return proc

    def run_cmd(
        self,
        argv: Sequence[str],
        *,
        cwd: Optional[str] = None,
        timeout: float = 15.0,
        with_shim: bool = False,
    ) -> subprocess.CompletedProcess:
        """Run a short CLI command (e.g. gsettings) inside the isolated session."""
        if not self._started:
            raise RuntimeError("IsolatedDesktop is not started")
        env = dict(self.env)
        if not with_shim:
            env.pop("LD_PRELOAD", None)
        return subprocess.run(
            list(argv),
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )

    def stop_apps(self) -> None:
        for proc in reversed(self._apps):
            _terminate_proc(proc)
        self._apps.clear()

    def close(self) -> None:
        self.stop_apps()
        self.unbind_current_process()
        if self._attached:
            # Attached clients never tear down the persistent daemon!
            self._started = False
            return
        if self.root_dir:
            sess_file = os.path.join(self.root_dir, SESSION_FILENAME)
            if os.path.exists(sess_file):
                try:
                    os.unlink(sess_file)
                except OSError:
                    pass
        for proc in reversed(self._daemons):
            _terminate_proc(proc)
        self._daemons.clear()
        self._daemon_pids.clear()
        self._started = False
        if self.root_dir and not self.config.keep_temp and not self._persistent:
            shutil.rmtree(self.root_dir, ignore_errors=True)
            self.root_dir = None

    def __enter__(self) -> "IsolatedDesktop":
        if not self._started:
            return self.start()
        return self

    def __exit__(self, *_exc) -> None:
        self.close()


def _terminate_proc(proc: subprocess.Popen) -> None:
    try:
        if proc.poll() is None:
            proc.send_signal(signal.SIGTERM)
            try:
                proc.wait(timeout=3.0)
            except Exception:
                proc.kill()
                proc.wait(timeout=2.0)
    except Exception:
        pass
