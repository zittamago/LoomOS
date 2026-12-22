"""Unknown-app set BU definitions (frozen 2026-12-18).

Mixed-family set (post-BT): 8 fresh bool keys across
5 families -- Clocks / Files (Nautilus) / Papers / Web
(Epiphany) main windows (window-state/negative keys),
Settings x4 (interface / lockdown / trackball / mutter
keys, main-window arrival). Chosen from .desktop names
+ gsettings schema key names only; no UI labels viewed
before freeze; all 8 keys type-b probe-verified on
dynabook, prior schema+key pairs excluded. Backend
scoring (gsettings), deterministic reset, max 20 steps.
Conditions: no-pack vs explore-pack (setup probe packs:
gschema/.mo dialog_pages rows/negative_rows with window
hint).
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-bu")
APP_PATTERNS = {
    "clocks": ("gnome-clocks", "Clocks", "時計"),
    "files": ("nautilus", "Files", "ファイル"),
    "papers": ("papers", "Papers", "ドキュメント"),
    "epiphany": ("epiphany", "Web", "ウェブ"),
    "settings": ("gnome-control-center", "Settings", "設定"),
}
TITLE_PATTERNS = {
    "clocks": ("Clocks", "時計", "Preferences", "設定"),
    "files": ("Files", "ファイル", "Preferences", "設定"),
    "papers": ("Papers", "ドキュメント", "Preferences", "設定"),
    "epiphany": ("Web", "ウェブ", "Epiphany", "Preferences",
                 "設定"),
    "settings": ("Settings", "設定", "Preferences"),
}
APP_PROCESSES = {
    "clocks": "gnome-clocks",
    "files": "nautilus",
    "papers": "papers",
    "epiphany": "epiphany",
    "settings": "gnome-control-center",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_CLOCKS = "org.gnome.clocks.state.window"
_FILES = "org.gnome.nautilus.window-state"
_PAPERS = "org.gnome.Papers.Previewer"
_EPI = "org.gnome.Epiphany.state"
_IFACE = "org.gnome.desktop.interface"
_LOCK = "org.gnome.desktop.lockdown"
_TRACK = "org.gnome.desktop.peripherals.trackball"
_MUTTER = "org.gnome.mutter"

def _t(name, app, schema, key, want, launch, target):
    return _task(name, app,
        f"Turn {'on' if want=='true' else 'off'} "
        f"{key.replace('-', ' ')} in the {target} preferences.",
        (f"gsettings set {schema} {key} "
         f"{'false' if want=='true' else 'true'}",),
        launch, _gs(schema, key, want), target,
        labels=(target,), toggle=tuple(key.split("-")))

TASKS = [
    _t("clocks-maximized-on", "clocks", _CLOCKS,
       "maximized", "true", ("gnome-clocks",), "Clocks"),
    _t("files-maximized-on", "files", _FILES,
       "maximized", "true", ("nautilus",), "Files"),
    _t("papers-window-maximized-on", "papers", _PAPERS,
       "window-maximized", "true", ("papers",), "Papers"),
    _t("epiphany-is-maximized-on", "epiphany", _EPI,
       "is-maximized", "true",
       ("epiphany", "about:blank"), "Web"),
    _t("settings-can-change-accels-on", "settings", _IFACE,
       "can-change-accels", "true",
       ("gnome-control-center",), "Settings"),
    _t("settings-disable-show-password-on", "settings",
       _LOCK, "disable-show-password", "true",
       ("gnome-control-center",), "Settings"),
    _t("settings-trackball-middle-click-emulation-on",
       "settings", _TRACK, "middle-click-emulation", "true",
       ("gnome-control-center",), "Settings"),
    _t("settings-focus-change-on-pointer-rest-on",
       "settings", _MUTTER, "focus-change-on-pointer-rest",
       "true", ("gnome-control-center",), "Settings"),
]
GSETTINGS_KEYS = sorted({
    (_CLOCKS, "maximized"),
    (_FILES, "maximized"),
    (_PAPERS, "window-maximized"),
    (_EPI, "is-maximized"),
    (_IFACE, "can-change-accels"),
    (_LOCK, "disable-show-password"),
    (_TRACK, "middle-click-emulation"),
    (_MUTTER, "focus-change-on-pointer-rest"),
})
FILES = []
