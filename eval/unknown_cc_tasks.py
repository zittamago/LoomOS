"""Unknown-app set CC definitions (frozen 2026-12-19).

Fresh mixed set: screensaver rows, break-reminder rows, a11y keyboard master enable, interface toolbar-detachable, shell allow-extension-installation, Zenity file-chooser show-hidden. Fresh bool keys, type-b probe-verified on dynabook 2026-12-19, prior schema+key pairs excluded, tasks name only the key. Backend scoring (gsettings), deterministic reset,
max 20 steps. Conditions: no-pack vs explore-pack.
Chosen from .desktop names + gsettings schema key names only.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-cc")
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
    _t("settings-embedded-keyboard-enabled-on", "settings", "org.gnome.desktop.screensaver", "embedded-keyboard-enabled", "true", _S, "Settings"),
    _t("settings-user-switch-enabled-off", "settings", "org.gnome.desktop.screensaver", "user-switch-enabled", "false", _S, "Settings"),
    _t("settings-notify-upcoming-off", "settings", "org.gnome.desktop.break-reminders.movement", "notify-upcoming", "false", _S, "Settings"),
    _t("settings-fade-screen-off", "settings", "org.gnome.desktop.break-reminders.eyesight", "fade-screen", "false", _S, "Settings"),
    _t("settings-enable-on", "settings", "org.gnome.desktop.a11y.keyboard", "enable", "true", _S, "Settings"),
    _t("settings-toolbar-detachable-on", "settings", "org.gnome.desktop.interface", "toolbar-detachable", "true", _S, "Settings"),
    _t("settings-allow-extension-installation-off", "settings", "org.gnome.shell", "allow-extension-installation", "false", _S, "Settings"),
    _t("zenity-show-hidden-on", "zenity", "org.gtk.Settings.FileChooser", "show-hidden", "true", _Z, "Zenity")
]
GSETTINGS_KEYS = sorted({
    ("org.gnome.desktop.screensaver", "embedded-keyboard-enabled"),
    ("org.gnome.desktop.screensaver", "user-switch-enabled"),
    ("org.gnome.desktop.break-reminders.movement", "notify-upcoming"),
    ("org.gnome.desktop.break-reminders.eyesight", "fade-screen"),
    ("org.gnome.desktop.a11y.keyboard", "enable"),
    ("org.gnome.desktop.interface", "toolbar-detachable"),
    ("org.gnome.shell", "allow-extension-installation"),
    ("org.gtk.Settings.FileChooser", "show-hidden")
})
FILES = []
