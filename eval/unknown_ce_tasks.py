"""Unknown-app set CE definitions (frozen 2026-12-19).

Fresh mixed set (post-CD cleanup/subpage fixes): use-same-proxy, use-authentication, autoclose-xwayland, kms-modifiers, enable-unaccent, ignore-numbers, wait-for-miner-fs, sort-directories-first. Fresh bool keys, type-b probe-verified on dynabook 2026-12-19, prior schema+key pairs excluded, tasks name only the key. Backend scoring (gsettings), deterministic reset,
max 20 steps. Conditions: no-pack vs explore-pack.
Chosen from .desktop names + gsettings schema key names only.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-ce")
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
    _t("settings-use-same-proxy-off", "settings", "org.gnome.system.proxy", "use-same-proxy", "false", _S, "Settings"),
    _t("settings-use-authentication-on", "settings", "org.gnome.system.proxy.http", "use-authentication", "true", _S, "Settings"),
    _t("settings-autoclose-xwayland-on", "settings", "org.gnome.mutter.experimental", "autoclose-xwayland", "true", _S, "Settings"),
    _t("settings-kms-modifiers-on", "settings", "org.gnome.mutter.experimental", "kms-modifiers", "true", _S, "Settings"),
    _t("settings-enable-unaccent-off", "settings", "org.freedesktop.Tracker3.FTS", "enable-unaccent", "false", _S, "Settings"),
    _t("settings-ignore-numbers-off", "settings", "org.freedesktop.Tracker3.FTS", "ignore-numbers", "false", _S, "Settings"),
    _t("settings-wait-for-miner-fs-on", "settings", "org.freedesktop.Tracker3.Extract", "wait-for-miner-fs", "true", _S, "Settings"),
    _t("zenity-sort-directories-first-on", "zenity", "org.gtk.gtk4.Settings.FileChooser", "sort-directories-first", "true", _Z, "Zenity")
]
GSETTINGS_KEYS = sorted({
    ("org.gnome.system.proxy", "use-same-proxy"),
    ("org.gnome.system.proxy.http", "use-authentication"),
    ("org.gnome.mutter.experimental", "autoclose-xwayland"),
    ("org.gnome.mutter.experimental", "kms-modifiers"),
    ("org.freedesktop.Tracker3.FTS", "enable-unaccent"),
    ("org.freedesktop.Tracker3.FTS", "ignore-numbers"),
    ("org.freedesktop.Tracker3.Extract", "wait-for-miner-fs"),
    ("org.gtk.gtk4.Settings.FileChooser", "sort-directories-first")
})
FILES = []
