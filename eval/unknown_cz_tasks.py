"""Set CZ: CX polarity, backend-named remote keys.

Shape-coverage retest, NOT fresh-key.  CW seam: vnc.enable /
rdp.negotiate-port / rdp.view-only have no chk row on either
remote-desktop tab, so exploration recorded nothing and
runtime hunted nonexistent rows.  CY adds absence-confirmed
negative_rows (arrival proof + full tab scan + accounted
incidents + bool/writable/not-denied) with backend-qualified
keys; every remote task names its backend.  Backend
scoring, max 20 steps.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-cz")
APP_PATTERNS = {
    "settings": ("gnome-control-center", "Settings", "設定"),
    "texteditor": ("gnome-text-editor", "テキストエディター",
                   "Text Editor"),
}
TITLE_PATTERNS = {
    "settings": ("Settings", "設定", "Preferences",
                 "リモートデスクトップ"),
    "texteditor": ("テキストエディター", "Text Editor",
                   "Preferences", "設定", "note-cz"),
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
        (f"mkdir -p {TESTDIR} && printf 'ab\\n' > {TESTDIR}/note-cz.txt",
         f"gsettings set {_EDIT} {key} "
         f"{'false' if want=='true' else 'true'}"),
        ("gnome-text-editor", f"{TESTDIR}/note-cz.txt"),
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
    _s("settings-negotiate-port-on", _RDP,
       "negotiate-port", "true", ("negotiate", "port", "rdp")),
    _s("settings-view-only-off", _RDP,
       "view-only", "false", ("view", "only", "rdp")),
    _s("settings-rdp-enable-off", _RDP,
       "enable", "false", ("enable", "rdp")),
    _s("settings-vnc-enable-off", _VNC,
       "enable", "false", ("enable", "vnc")),
    _e("show-grid", "false"),
    _e("enable-snippets", "false"),
    _e("highlight-matching-brackets", "true"),
    _e("use-system-font", "true"),
]
GSETTINGS_KEYS = sorted({
    (_RDP, "negotiate-port"),
    (_RDP, "view-only"),
    (_RDP, "enable"),
    (_VNC, "enable"),
    (_EDIT, "show-grid"),
    (_EDIT, "enable-snippets"),
    (_EDIT, "highlight-matching-brackets"),
    (_EDIT, "use-system-font"),
})
FILES = []
