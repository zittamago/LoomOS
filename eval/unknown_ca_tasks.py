"""Unknown-app set CA definitions (frozen 2026-12-19).

Post-BZ subpage-entry priority set: Settings a11y subpage rows (slowkeys-beep-press/timeout-enable under タイピング, lens-mode under 見る, click-type-window-visible under ポインター), wellbeing break-reminder rows, privacy screensaver rows. Fresh bool keys, type-b probe-verified on dynabook 2026-12-19, prior schema+key pairs excluded, tasks name only the key. Backend scoring (gsettings), deterministic reset,
max 20 steps. Conditions: no-pack vs explore-pack.
Chosen from .desktop names + gsettings schema key names only.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-ca")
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
    _t("settings-slowkeys-beep-press-on", "settings", "org.gnome.desktop.a11y.keyboard", "slowkeys-beep-press", "true", _S, "Settings"),
    _t("settings-timeout-enable-on", "settings", "org.gnome.desktop.a11y.keyboard", "timeout-enable", "true", _S, "Settings"),
    _t("settings-lens-mode-on", "settings", "org.gnome.desktop.a11y.magnifier", "lens-mode", "true", _S, "Settings"),
    _t("settings-click-type-window-visible-off", "settings", "org.gnome.desktop.a11y.mouse", "click-type-window-visible", "false", _S, "Settings"),
    _t("settings-countdown-on", "settings", "org.gnome.desktop.break-reminders.eyesight", "countdown", "true", _S, "Settings"),
    _t("settings-play-sound-off", "settings", "org.gnome.desktop.break-reminders.movement", "play-sound", "false", _S, "Settings"),
    _t("settings-show-full-name-in-top-bar-off", "settings", "org.gnome.desktop.screensaver", "show-full-name-in-top-bar", "false", _S, "Settings"),
    _t("settings-status-message-enabled-off", "settings", "org.gnome.desktop.screensaver", "status-message-enabled", "false", _S, "Settings")
]
GSETTINGS_KEYS = sorted({
    ("org.gnome.desktop.a11y.keyboard", "slowkeys-beep-press"),
    ("org.gnome.desktop.a11y.keyboard", "timeout-enable"),
    ("org.gnome.desktop.a11y.magnifier", "lens-mode"),
    ("org.gnome.desktop.a11y.mouse", "click-type-window-visible"),
    ("org.gnome.desktop.break-reminders.eyesight", "countdown"),
    ("org.gnome.desktop.break-reminders.movement", "play-sound"),
    ("org.gnome.desktop.screensaver", "show-full-name-in-top-bar"),
    ("org.gnome.desktop.screensaver", "status-message-enabled")
})
FILES = []
