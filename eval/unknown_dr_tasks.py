"""Set DR: new task shapes (non-bool) arrival/selection.

New-shape set, NOT bool toggles: enum combo/radio selection,
numeric spin entry and slider/spin value setting across Text
Editor, Files and Settings.  reverse-value polarity; the other set is
the reverse value for every key.  Same 8 keys/values as DM/DN (shape retest, NOT
fresh-key): value-wall fixes (week-start datetime panel route,
sort-menu decline as per-folder metadata, sel popover
re-read + window activation) measured against DO/DP.  Pack
condition = DC nav-graph pack unchanged (arrival aid only;
it records no enum/numeric rows), no-pack has no pack.
Backend scoring, max 20 steps.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-dr")
APP_PATTERNS = {
    "settings": ("gnome-control-center", "Settings", "設定"),
    "texteditor": ("gnome-text-editor", "テキストエディター",
                   "Text Editor"),
    "files": ("nautilus", "Files", "ファイル"),
}
TITLE_PATTERNS = {
    "settings": ("Settings", "設定", "Preferences",
                 "アクセシビリティ", "システム", "日付と時刻"),
    "texteditor": ("テキストエディター", "Text Editor",
                   "Preferences", "設定", "note-dr"),
    "files": ("Files", "ファイル", "Preferences", "設定",
              "aios-unknown-dr"),
}
APP_PROCESSES = {
    "settings": "gnome-control-center",
    "texteditor": "gnome-text-editor",
    "files": "nautilus",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

# (name, app, schema, key, dm_want, dn_want, prompt_words, toggle)
_ROWS = [
    ("editor-indent-style", "texteditor", "org.gnome.TextEditor",
     "indent-style", "'space'", "'tab'",
     "indent style to {v} in the Text Editor preferences",
     ("indent", "style")),
    ("editor-tab-width", "texteditor", "org.gnome.TextEditor",
     "tab-width", "uint32 8", "uint32 4",
     "tab width to {v} in the Text Editor preferences",
     ("tab", "width")),
    ("editor-line-height", "texteditor", "org.gnome.TextEditor",
     "line-height", "1.5", "1.2",
     "line height to {v} in the Text Editor preferences",
     ("line", "height")),
    ("files-default-folder-viewer", "files",
     "org.gnome.nautilus.preferences", "default-folder-viewer",
     "'icon-view'", "'list-view'",
     "default folder viewer to {v} in the Files preferences",
     ("default", "folder", "viewer")),
    ("files-default-sort-order", "files",
     "org.gnome.nautilus.preferences", "default-sort-order",
     "'size'", "'name'",
     "default sort order to {v} in the Files preferences",
     ("default", "sort", "order")),
    ("settings-cursor-size", "settings",
     "org.gnome.desktop.interface", "cursor-size", "48", "24",
     "cursor size to {v} in the Settings accessibility preferences",
     ("cursor", "size")),
    ("settings-week-start-day", "settings",
     "org.gnome.desktop.calendar", "week-start-day",
     "'monday'", "'sunday'",
     "week start day to {v} in the Settings preferences",
     ("week", "start", "day")),
    ("settings-mag-factor", "settings",
     "org.gnome.desktop.a11y.magnifier", "mag-factor",
     "3.0", "2.0",
     "magnifier zoom factor to {v} in the Settings accessibility preferences",
     ("mag", "factor")),
]
_WANT_IDX = 1
_LAUNCH = {
    "settings": ("gnome-control-center",),
    "texteditor": ("gnome-text-editor", TESTDIR + "/note-dr.txt"),
    "files": ("nautilus", TESTDIR),
}
_TARGET = {"settings": "Settings", "texteditor": "Text Editor",
            "files": "Files"}

def _make(row):
    name, app, schema, key, dm, dn, words, toggle = row
    want = (dm, dn)[_WANT_IDX]
    reset_val = (dn, dm)[_WANT_IDX]
    shown = want.strip("'").replace("uint32 ", "")
    reset = [f"gsettings set {schema} {key} {reset_val}"]
    if app in ("texteditor", "files"):
        reset.insert(0, f"mkdir -p {TESTDIR} && "
                        f"printf 'ab\\n' > {TESTDIR}/note-dr.txt")
    return _task(f"{name}-{shown}", app,
                 "Set the " + words.format(v=shown) + ".",
                 tuple(reset), _LAUNCH[app],
                 _gs(schema, key, want), _TARGET[app],
                 labels=(_TARGET[app],), toggle=toggle)

TASKS = [_make(r) for r in _ROWS]
GSETTINGS_KEYS = sorted({(r[2], r[3]) for r in _ROWS})
FILES = []
