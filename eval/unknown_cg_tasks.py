"""Unknown-app set CG definitions (frozen 2026-12-19).

GUI-less negative classification (login-screen / gtk4 debug / Tracker first-time): keys with no preferences row, classified negative at setup so pack exploration does not burn steps; native app-setting route labelled native.
Fresh bool keys (key name absent from every prior
unknown_*_tasks.py), type-b probe-verified on dynabook
2026-12-19, tasks name only the key.  Backend scoring
(gsettings), deterministic reset, max 20 steps.  Conditions:
no-pack vs explore-pack.  Chosen from .desktop names +
gsettings schema key names only.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-cg")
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
    _t("settings-banner-message-enable-on", "settings", "org.gnome.login-screen", "banner-message-enable", "true", _S, "Settings"),
    _t("settings-disable-restart-buttons-on", "settings", "org.gnome.login-screen", "disable-restart-buttons", "true", _S, "Settings"),
    _t("settings-enable-smartcard-authentication-on", "settings", "org.gnome.login-screen", "enable-smartcard-authentication", "true", _S, "Settings"),
    _t("settings-enable-switchable-authentication-on", "settings", "org.gnome.login-screen", "enable-switchable-authentication", "true", _S, "Settings"),
    _t("settings-enable-fingerprint-authentication-off", "settings", "org.gnome.login-screen", "enable-fingerprint-authentication", "false", _S, "Settings"),
    _t("settings-enable-inspector-keybinding-off", "settings", "org.gtk.gtk4.Settings.Debug", "enable-inspector-keybinding", "false", _S, "Settings"),
    _t("settings-inspector-warning-off", "settings", "org.gtk.gtk4.Settings.Debug", "inspector-warning", "false", _S, "Settings"),
    _t("settings-index-on-battery-first-time-off", "settings", "org.freedesktop.Tracker3.Miner.Files", "index-on-battery-first-time", "false", _S, "Settings"),
]
GSETTINGS_KEYS = sorted({
    ("org.gnome.login-screen", "banner-message-enable"),
    ("org.gnome.login-screen", "disable-restart-buttons"),
    ("org.gnome.login-screen", "enable-smartcard-authentication"),
    ("org.gnome.login-screen", "enable-switchable-authentication"),
    ("org.gnome.login-screen", "enable-fingerprint-authentication"),
    ("org.gtk.gtk4.Settings.Debug", "enable-inspector-keybinding"),
    ("org.gtk.gtk4.Settings.Debug", "inspector-warning"),
    ("org.freedesktop.Tracker3.Miner.Files", "index-on-battery-first-time"),
})
FILES = []
