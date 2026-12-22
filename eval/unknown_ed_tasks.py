"""Set ED: string/text-entry shape (fresh keys).

New task shape after bool (DE-DL), enum/combo value
(DM-DX) and slider (DY-EB): free-string gsettings
values (font names, theme names, picture URIs), 8 fresh
string keys, all Settings; EC/ED reverse values.
Schema/type and installed value names verified on
dynabook only, UI labels unprobed, no new rules for
these keys; pack = DC nav-graph pack unchanged.
Backend scoring, max 20 steps.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-ed")
APP_PATTERNS = {"settings": ("gnome-control-center", "Settings", "設定")}
TITLE_PATTERNS = {"settings": ("Settings", "設定", "Preferences",
    "外観", "アクセシビリティ", "背景")}
APP_PROCESSES = {"settings": "gnome-control-center"}

def _task(name, prompt, reset, check, toggle):
    return Tier1Task(name, "settings", prompt, reset,
                     ("gnome-control-center",), check, "Settings",
                     max_steps=20, target_labels=("Settings",),
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS["settings"],
                     title_patterns=TITLE_PATTERNS["settings"])

_ROWS = [('settings-font-name', 'org.gnome.desktop.interface', 'font-name', "'Adwaita Sans 12'", "'Adwaita Sans 10'", 'interface font name to {v} in the Settings accessibility preferences', ('font', 'name')), ('settings-monospace-font-name', 'org.gnome.desktop.interface', 'monospace-font-name', "'Adwaita Mono 12'", "'Adwaita Mono 10'", 'monospace font name to {v} in the Settings accessibility preferences', ('monospace', 'font')), ('settings-document-font-name', 'org.gnome.desktop.interface', 'document-font-name', "'Adwaita Sans 13'", "'Adwaita Sans 11'", 'document font name to {v} in the Settings accessibility preferences', ('document', 'font')), ('settings-gtk-theme', 'org.gnome.desktop.interface', 'gtk-theme', "'Default'", "'Adwaita'", 'GTK theme to {v} in the Settings appearance preferences', ('gtk', 'theme')), ('settings-icon-theme', 'org.gnome.desktop.interface', 'icon-theme', "'hicolor'", "'Adwaita'", 'icon theme to {v} in the Settings appearance preferences', ('icon', 'theme')), ('settings-cursor-theme', 'org.gnome.desktop.interface', 'cursor-theme', "'default'", "'Adwaita'", 'cursor theme to {v} in the Settings accessibility preferences', ('cursor', 'theme')), ('settings-background-picture-uri', 'org.gnome.desktop.background', 'picture-uri', "'file:///usr/share/backgrounds/f45/default/f45-01-night.jxl'", "'file:///usr/share/backgrounds/f45/default/f45-01-day.jxl'", 'desktop background picture URI to {v} in the Settings appearance preferences', ('background', 'picture')), ('settings-screensaver-picture-uri', 'org.gnome.desktop.screensaver', 'picture-uri', "'file:///usr/share/backgrounds/f45/default/f45-01-night.jxl'", "'file:///usr/share/backgrounds/f45/default/f45-01-day.jxl'", 'screensaver picture URI to {v} in the Settings appearance preferences', ('screensaver', 'picture'))]
_WANT_IDX = 1

def _slug(v):
    return v.strip("'").rsplit('/',1)[-1].replace(' ','-').lower()

def _make(row):
    name, schema, key, ec, ed, words, toggle = row
    want = (ec, ed)[_WANT_IDX]
    reset_val = (ed, ec)[_WANT_IDX]
    shown = want.strip("'")
    reset = (f"gsettings set {schema} {key} {reset_val}",)
    return _task(f"{name}-{_slug(want)}",
                 "Set the " + words.format(v=shown) + ".",
                 reset, _gs(schema, key, want), toggle)

TASKS = [_make(r) for r in _ROWS]
GSETTINGS_KEYS = sorted({ (r[1], r[2]) for r in _ROWS })
FILES = []
