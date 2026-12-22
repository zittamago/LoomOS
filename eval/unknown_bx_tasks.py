"""Unknown-app set BX definitions (frozen 2026-12-18).

Settings panel arrival + raw-only dialog-row set (post-BW):
8 fresh bool keys, all GNOME Settings main-window arrival,
tasks name only the key (never the panel), so panel arrival
must come from the setup pack page_label (explored page per
schema group: keyboard/search/wellbeing/appearance/display/
power).  Chosen from .desktop names + gsettings schema key
names only; type-b probe-verified on dynabook 2026-12-18,
prior schema+key pairs excluded.  Backend scoring
(gsettings), deterministic reset, max 20 steps.  Conditions:
no-pack vs explore-pack (setup probe packs:
gschema/.mo dialog_pages rows/negative_rows, one page per
Settings panel, window hint Settings,設定).
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-bx")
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

_INPUT = "org.gnome.desktop.input-sources"
_KBD = "org.gnome.desktop.peripherals.keyboard"
_TRACKER = "org.freedesktop.Tracker3.Miner.Files"
_STL = "org.gnome.desktop.screen-time-limits"
_BG = "org.gnome.desktop.background"
_COLOR = "org.gnome.settings-daemon.plugins.color"
_IFACE = "org.gnome.desktop.interface"

def _t(name, schema, key, want):
    return _task(name, "settings",
        f"Turn {'on' if want=='true' else 'off'} "
        f"{key.replace('-', ' ')} in the Settings preferences.",
        (f"gsettings set {schema} {key} "
         f"{'false' if want=='true' else 'true'}",),
        ("gnome-control-center",), _gs(schema, key, want),
        "Settings", labels=("Settings",),
        toggle=tuple(key.split("-")))

TASKS = [
    _t("settings-show-all-sources-on", _INPUT,
       "show-all-sources", "true"),
    _t("settings-per-window-on", _INPUT, "per-window", "true"),
    _t("settings-remember-numlock-state-on", _KBD,
       "remember-numlock-state", "true"),
    _t("settings-index-on-battery-on", _TRACKER,
       "index-on-battery", "true"),
    _t("settings-daily-limit-enabled-on", _STL,
       "daily-limit-enabled", "true"),
    _t("settings-show-desktop-icons-on", _BG,
       "show-desktop-icons", "true"),
    _t("settings-night-light-schedule-automatic-on", _COLOR,
       "night-light-schedule-automatic", "true"),
    _t("settings-show-battery-percentage-on", _IFACE,
       "show-battery-percentage", "true"),
]
GSETTINGS_KEYS = sorted({
    (_INPUT, "show-all-sources"),
    (_INPUT, "per-window"),
    (_KBD, "remember-numlock-state"),
    (_TRACKER, "index-on-battery"),
    (_STL, "daily-limit-enabled"),
    (_BG, "show-desktop-icons"),
    (_COLOR, "night-light-schedule-automatic"),
    (_IFACE, "show-battery-percentage"),
})
FILES = []
