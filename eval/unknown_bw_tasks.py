"""Unknown-app set BW definitions (frozen 2026-12-18).

Fresh mixed-GUI set (post-BV): 8 fresh bool keys across
4 families with GUI rows expected -- Settings x5
(a11y magnifier scroll-at-edges, privacy
show-full-name-in-top-bar, screen-time-limits
history-enabled, remote-desktop rdp view-only, Tracker
Miner Files index-removable-devices via Settings),
Weather shell automatic-location, IBus Bopomofo
fuzzy-pinyin, GTK FileChooser show-type-column via
Zenity file selection.  Chosen from .desktop names +
gsettings schema key names only; type-b probe-verified
on dynabook, prior schema+key pairs excluded.  Backend
scoring (gsettings), deterministic reset, max 20 steps.
Conditions: no-pack vs explore-pack (setup probe packs:
gschema/.mo dialog_pages rows/negative_rows with window
hint).
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-bw")
APP_PATTERNS = {
    "settings": ("gnome-control-center", "Settings", "設定"),
    "weather": ("gnome-weather", "Weather", "天気"),
    "bopomofo": ("ibus-setup-libpinyin", "Bopomofo",
                 "LibPinyin", "Preferences"),
    "zenity": ("zenity", "Zenity", "File", "ファイル"),
}
TITLE_PATTERNS = {
    "settings": ("Settings", "設定", "Preferences"),
    "weather": ("Weather", "天気", "Preferences", "設定"),
    "bopomofo": ("Bopomofo", "LibPinyin", "Preferences", "設定"),
    "zenity": ("File", "ファイル", "Open", "開く", "Zenity"),
}
APP_PROCESSES = {
    "settings": "gnome-control-center",
    "weather": "gnome-weather",
    "bopomofo": "main2.py",
    "zenity": "zenity",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_MAG = "org.gnome.desktop.a11y.magnifier"
_PRIV = "org.gnome.desktop.privacy"
_STL = "org.gnome.desktop.screen-time-limits"
_RDP = "org.gnome.desktop.remote-desktop.rdp"
_SHELLWX = "org.gnome.shell.weather"
_BOPO = "com.github.libpinyin.ibus-libpinyin.libbopomofo"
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

TASKS = [
    _t("settings-scroll-at-edges-on", "settings", _MAG,
       "scroll-at-edges", "true",
       ("gnome-control-center",), "Settings"),
    _t("settings-show-full-name-in-top-bar-on", "settings",
       _PRIV, "show-full-name-in-top-bar", "true",
       ("gnome-control-center",), "Settings"),
    _t("settings-history-enabled-on", "settings", _STL,
       "history-enabled", "true",
       ("gnome-control-center",), "Settings"),
    _t("settings-view-only-on", "settings", _RDP,
       "view-only", "true",
       ("gnome-control-center",), "Settings"),
    _t("weather-automatic-location-on", "weather", _SHELLWX,
       "automatic-location", "true",
       ("gnome-weather",), "Weather"),
    _t("bopomofo-fuzzy-pinyin-on", "bopomofo", _BOPO,
       "fuzzy-pinyin", "true",
       ("/usr/libexec/ibus-setup-libpinyin", "bopomofo"),
       "IBus Bopomofo Setup"),
    _t("settings-index-removable-devices-on", "settings",
       _TRACKER, "index-removable-devices", "true",
       ("gnome-control-center",), "Settings"),
    _t("zenity-show-type-column-on", "zenity", _FC,
       "show-type-column", "true",
       ("zenity", "--file-selection"), "Zenity"),
]
GSETTINGS_KEYS = sorted({
    (_MAG, "scroll-at-edges"),
    (_PRIV, "show-full-name-in-top-bar"),
    (_STL, "history-enabled"),
    (_RDP, "view-only"),
    (_SHELLWX, "automatic-location"),
    (_BOPO, "fuzzy-pinyin"),
    (_TRACKER, "index-removable-devices"),
    (_FC, "show-type-column"),
})
FILES = []
