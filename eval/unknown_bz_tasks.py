"""Unknown-app set BZ definitions (frozen 2026-12-18).

Post-BY subpage set: 4 a11y-keyboard beep rows (Settings
universal-access subpage), titlebar-uses-system-font
(appearance), remember-mount-password (shell, sharing page
guess in pack), disable-lock-screen (lockdown, privacy
page), 1 Zenity file-chooser sort-directories-first.  All
fresh bool keys, tasks name only the key.  BY seams fixed
before freeze: Settings subpage window recognition,
dialog-row reveal yields to subpage walk, prefs-explore
cap 14 in pack-claimed Settings context.  Chosen from
.desktop names + gsettings schema key names only; type-b
probe-verified on dynabook 2026-12-18, prior schema+key
pairs excluded.  Backend scoring (gsettings), deterministic
reset, max 20 steps.  Conditions: no-pack vs explore-pack.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-bz")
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

_A11YK = "org.gnome.desktop.a11y.keyboard"
_WM = "org.gnome.desktop.wm.preferences"
_SHELL = "org.gnome.shell"
_LOCK = "org.gnome.desktop.lockdown"
_FC = "org.gtk.Settings.FileChooser"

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
    _t("settings-slowkeys-beep-accept-on", "settings",
       _A11YK, "slowkeys-beep-accept", "true", _S, "Settings"),
    _t("settings-slowkeys-beep-reject-on", "settings",
       _A11YK, "slowkeys-beep-reject", "true", _S, "Settings"),
    _t("settings-bouncekeys-beep-reject-on", "settings",
       _A11YK, "bouncekeys-beep-reject", "true", _S,
       "Settings"),
    _t("settings-stickykeys-two-key-off-on", "settings",
       _A11YK, "stickykeys-two-key-off", "true", _S,
       "Settings"),
    _t("settings-titlebar-uses-system-font-on", "settings",
       _WM, "titlebar-uses-system-font", "true", _S,
       "Settings"),
    _t("settings-remember-mount-password-on", "settings",
       _SHELL, "remember-mount-password", "true", _S,
       "Settings"),
    _t("settings-disable-lock-screen-on", "settings",
       _LOCK, "disable-lock-screen", "true", _S, "Settings"),
    _t("zenity-sort-directories-first-on", "zenity", _FC,
       "sort-directories-first", "true",
       ("zenity", "--file-selection"), "Zenity"),
]
GSETTINGS_KEYS = sorted({
    (_A11YK, "slowkeys-beep-accept"),
    (_A11YK, "slowkeys-beep-reject"),
    (_A11YK, "bouncekeys-beep-reject"),
    (_A11YK, "stickykeys-two-key-off"),
    (_WM, "titlebar-uses-system-font"),
    (_SHELL, "remember-mount-password"),
    (_LOCK, "disable-lock-screen"),
    (_FC, "sort-directories-first"),
})
FILES = []
