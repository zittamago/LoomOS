"""Set EN: spinbutton / numeric-entry shape (new shape).

Fresh integer-valued keys, EN = inverse polarity
(EM/EN inverse values).  Not bool/enum-combo/slider/
string/keybinding/list/color: the GUI shape is a
spinbutton or numeric entry row where an exact integer
must be entered or stepped to.  Pre-freeze check was
gsettings schema/type/range + current value only; UI
labels unconfirmed, no new rules for these keys
(fresh measure).  Backend scoring normalizes the
uint32 prefix gsettings prints for lock-delay.
Pack = DC nav-graph pack unchanged.  Max 20 steps.
"""
from __future__ import annotations
import os, re, shlex
from tier1_tasks import Tier1Task

TESTDIR = os.path.expanduser("~/aios-unknown-en")
APP_PATTERNS = {
    "settings": ("gnome-control-center", "Settings", "設定"),
    "sysmon": ("gnome-system-monitor", "System Monitor",
               "システムモニター"),
    "calculator": ("gnome-calculator", "Calculator", "電卓"),
    "texteditor": ("gnome-text-editor", "テキストエディター",
                   "Text Editor"),
}
TITLE_PATTERNS = {
    "settings": ("Settings", "設定", "Preferences", "マウス",
                 "プライバシー", "マルチタスク"),
    "sysmon": ("System Monitor", "システムモニター",
               "Preferences", "設定"),
    "calculator": ("Calculator", "電卓", "Preferences", "設定"),
    "texteditor": ("テキストエディター", "Text Editor",
                   "Preferences", "設定", "note-en"),
}
APP_PROCESSES = {
    "settings": "gnome-control-center",
    "sysmon": "gnome-system-monitor",
    "calculator": "gnome-calculator",
    "texteditor": "gnome-text-editor",
}
_LAUNCH = {
    "settings": ("gnome-control-center",),
    "sysmon": ("gnome-system-monitor",),
    "calculator": ("gnome-calculator",),
    "texteditor": ("gnome-text-editor", TESTDIR + "/note-en.txt"),
}
_TARGET = {"settings": "Settings", "sysmon": "System Monitor",
            "calculator": "Calculator", "texteditor": "Text Editor"}

def _int(schema, key, want):
    def check(s):
        got = s.get("gsettings", {}).get((schema, key)) or ""
        got = re.sub(r"^u?int(32|64)\s+", "", got.strip())
        return got == want
    return check

_ROWS = [('settings-double-click', 'settings', 'org.gnome.desktop.peripherals.mouse', 'double-click', '400', '1000', 'Set the double-click timeout to 400 milliseconds in the Settings mouse preferences.', 'Set the double-click timeout to 1000 milliseconds in the Settings mouse preferences.', ('double', 'click', 'timeout')), ('settings-drag-threshold', 'settings', 'org.gnome.desktop.peripherals.mouse', 'drag-threshold', '16', '8', 'Set the drag threshold to 16 pixels in the Settings mouse preferences.', 'Set the drag threshold to 8 pixels in the Settings mouse preferences.', ('drag', 'threshold')), ('settings-num-workspaces', 'settings', 'org.gnome.desktop.wm.preferences', 'num-workspaces', '6', '4', 'Set the number of workspaces to 6 in the Settings multitasking preferences.', 'Set the number of workspaces to 4 in the Settings multitasking preferences.', ('workspaces', 'number')), ('settings-lock-delay', 'settings', 'org.gnome.desktop.screensaver', 'lock-delay', '300', '0', 'Set the screen lock delay to 300 seconds in the Settings privacy preferences.', 'Set the screen lock delay to 0 seconds in the Settings privacy preferences.', ('lock', 'delay', 'screen')), ('sysmon-update-interval', 'sysmon', 'org.gnome.gnome-system-monitor', 'update-interval', '5000', '3000', 'Set the update interval to 5000 milliseconds in the System Monitor preferences.', 'Set the update interval to 3000 milliseconds in the System Monitor preferences.', ('update', 'interval')), ('sysmon-graph-update-interval', 'sysmon', 'org.gnome.gnome-system-monitor', 'graph-update-interval', '2000', '1000', 'Set the graph update interval to 2000 milliseconds in the System Monitor preferences.', 'Set the graph update interval to 1000 milliseconds in the System Monitor preferences.', ('graph', 'update', 'interval')), ('calculator-accuracy', 'calculator', 'org.gnome.calculator', 'accuracy', '12', '9', 'Set the accuracy to 12 decimal places in the Calculator preferences.', 'Set the accuracy to 9 decimal places in the Calculator preferences.', ('accuracy', 'decimal')), ('editor-indent-width', 'texteditor', 'org.gnome.TextEditor', 'indent-width', '4', '8', 'Set the indent width to 4 in the Text Editor preferences.', 'Set the indent width to 8 in the Text Editor preferences.', ('indent', 'width'))]
_WANT_IDX = 1

def _make(row):
    name, app, schema, key, em, en, p_em, p_en, toggle = row
    want = (em, en)[_WANT_IDX]
    reset_val = (en, em)[_WANT_IDX]
    reset = [f"gsettings set {schema} {key} "
             f"{shlex.quote(reset_val)}"]
    if app == "texteditor":
        reset.insert(0, f"mkdir -p {TESTDIR} && "
                     f"printf 'ab\\n' > {TESTDIR}/note-en.txt")
    return Tier1Task(
        f"{name}-{'a' if _WANT_IDX == 0 else 'b'}",
        app, (p_em, p_en)[_WANT_IDX], tuple(reset),
        _LAUNCH[app], _int(schema, key, want),
        _TARGET[app], max_steps=20,
        target_labels=(_TARGET[app],), toggle_labels=toggle,
        app_patterns=APP_PATTERNS[app],
        title_patterns=TITLE_PATTERNS[app])

TASKS = [_make(r) for r in _ROWS]
GSETTINGS_KEYS = sorted({ (r[2], r[3]) for r in _ROWS })
FILES = []
