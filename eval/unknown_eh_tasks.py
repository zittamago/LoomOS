"""Set EH: keybinding capture shape (new shape).

Fresh string-list (as) keys, org.gnome.desktop.wm.keybindings
x8, EH = alternate polarity
(EG/EH are inverse values).  Not bool/enum/slider/string:
the GUI shape is a shortcut row plus a key-capture dialog.
Pre-freeze check was gsettings schema/type only; UI labels
unconfirmed, no new rules for these keys (fresh measure).
Pack = DC nav-graph pack unchanged.  Backend scoring,
max 20 steps.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-eh")
APP_PATTERNS = {"settings": ("gnome-control-center", "Settings", "設定")}
TITLE_PATTERNS = {"settings": ("Settings", "設定", "Preferences",
    "キーボード", "ショートカット")}
APP_PROCESSES = {"settings": "gnome-control-center"}

def _task(name, prompt, reset, check, toggle):
    return Tier1Task(name, "settings", prompt, reset,
                     ("gnome-control-center",), check, "Settings",
                     max_steps=20, target_labels=("Settings",),
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS["settings"],
                     title_patterns=TITLE_PATTERNS["settings"])

_SCHEMA = "org.gnome.desktop.wm.keybindings"
_ROWS = [('settings-close-keybinding', 'close', "['<Super>q']", "['<Alt>F4']", 'close window keyboard shortcut to {v} in the Settings keyboard shortcuts preferences', ('close', 'window')), ('settings-minimize-keybinding', 'minimize', "['<Alt>F9']", "['<Super>h']", 'minimize window keyboard shortcut to {v} in the Settings keyboard shortcuts preferences', ('minimize', 'window')), ('settings-maximize-keybinding', 'maximize', "['<Super>m']", "['<Alt>F10']", 'maximize window keyboard shortcut to {v} in the Settings keyboard shortcuts preferences', ('maximize', 'window')), ('settings-toggle-fullscreen-keybinding', 'toggle-fullscreen', "['<Super>f']", "['F11']", 'toggle fullscreen keyboard shortcut to {v} in the Settings keyboard shortcuts preferences', ('fullscreen',)), ('settings-show-desktop-keybinding', 'show-desktop', "['<Super>d']", "['<Super>Home']", 'show desktop keyboard shortcut to {v} in the Settings keyboard shortcuts preferences', ('show', 'desktop')), ('settings-switch-windows-keybinding', 'switch-windows', "['<Super>w']", "['<Alt>Escape']", 'switch windows keyboard shortcut to {v} in the Settings keyboard shortcuts preferences', ('switch', 'windows')), ('settings-begin-move-keybinding', 'begin-move', "['<Super>z']", "['<Alt>F7']", 'move window keyboard shortcut to {v} in the Settings keyboard shortcuts preferences', ('move', 'window')), ('settings-activate-window-menu-keybinding', 'activate-window-menu', "['<Super>o']", "['<Alt>space']", 'activate window menu keyboard shortcut to {v} in the Settings keyboard shortcuts preferences', ('window', 'menu'))]
_WANT_IDX = 1

def _slug(v):
    return v.strip("[]'").replace("<","").replace(">","-").lower()

def _make(row):
    name, key, eg, eh, words, toggle = row
    want = (eg, eh)[_WANT_IDX]
    reset_val = (eh, eg)[_WANT_IDX]
    shown = want.strip("[]'")
    reset = (f"gsettings set {_SCHEMA} {key} \"{reset_val}\"",)
    return _task(f"{name}-{_slug(want)}",
                 "Set the " + words.format(v=shown) + ".",
                 reset, _gs(_SCHEMA, key, want), toggle)

TASKS = [_make(r) for r in _ROWS]
GSETTINGS_KEYS = sorted({ (_SCHEMA, r[1]) for r in _ROWS })
FILES = []
