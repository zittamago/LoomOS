"""Unknown-app set CH definitions (frozen 2026-12-19).

Extension/evolution row keys (appindicator / background-logo / window-list / eds-shell / network-config) with aid+label dialog-row identification in tree; Settings main-window arrival, pack rows from local gschema.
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

TESTDIR = os.path.expanduser("~/aios-unknown-ch")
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
    _t("settings-compact-mode-enabled-off", "settings", "org.gnome.shell.extensions.appindicator", "compact-mode-enabled", "false", _S, "Settings"),
    _t("settings-legacy-tray-enabled-off", "settings", "org.gnome.shell.extensions.appindicator", "legacy-tray-enabled", "false", _S, "Settings"),
    _t("settings-logo-always-visible-on", "settings", "org.gnome.shell.extensions.background-logo", "logo-always-visible", "true", _S, "Settings"),
    _t("settings-display-all-workspaces-on", "settings", "org.gnome.shell.extensions.window-list", "display-all-workspaces", "true", _S, "Settings"),
    _t("settings-embed-previews-off", "settings", "org.gnome.shell.extensions.window-list", "embed-previews", "false", _S, "Settings"),
    _t("settings-show-on-all-monitors-on", "settings", "org.gnome.shell.extensions.window-list", "show-on-all-monitors", "true", _S, "Settings"),
    _t("settings-start-offline-on", "settings", "org.gnome.evolution.eds-shell", "start-offline", "true", _S, "Settings"),
    _t("settings-use-http-proxy-on", "settings", "org.gnome.evolution.shell.network-config", "use-http-proxy", "true", _S, "Settings"),
]
GSETTINGS_KEYS = sorted({
    ("org.gnome.shell.extensions.appindicator", "compact-mode-enabled"),
    ("org.gnome.shell.extensions.appindicator", "legacy-tray-enabled"),
    ("org.gnome.shell.extensions.background-logo", "logo-always-visible"),
    ("org.gnome.shell.extensions.window-list", "display-all-workspaces"),
    ("org.gnome.shell.extensions.window-list", "embed-previews"),
    ("org.gnome.shell.extensions.window-list", "show-on-all-monitors"),
    ("org.gnome.evolution.eds-shell", "start-offline"),
    ("org.gnome.evolution.shell.network-config", "use-http-proxy"),
})
FILES = []
