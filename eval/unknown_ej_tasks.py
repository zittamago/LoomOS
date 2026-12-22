"""Set EJ: list-membership / list-editing shape (new shape).

Fresh list-valued keys (as / a(ss) / aa{sv}), EJ = remove
polarity (EI/EJ inverse: add vs remove / reorder reverse).
Not bool/enum-combo/slider/string/keybinding: the GUI shape
is editing a list -- add/remove an item via picker,
checklist, star, alarm dialog or pin, or reorder columns.
Pre-freeze check was gsettings schema/type + current value
only; UI labels unconfirmed, no new rules for these keys
(fresh measure).  Alarms EI check is backend contains
(hour 7, minute 0); EJ seeds one alarm dict (format
unprobed) and checks the list is empty.  Pack = DC
nav-graph pack unchanged.  Backend scoring, max 20 steps.
"""
from __future__ import annotations
import os, re, shlex
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-ej")
APP_PATTERNS = {
    "settings": ("gnome-control-center", "Settings", "設定"),
    "files": ("nautilus", "Files", "ファイル"),
    "calculator": ("gnome-calculator", "Calculator", "電卓"),
    "clocks": ("gnome-clocks", "org.gnome.clocks", "Clocks", "時計"),
}
TITLE_PATTERNS = {
    "settings": ("Settings", "設定", "Preferences", "キーボード"),
    "files": ("Files", "ファイル", "Preferences", "設定",
              "aios-unknown-ej"),
    "calculator": ("Calculator", "電卓", "Preferences", "設定"),
    "clocks": ("Clocks", "時計", "アラーム", "Alarm"),
}
APP_PROCESSES = {
    "settings": "gnome-control-center",
    "files": "nautilus",
    "calculator": "gnome-calculator",
    "clocks": "gnome-clocks",
}
_LAUNCH = {
    "settings": ("gnome-control-center",),
    "files": ("nautilus", TESTDIR),
    "calculator": ("gnome-calculator",),
    "clocks": ("gnome-clocks",),
}
_TARGET = {"settings": "Settings", "files": "Files",
            "calculator": "Calculator", "clocks": "Clocks"}
_ALARM_SEED = ("[{'name': <'Alarm'>, 'hour': <7>, 'minute': <0>, "
               "'days': <@ai []>, 'snooze-minutes': <10>, "
               "'ring-minutes': <5>, 'active': <true>}]")

def _alarm_present(schema, key):
    def check(s):
        got = s.get("gsettings", {}).get((schema, key)) or ""
        return bool(re.search(r"'hour': <7>", got)
                    and re.search(r"'minute': <0>", got))
    return check

_ROWS = [('settings-input-sources-us-layout', 'settings', 'org.gnome.desktop.input-sources', 'sources', "[('ibus', 'anthy'), ('xkb', 'us')]", "[('ibus', 'anthy')]", 'Add the English (US) keyboard layout to the input sources in the Settings keyboard preferences.', 'Remove the English (US) keyboard layout from the input sources in the Settings keyboard preferences.', ('keyboard', 'layout', 'input', 'source')), ('settings-xkb-compose-key', 'settings', 'org.gnome.desktop.input-sources', 'xkb-options', "['compose:ralt']", '@as []', 'Set the compose key to Right Alt in the Settings keyboard preferences.', 'Turn off the compose key in the Settings keyboard preferences.', ('compose', 'key')), ('files-visible-columns-type', 'files', 'org.gnome.nautilus.list-view', 'default-visible-columns', "['name', 'size', 'type', 'date_modified']", "['name', 'size', 'date_modified']", 'Add the Type column to the visible columns in the Files list view preferences.', 'Remove the Type column from the visible columns in the Files list view preferences.', ('type', 'column')), ('files-column-order-type-size', 'files', 'org.gnome.nautilus.list-view', 'default-column-order', "['name', 'type', 'size', 'owner', 'group', 'permissions', 'mime_type', 'where', 'date_modified', 'date_modified_with_time', 'date_accessed', 'date_created', 'recency', 'starred']", "['name', 'size', 'type', 'owner', 'group', 'permissions', 'mime_type', 'where', 'date_modified', 'date_modified_with_time', 'date_accessed', 'date_created', 'recency', 'starred']", 'Move the Type column before the Size column in the Files list view column order preferences.', 'Move the Size column before the Type column in the Files list view column order preferences.', ('column', 'order', 'type', 'size')), ('calculator-favorite-currencies-usd', 'calculator', 'org.gnome.calculator', 'favorite-currencies', "['USD']", '@as []', 'Add the US dollar (USD) to the favorite currencies in the Calculator preferences.', 'Remove the US dollar (USD) from the favorite currencies in the Calculator preferences.', ('favorite', 'currencies', 'usd', 'dollar')), ('clocks-alarms-0700', 'clocks', 'org.gnome.clocks', 'alarms', 'ALARM_PRESENT', '@aa{sv} []', 'Add an alarm for 7:00 in the Clocks alarm preferences.', 'Delete the 7:00 alarm in the Clocks alarm preferences.', ('alarm', '7:00')), ('calculator-source-units-radian', 'calculator', 'org.gnome.calculator', 'source-units', "['radian']", "['degree']", 'Set the converter source unit to radian in the Calculator preferences.', 'Set the converter source unit to degree in the Calculator preferences.', ('converter', 'source', 'unit')), ('shell-favorite-apps-weather', 'settings', 'org.gnome.shell', 'favorite-apps', "['org.mozilla.firefox.desktop', 'org.gnome.Calendar.desktop', 'org.gnome.Nautilus.desktop', 'org.gnome.Software.desktop', 'org.gnome.TextEditor.desktop', 'org.gnome.Calculator.desktop', 'vivaldi-stable.desktop', 'org.gnome.Weather.desktop']", "['org.mozilla.firefox.desktop', 'org.gnome.Calendar.desktop', 'org.gnome.Nautilus.desktop', 'org.gnome.Software.desktop', 'org.gnome.TextEditor.desktop', 'org.gnome.Calculator.desktop', 'vivaldi-stable.desktop']", 'Pin Weather to the dash favorites in the Settings preferences.', 'Unpin Weather from the dash favorites in the Settings preferences.', ('weather', 'favorite', 'dash', 'pin'))]
_WANT_IDX = 1

def _make(row):
    name, app, schema, key, ei, ej, p_ei, p_ej, toggle = row
    want = (ei, ej)[_WANT_IDX]
    reset_val = (ej, ei)[_WANT_IDX]
    if reset_val == "ALARM_PRESENT":
        reset_val = _ALARM_SEED
    reset = [f"gsettings set {schema} {key} "
             f"{shlex.quote(reset_val)}"]
    if app == "files":
        reset.insert(0, f"mkdir -p {TESTDIR}")
    if want == "ALARM_PRESENT":
        check = _alarm_present(schema, key)
    else:
        check = _gs(schema, key, want)
    return Tier1Task(
        f"{name}-{'add' if _WANT_IDX == 0 else 'remove'}",
        app, (p_ei, p_ej)[_WANT_IDX], tuple(reset),
        _LAUNCH[app], check, _TARGET[app], max_steps=20,
        target_labels=(_TARGET[app],), toggle_labels=toggle,
        app_patterns=APP_PATTERNS[app],
        title_patterns=TITLE_PATTERNS[app])

TASKS = [_make(r) for r in _ROWS]
GSETTINGS_KEYS = sorted({ (r[2], r[3]) for r in _ROWS })
FILES = []
