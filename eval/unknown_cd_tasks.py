"""Unknown-app set CD definitions (frozen 2026-12-19).

Fresh mixed set (post-CD cleanup/subpage fixes): menubar-detachable, scroll-wheel-emulation-button-lock, power-saver-profile-on-low-battery, disable-extension-version-validation, show-fallback-warning, grayscale, save-restore, expand-folders. Fresh bool keys, type-b probe-verified on dynabook 2026-12-19, prior schema+key pairs excluded, tasks name only the key. Backend scoring (gsettings), deterministic reset,
max 20 steps. Conditions: no-pack vs explore-pack.
Chosen from .desktop names + gsettings schema key names only.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-cd")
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
    _t("settings-menubar-detachable-on", "settings", "org.gnome.desktop.interface", "menubar-detachable", "true", _S, "Settings"),
    _t("settings-scroll-wheel-emulation-button-lock-on", "settings", "org.gnome.desktop.peripherals.mouse", "scroll-wheel-emulation-button-lock", "true", _S, "Settings"),
    _t("settings-power-saver-profile-on-low-battery-off", "settings", "org.gnome.settings-daemon.plugins.power", "power-saver-profile-on-low-battery", "false", _S, "Settings"),
    _t("settings-disable-extension-version-validation-on", "settings", "org.gnome.shell", "disable-extension-version-validation", "true", _S, "Settings"),
    _t("settings-show-fallback-warning-off", "settings", "org.gnome.SessionManager", "show-fallback-warning", "false", _S, "Settings"),
    _t("settings-grayscale-off", "settings", "org.gnome.desktop.screen-time-limits", "grayscale", "false", _S, "Settings"),
    _t("settings-save-restore-off", "settings", "org.gnome.desktop.session", "save-restore", "false", _S, "Settings"),
    _t("zenity-expand-folders-on", "zenity", "org.gtk.Settings.FileChooser", "expand-folders", "true", _Z, "Zenity")
]
GSETTINGS_KEYS = sorted({
    ("org.gnome.desktop.interface", "menubar-detachable"),
    ("org.gnome.desktop.peripherals.mouse", "scroll-wheel-emulation-button-lock"),
    ("org.gnome.settings-daemon.plugins.power", "power-saver-profile-on-low-battery"),
    ("org.gnome.shell", "disable-extension-version-validation"),
    ("org.gnome.SessionManager", "show-fallback-warning"),
    ("org.gnome.desktop.screen-time-limits", "grayscale"),
    ("org.gnome.desktop.session", "save-restore"),
    ("org.gtk.Settings.FileChooser", "expand-folders")
})
FILES = []
