"""Unknown-app set CF definitions (frozen 2026-12-19).

Fresh mixed set (post-residual-cleanup clean start, with
AccessibleId/gettext-shim spike code in tree): app-switcher /
window-switcher current-workspace-only, tablet keep-aspect,
touchscreen orientation-lock, screensaver logout/restart
enabled, xwayland byte-swapped clients, housekeeping donation
reminder.  Fresh bool keys (key name absent from every prior
unknown_*_tasks.py), type-b probe-verified on dynabook
2026-12-19, tasks name only the key.  Backend scoring
(gsettings), deterministic reset, max 20 steps.  Conditions:
no-pack vs explore-pack.  Chosen from .desktop names +
gsettings schema key names only.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-cf")
APP_PATTERNS = {
    "settings": ("gnome-control-center", "Settings", "設定"),
}
TITLE_PATTERNS = {
    "settings": ("Settings", "設定", "Preferences"),
}
APP_PROCESSES = {
    "settings": "gnome-control-center",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

def _t(name, app, schema, key, want, launch, target):
    return _task(name, app,
        f"Turn {'on' if want=='true' else 'off'} "
        f"{key.replace('-', ' ')} in the {target} preferences.",
        (f"gsettings set {schema} {key} "
         f"{'false' if want=='true' else 'true'}",),
        launch, _gs(schema, key, want), target,
        labels=(target,), toggle=tuple(key.split("-")))

_S = ("gnome-control-center",)
TASKS = [
    _t("settings-current-workspace-only-on", "settings", "org.gnome.shell.app-switcher", "current-workspace-only", "true", _S, "Settings"),
    _t("settings-window-current-workspace-only-off", "settings", "org.gnome.shell.window-switcher", "current-workspace-only", "false", _S, "Settings"),
    _t("settings-keep-aspect-on", "settings", "org.gnome.desktop.peripherals.tablet", "keep-aspect", "true", _S, "Settings"),
    _t("settings-orientation-lock-on", "settings", "org.gnome.desktop.peripherals.touchscreen", "orientation-lock", "true", _S, "Settings"),
    _t("settings-logout-enabled-on", "settings", "org.gnome.desktop.screensaver", "logout-enabled", "true", _S, "Settings"),
    _t("settings-restart-enabled-on", "settings", "org.gnome.desktop.screensaver", "restart-enabled", "true", _S, "Settings"),
    _t("settings-xwayland-allow-byte-swapped-clients-on", "settings", "org.gnome.mutter.wayland", "xwayland-allow-byte-swapped-clients", "true", _S, "Settings"),
    _t("settings-donation-reminder-enabled-off", "settings", "org.gnome.settings-daemon.plugins.housekeeping", "donation-reminder-enabled", "false", _S, "Settings"),
]
GSETTINGS_KEYS = sorted({
    ("org.gnome.shell.app-switcher", "current-workspace-only"),
    ("org.gnome.shell.window-switcher", "current-workspace-only"),
    ("org.gnome.desktop.peripherals.tablet", "keep-aspect"),
    ("org.gnome.desktop.peripherals.touchscreen", "orientation-lock"),
    ("org.gnome.desktop.screensaver", "logout-enabled"),
    ("org.gnome.desktop.screensaver", "restart-enabled"),
    ("org.gnome.mutter.wayland", "xwayland-allow-byte-swapped-clients"),
    ("org.gnome.settings-daemon.plugins.housekeeping", "donation-reminder-enabled"),
})
FILES = []
