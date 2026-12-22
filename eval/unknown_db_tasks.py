"""Set DB: Text Editor dialog rows, L2-pruning seam.

Shape-coverage retest, NOT fresh-key.  CY/CZ editor rows
failed both conditions (L2-pruning / on-screen not
pressable) while remote keys closed via absence/native.
DB isolates 8 editor preference rows in one polarity;
DB is the opposite.  Backend scoring, max 20 steps.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-db")
APP_PATTERNS = {
    "settings": ("gnome-control-center", "Settings", "設定"),
    "texteditor": ("gnome-text-editor", "テキストエディター",
                   "Text Editor"),
}
TITLE_PATTERNS = {
    "settings": ("Settings", "設定", "Preferences",
                 "リモートデスクトップ"),
    "texteditor": ("テキストエディター", "Text Editor",
                   "Preferences", "設定", "note-db"),
}
APP_PROCESSES = {
    "settings": "gnome-control-center",
    "texteditor": "gnome-text-editor",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_EDIT = "org.gnome.TextEditor"
_RDP = "org.gnome.desktop.remote-desktop.rdp"
_VNC = "org.gnome.desktop.remote-desktop.vnc"
def _e(key, want):
    return _task(f"texteditor-{key}-{'on' if want=='true' else 'off'}",
        "texteditor",
        f"Turn {'on' if want=='true' else 'off'} "
        f"{key.replace('-', ' ')} in the Text Editor preferences.",
        (f"mkdir -p {TESTDIR} && printf 'ab\\n' > {TESTDIR}/note-db.txt",
         f"gsettings set {_EDIT} {key} "
         f"{'false' if want=='true' else 'true'}"),
        ("gnome-text-editor", f"{TESTDIR}/note-db.txt"),
        _gs(_EDIT, key, want), "Text Editor",
        labels=("テキストエディター", "Text Editor"),
        toggle=tuple(key.split("-")))

def _s(name, schema, key, want, toggle):
    # Every remote key names its backend ("vnc enable",
    # "rdp negotiate port"): absence negative_rows are
    # backend-qualified (set CY).
    words = f"{toggle[-1]} " + key.replace("-", " ")
    return _task(name, "settings",
        f"Turn {'on' if want=='true' else 'off'} "
        f"{words} in the Settings preferences.",
        (f"gsettings set {schema} {key} "
         f"{'false' if want=='true' else 'true'}",),
        ("gnome-control-center",),
        _gs(schema, key, want), "Settings",
        labels=("Settings",), toggle=toggle)

TASKS = [
    _e("show-grid", "false"),
    _e("enable-snippets", "false"),
    _e("highlight-matching-brackets", "true"),
    _e("use-system-font", "true"),
    _e("show-map", "false"),
    _e("highlight-current-line", "false"),
    _e("spellcheck", "false"),
    _e("wrap-text", "false"),
]
GSETTINGS_KEYS = sorted({(_EDIT, k) for k in [
    "show-grid",
    "enable-snippets",
    "highlight-matching-brackets",
    "use-system-font",
    "show-map",
    "highlight-current-line",
    "spellcheck",
    "wrap-text",
]})
FILES = []
