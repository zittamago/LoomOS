"""Set EB: slider row arrival (shape retest, not fresh).

Same 8 numeric keys/values as DY/DZ; EA = DY polarity,
EB = DZ polarity.  Slider-row identification/arrival
implemented from dynabook probe 2026-12-19 (mouse/
touchpad/night-light/cursor-blink sliders, idle-delay
combo; keyboard delay/repeat-interval and sleep timeout
probed GUI-less).  Pack = DC nav-graph pack unchanged.
Backend scoring, max 20 steps.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-eb")
APP_PATTERNS = {"settings": ("gnome-control-center", "Settings", "設定")}
TITLE_PATTERNS = {"settings": ("Settings", "設定", "Preferences",
    "マウス", "ディスプレイ", "電源", "キーボード",
    "アクセシビリティ")}
APP_PROCESSES = {"settings": "gnome-control-center"}

def _task(name, prompt, reset, check, toggle):
    return Tier1Task(name, "settings", prompt, reset,
                     ("gnome-control-center",), check, "Settings",
                     max_steps=20, target_labels=("Settings",),
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS["settings"],
                     title_patterns=TITLE_PATTERNS["settings"])

_ROWS = [('settings-mouse-speed', 'org.gnome.desktop.peripherals.mouse', 'speed', '0.5', '-0.5', 'mouse speed to {v} in the Settings mouse preferences', ('mouse', 'speed')), ('settings-touchpad-speed', 'org.gnome.desktop.peripherals.touchpad', 'speed', '0.5', '-0.5', 'touchpad speed to {v} in the Settings mouse preferences', ('touchpad', 'speed')), ('settings-night-light-temperature', 'org.gnome.settings-daemon.plugins.color', 'night-light-temperature', 'uint32 2700', 'uint32 4700', 'night light temperature to {v} in the Settings display preferences', ('night', 'light', 'temperature')), ('settings-idle-delay', 'org.gnome.desktop.session', 'idle-delay', 'uint32 300', 'uint32 900', 'idle delay to {v} seconds in the Settings power preferences', ('idle', 'delay')), ('settings-keyboard-delay', 'org.gnome.desktop.peripherals.keyboard', 'delay', 'uint32 300', 'uint32 700', 'keyboard repeat delay to {v} in the Settings keyboard preferences', ('keyboard', 'delay')), ('settings-keyboard-repeat-interval', 'org.gnome.desktop.peripherals.keyboard', 'repeat-interval', 'uint32 20', 'uint32 50', 'keyboard repeat interval to {v} in the Settings keyboard preferences', ('repeat', 'interval')), ('settings-cursor-blink-time', 'org.gnome.desktop.interface', 'cursor-blink-time', '800', '1600', 'cursor blink time to {v} in the Settings accessibility preferences', ('cursor', 'blink', 'time')), ('settings-sleep-inactive-ac-timeout', 'org.gnome.settings-daemon.plugins.power', 'sleep-inactive-ac-timeout', '1800', '3600', 'sleep inactive AC timeout to {v} seconds in the Settings power preferences', ('sleep', 'inactive', 'timeout'))]
_WANT_IDX = 1

def _make(row):
    name, schema, key, dy, dz, words, toggle = row
    want = (dy, dz)[_WANT_IDX]
    reset_val = (dz, dy)[_WANT_IDX]
    shown = want.replace("uint32 ", "")
    reset = (f"gsettings set {schema} {key} "
             f"{reset_val.replace('uint32 ', '')}",)
    return _task(f"{name}-{shown}",
                 "Set the " + words.format(v=shown) + ".",
                 reset, _gs(schema, key, want), toggle)

TASKS = [_make(r) for r in _ROWS]
GSETTINGS_KEYS = sorted({(r[1], r[2]) for r in _ROWS})
FILES = []
