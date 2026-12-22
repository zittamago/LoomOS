"""Unknown-app set CB definitions (frozen 2026-12-19).

Fresh mixed set: Tracker search rows, session/shell/interface rows, touchpad middle-click, mutter xwayland grabs, Zenity gtk4 file-chooser expand-folders. Fresh bool keys, type-b probe-verified on dynabook 2026-12-19, prior schema+key pairs excluded, tasks name only the key. Backend scoring (gsettings), deterministic reset,
max 20 steps. Conditions: no-pack vs explore-pack.
Chosen from .desktop names + gsettings schema key names only.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-cb")
APP_PATTERNS = {
    "settings": ("gnome-control-center", "Settings", "設定"),
    "zenity": ("zenity", "Zenity", "File", "ファイル"),
}
TITLE_PATTERNS = {
    "settings": ("Settings", "設定", "Preferences"),
    "zenity": ("File", "ファイル", "Open", "開く", "Zenity"),
}
APP_PROCESSES = {
    "settings": "gnome-control-center",
    "zenity": "zenity",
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
_Z = ("zenity", "--file-selection")
TASKS = [
    _t("settings-enable-stemmer-on", "settings", "org.freedesktop.Tracker3.FTS", "enable-stemmer", "true", _S, "Settings"),
    _t("settings-enable-monitors-off", "settings", "org.freedesktop.Tracker3.Miner.Files", "enable-monitors", "false", _S, "Settings"),
    _t("settings-logout-prompt-off", "settings", "org.gnome.SessionManager", "logout-prompt", "false", _S, "Settings"),
    _t("settings-development-tools-off", "settings", "org.gnome.shell", "development-tools", "false", _S, "Settings"),
    _t("settings-menus-have-tearoff-on", "settings", "org.gnome.desktop.interface", "menus-have-tearoff", "true", _S, "Settings"),
    _t("settings-middle-click-emulation-on", "settings", "org.gnome.desktop.peripherals.touchpad", "middle-click-emulation", "true", _S, "Settings"),
    _t("settings-xwayland-allow-grabs-on", "settings", "org.gnome.mutter.wayland", "xwayland-allow-grabs", "true", _S, "Settings"),
    _t("zenity-expand-folders-on", "zenity", "org.gtk.gtk4.Settings.FileChooser", "expand-folders", "true", _Z, "Zenity")
]
GSETTINGS_KEYS = sorted({
    ("org.freedesktop.Tracker3.FTS", "enable-stemmer"),
    ("org.freedesktop.Tracker3.Miner.Files", "enable-monitors"),
    ("org.gnome.SessionManager", "logout-prompt"),
    ("org.gnome.shell", "development-tools"),
    ("org.gnome.desktop.interface", "menus-have-tearoff"),
    ("org.gnome.desktop.peripherals.touchpad", "middle-click-emulation"),
    ("org.gnome.mutter.wayland", "xwayland-allow-grabs"),
    ("org.gtk.gtk4.Settings.FileChooser", "expand-folders")
})
FILES = []
