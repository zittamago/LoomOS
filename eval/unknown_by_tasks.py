"""Unknown-app set BY definitions (frozen 2026-12-18).

Post-BX fresh mixed set: 7 GNOME Settings main-window tasks
(universal-access x4, privacy x2, search x1) + 1 Zenity
file-chooser task, all fresh bool keys, tasks name only the
key.  BX seams fixed before freeze: dialog-row Tab reveal
exempt from repeat loop breaker + Tab bound 12, Settings
on-panel proof from sidebar btn/lnk only.  Chosen from
.desktop names + gsettings schema key names only; type-b
probe-verified on dynabook 2026-12-18, prior schema+key
pairs excluded.  Backend scoring (gsettings), deterministic
reset, max 20 steps.  Conditions: no-pack vs explore-pack
(setup probe packs, one page per Settings panel + zenity
file-chooser page).
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-by")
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

_A11Y = "org.gnome.desktop.a11y"
_A11YK = "org.gnome.desktop.a11y.keyboard"
_MAG = "org.gnome.desktop.a11y.magnifier"
_PRIV = "org.gnome.desktop.privacy"
_TRACKER = "org.freedesktop.Tracker3.Miner.Files"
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
    _t("settings-always-show-universal-access-status-on",
       "settings", _A11Y,
       "always-show-universal-access-status", "true", _S,
       "Settings"),
    _t("settings-feature-state-change-beep-on", "settings",
       _A11YK, "feature-state-change-beep", "true", _S,
       "Settings"),
    _t("settings-cross-hairs-clip-on", "settings", _MAG,
       "cross-hairs-clip", "true", _S, "Settings"),
    _t("settings-stickykeys-modifier-beep-on", "settings",
       _A11YK, "stickykeys-modifier-beep", "true", _S,
       "Settings"),
    _t("settings-usb-protection-on", "settings", _PRIV,
       "usb-protection", "true", _S, "Settings"),
    _t("settings-privacy-screen-on", "settings", _PRIV,
       "privacy-screen", "true", _S, "Settings"),
    _t("settings-index-optical-discs-on", "settings",
       _TRACKER, "index-optical-discs", "true", _S,
       "Settings"),
    _t("zenity-show-size-column-on", "zenity", _FC,
       "show-size-column", "true",
       ("zenity", "--file-selection"), "Zenity"),
]
GSETTINGS_KEYS = sorted({
    (_A11Y, "always-show-universal-access-status"),
    (_A11YK, "feature-state-change-beep"),
    (_MAG, "cross-hairs-clip"),
    (_A11YK, "stickykeys-modifier-beep"),
    (_PRIV, "usb-protection"),
    (_PRIV, "privacy-screen"),
    (_TRACKER, "index-optical-discs"),
    (_FC, "show-size-column"),
})
FILES = []
