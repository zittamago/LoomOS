"""Unit tests for IsolatedDesktop, persistent daemon metadata, and preview helpers."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from aios.ai_desktop_daemon import get_daemon_status, render_systemd_user_unit
from aios.isolated_desktop import (
    DesktopConfig,
    IsolatedDesktop,
    SESSION_FILENAME,
    build_isolated_env,
    read_session_metadata,
    session_is_healthy,
)


class TestIsolatedDesktopEnv(unittest.TestCase):
    def test_strips_human_desktop_pointers_and_sets_isolated_paths(self):
        host_env = {
            "PATH": "/usr/bin",
            "HOME": "/home/human",
            "DISPLAY": ":0",
            "WAYLAND_DISPLAY": "wayland-0",
            "XAUTHORITY": "/run/user/1000/.mutter-Xwaylandauth.ABC",
            "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus",
            "AT_SPI_BUS_ADDRESS": "unix:path=/run/user/1000/at-spi/bus",
            "XDG_RUNTIME_DIR": "/run/user/1000",
            "SESSION_MANAGER": "local/host:@/tmp/.ICE-unix/1234",
            "GNOME_SETUP_DISPLAY": ":1",
        }
        iso = build_isolated_env(
            host_env,
            root_dir="/tmp/loomos-iso-test",
            dbus_address="unix:path=/tmp/loomos-iso-test/dbus.sock",
            wayland_display="wayland-loomos",
            shim_path="/home/akua/.local/lib/libloomos_gtk4_a11y.so",
        )
        for leak in ("DISPLAY", "XAUTHORITY", "AT_SPI_BUS_ADDRESS",
                     "SESSION_MANAGER", "GNOME_SETUP_DISPLAY"):
            self.assertNotIn(leak, iso)
        self.assertEqual(iso["HOME"], os.path.join("/tmp/loomos-iso-test", "home"))
        self.assertEqual(iso["XDG_RUNTIME_DIR"], os.path.join("/tmp/loomos-iso-test", "runtime"))
        self.assertEqual(iso["WAYLAND_DISPLAY"], "wayland-loomos")
        self.assertEqual(iso["DBUS_SESSION_BUS_ADDRESS"], "unix:path=/tmp/loomos-iso-test/dbus.sock")
        self.assertEqual(iso["GDK_BACKEND"], "wayland")
        self.assertEqual(iso["GTK_A11Y"], "atspi")
        self.assertEqual(iso["NO_AT_BRIDGE"], "0")
        self.assertIn("libloomos_gtk4_a11y.so", iso["LD_PRELOAD"])

    def test_config_defaults(self):
        cfg = DesktopConfig()
        self.assertEqual((cfg.width, cfg.height), (1280, 800))
        self.assertEqual(cfg.wayland_display, "wayland-loomos")
        self.assertFalse(cfg.keep_temp)
        self.assertEqual(cfg.state_dir, "")
        self.assertTrue(cfg.enable_preview)

    def test_session_metadata_and_stale_health_detection(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertIsNone(read_session_metadata(td))
            self.assertFalse(session_is_healthy(None))
            stale = {
                "mutter_pid": 99999999,
                "dbus_pid": 99999998,
                "wayland_socket": os.path.join(td, "runtime", "wayland-loomos"),
                "dbus_address": "unix:path=/tmp/fake",
            }
            (Path(td) / SESSION_FILENAME).write_text(json.dumps(stale), encoding="utf-8")
            loaded = read_session_metadata(td)
            self.assertEqual(loaded["mutter_pid"], 99999999)
            self.assertFalse(session_is_healthy(loaded))
            st = get_daemon_status(td)
            self.assertFalse(st["running"])
            self.assertTrue(st["human_isolated"])

    def test_task_status_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            desk = IsolatedDesktop(DesktopConfig(state_dir=td))
            desk.root_dir = td
            pub = desk.set_task_status("u5", "running", "Operating LoomLedger", active_app="LoomLedger")
            self.assertEqual(pub["task_id"], "u5")
            self.assertTrue(pub["human_isolated"])
            read_back = desk.read_task_status()
            self.assertEqual(read_back["state"], "running")
            self.assertEqual(read_back["active_app"], "LoomLedger")

    def test_render_systemd_user_unit(self):
        unit = render_systemd_user_unit(
            python_bin="/usr/bin/python3",
            repo_dir="/home/akua/aios-3b-v1/aios",
            state_dir="/home/akua/.local/share/loomos/ai-desktop",
            shim_path="/home/akua/.local/lib/libloomos_gtk4_a11y.so",
        )
        self.assertIn("aios.ai_desktop_daemon", unit)
        self.assertIn("--width 1280 --height 800 run", unit)
        self.assertIn("KillSignal=SIGTERM", unit)

    def test_bind_and_close_restores_host_environ(self):
        orig_home = os.environ.get("HOME")
        orig_xdg = os.environ.get("XDG_CONFIG_HOME")
        desk = IsolatedDesktop(DesktopConfig())
        desk._started = True
        desk._attached = True
        desk.env = build_isolated_env(
            os.environ,
            root_dir="/tmp/loomos-env-restore-test",
            dbus_address="unix:path=/tmp/fake-dbus",
        )
        desk.bind_current_process()
        self.assertEqual(os.environ.get("HOME"), os.path.join("/tmp/loomos-env-restore-test", "home"))
        desk.close()
        self.assertEqual(os.environ.get("HOME"), orig_home)
        self.assertEqual(os.environ.get("XDG_CONFIG_HOME"), orig_xdg)


if __name__ == "__main__":
    unittest.main()
