"""Set DU: new task shapes (fresh value keys).

Fresh enum/numeric value-setting keys never used in earlier
unknown sets (only gsettings schema/range inspected before
freezing, no UI labels): Settings clock-format, color-scheme,
text-scaling-factor; Files click-policy, show-image-thumbnails;
Text Editor style-variant; Weather temperature-unit (GWeather4);
Calculator angle-units.  DU = first value of each
pair, DV = reverse.  Pack condition = DC nav-graph pack
unchanged (arrival aid only; it records none of these rows),
no-pack has no pack.  Backend scoring, max 20 steps.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-du")
APP_PATTERNS = {
    "settings": ("gnome-control-center", "Settings", "設定"),
    "texteditor": ("gnome-text-editor", "テキストエディター",
                   "Text Editor"),
    "files": ("nautilus", "Files", "ファイル"),
    "weather": ("gnome-weather", "Weather", "天気"),
    "calculator": ("gnome-calculator", "Calculator", "電卓"),
}
TITLE_PATTERNS = {
    "settings": ("Settings", "設定", "Preferences",
                 "アクセシビリティ", "外観", "日付と時刻"),
    "texteditor": ("テキストエディター", "Text Editor",
                   "Preferences", "設定", "note-du"),
    "files": ("Files", "ファイル", "Preferences", "設定",
              "aios-unknown-du"),
    "weather": ("Weather", "天気", "Preferences", "設定"),
    "calculator": ("Calculator", "電卓", "Preferences", "設定"),
}
APP_PROCESSES = {
    "settings": "gnome-control-center",
    "texteditor": "gnome-text-editor",
    "files": "nautilus",
    "weather": "gnome-weather",
    "calculator": "gnome-calculator",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_ROWS = [('settings-clock-format', 'settings', 'org.gnome.desktop.interface', 'clock-format', "'12h'", "'24h'", 'clock format to {v} in the Settings preferences', ('clock', 'format')), ('settings-color-scheme', 'settings', 'org.gnome.desktop.interface', 'color-scheme', "'prefer-dark'", "'prefer-light'", 'color scheme to {v} in the Settings appearance preferences', ('color', 'scheme')), ('settings-text-scaling-factor', 'settings', 'org.gnome.desktop.interface', 'text-scaling-factor', '1.25', '1.0', 'text scaling factor to {v} in the Settings accessibility preferences', ('text', 'scaling', 'factor')), ('files-click-policy', 'files', 'org.gnome.nautilus.preferences', 'click-policy', "'single'", "'double'", 'click policy to {v} in the Files preferences', ('click', 'policy')), ('files-show-image-thumbnails', 'files', 'org.gnome.nautilus.preferences', 'show-image-thumbnails', "'never'", "'always'", 'show image thumbnails to {v} in the Files preferences', ('show', 'image', 'thumbnails')), ('editor-style-variant', 'texteditor', 'org.gnome.TextEditor', 'style-variant', "'dark'", "'light'", 'style variant to {v} in the Text Editor preferences', ('style', 'variant')), ('weather-temperature-unit', 'weather', 'org.gnome.GWeather4', 'temperature-unit', "'fahrenheit'", "'centigrade'", 'temperature unit to {v} in the Weather preferences', ('temperature', 'unit')), ('calculator-angle-units', 'calculator', 'org.gnome.calculator', 'angle-units', "'radians'", "'degrees'", 'angle units to {v} in the Calculator preferences', ('angle', 'units'))]
_WANT_IDX = 0
_LAUNCH = {
    "settings": ("gnome-control-center",),
    "texteditor": ("gnome-text-editor", TESTDIR + "/note-du.txt"),
    "files": ("nautilus", TESTDIR),
    "weather": ("gnome-weather",),
    "calculator": ("gnome-calculator",),
}
_TARGET = {"settings": "Settings", "texteditor": "Text Editor",
            "files": "Files", "weather": "Weather",
            "calculator": "Calculator"}

def _make(row):
    name, app, schema, key, du, dv, words, toggle = row
    want = (du, dv)[_WANT_IDX]
    reset_val = (dv, du)[_WANT_IDX]
    shown = want.strip("'")
    reset = [f"gsettings set {schema} {key} {reset_val}"]
    if app in ("texteditor", "files"):
        reset.insert(0, f"mkdir -p {TESTDIR} && "
                        f"printf 'ab\\n' > {TESTDIR}/note-du.txt")
    return _task(f"{name}-{shown}", app,
                 "Set the " + words.format(v=shown) + ".",
                 tuple(reset), _LAUNCH[app],
                 _gs(schema, key, want), _TARGET[app],
                 labels=(_TARGET[app],), toggle=toggle)

TASKS = [_make(r) for r in _ROWS]
GSETTINGS_KEYS = sorted({(r[2], r[3]) for r in _ROWS})
FILES = []
