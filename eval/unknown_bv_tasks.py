"""Unknown-app set BV definitions (frozen 2026-12-18).

Relocatable-schema path + negative-coverage set (post-BU):
4 BU window-state tasks re-measured at the same polarity
(shape coverage, not fresh: Epiphany state is-maximized
via addressed relocatable schema, Clocks maximized,
Papers Previewer window-maximized, Files maximized
control) + 4 fresh disable-* negative keys in Settings
(thumbnailers disable-all, wm disable-workarounds,
login-screen disable-user-list, shell
disable-user-extensions).  Chosen from .desktop names +
gsettings schema key names only; fresh keys type-b
probe-verified on dynabook, prior schema+key pairs
excluded for the fresh four.  Backend scoring
(gsettings, addressed form for the relocatable schema),
deterministic reset, max 20 steps.  Conditions: no-pack
vs explore-pack (setup probe packs: gschema/.mo
dialog_pages rows/negative_rows with window hint;
relocatable instance path dconf-verified at probe time).
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-bv")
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
_EPI = ("org.gnome.Epiphany.state"
        ":/org/gnome/epiphany/state/")
_THUMB = "org.gnome.desktop.thumbnailers"
_WM = "org.gnome.desktop.wm.preferences"
_LOGIN = "org.gnome.login-screen"
_SHELL = "org.gnome.shell"

def _t(name, app, schema, key, want, launch, target):
    return _task(name, app,
        f"Turn {'on' if want=='true' else 'off'} "
        f"{key.replace('-', ' ')} in the {target} preferences.",
        (f"gsettings set {schema} {key} "
         f"{'false' if want=='true' else 'true'}",),
        launch, _gs(schema, key, want), target,
        labels=(target,), toggle=tuple(key.split("-")))

TASKS = [
    _t("epiphany-is-maximized-on", "epiphany", _EPI,
       "is-maximized", "true",
       ("epiphany", "about:blank"), "Web"),
    _t("clocks-maximized-on", "clocks", _CLOCKS,
       "maximized", "true", ("gnome-clocks",), "Clocks"),
    _t("papers-window-maximized-on", "papers", _PAPERS,
       "window-maximized", "true", ("papers",), "Papers"),
    _t("files-maximized-on", "files", _FILES,
       "maximized", "true", ("nautilus",), "Files"),
    _t("settings-disable-all-on", "settings", _THUMB,
       "disable-all", "true",
       ("gnome-control-center",), "Settings"),
    _t("settings-disable-workarounds-on", "settings", _WM,
       "disable-workarounds", "true",
       ("gnome-control-center",), "Settings"),
    _t("settings-disable-user-list-on", "settings", _LOGIN,
       "disable-user-list", "true",
       ("gnome-control-center",), "Settings"),
    _t("settings-disable-user-extensions-on", "settings",
       _SHELL, "disable-user-extensions", "true",
       ("gnome-control-center",), "Settings"),
]
GSETTINGS_KEYS = sorted({
    (_EPI, "is-maximized"),
    (_CLOCKS, "maximized"),
    (_PAPERS, "window-maximized"),
    (_FILES, "maximized"),
    (_THUMB, "disable-all"),
    (_WM, "disable-workarounds"),
    (_LOGIN, "disable-user-list"),
    (_SHELL, "disable-user-extensions"),
})
FILES = []
