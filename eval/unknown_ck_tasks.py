"""Unknown-app set CK definitions (frozen 2026-12-19).

Shape-coverage retest of the CK seams, NOT fresh-key:
negotiate-port (CI raw-only in remote-desktop subpage),
enable-snippets / highlight-matching-brackets / show-grid
(CJ L2-pruning), show-map (CJ dialog-row flip, aid vs label
attribution now recorded in trajectory), plus Text Editor
show-right-margin / auto-indent / use-system-font.
Backend scoring (gsettings), deterministic reset, max 20
steps.  Conditions: no-pack vs explore-pack.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-ck")
APP_PATTERNS = {
    "settings": ("gnome-control-center", "Settings", "設定"),
    "texteditor": ("gnome-text-editor", "テキストエディター",
                   "Text Editor"),
}
TITLE_PATTERNS = {
    "settings": ("Settings", "設定", "Preferences",
                 "リモートデスクトップ"),
    "texteditor": ("テキストエディター", "Text Editor",
                   "Preferences", "設定", "note-ck"),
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
def _e(key, want):
    return _task(f"texteditor-{key}-{'on' if want=='true' else 'off'}",
        "texteditor",
        f"Turn {'on' if want=='true' else 'off'} "
        f"{key.replace('-', ' ')} in the Text Editor preferences.",
        (f"mkdir -p {TESTDIR} && printf 'ab\\n' > {TESTDIR}/note-ck.txt",
         f"gsettings set {_EDIT} {key} "
         f"{'false' if want=='true' else 'true'}"),
        ("gnome-text-editor", f"{TESTDIR}/note-ck.txt"),
        _gs(_EDIT, key, want), "Text Editor",
        labels=("テキストエディター", "Text Editor"),
        toggle=tuple(key.split("-")))

TASKS = [
    _task("settings-negotiate-port-off", "settings",
        "Turn off negotiate port in the Settings preferences.",
        (f"gsettings set {_RDP} negotiate-port true",),
        ("gnome-control-center",),
        _gs(_RDP, "negotiate-port", "false"), "Settings",
        labels=("Settings",), toggle=("negotiate", "port")),
    _e("enable-snippets", "true"),
    _e("highlight-matching-brackets", "false"),
    _e("show-grid", "true"),
    _e("show-map", "true"),
    _e("show-right-margin", "true"),
    _e("auto-indent", "false"),
    _e("use-system-font", "false"),
]
GSETTINGS_KEYS = sorted({
    (_RDP, "negotiate-port"),
    (_EDIT, "enable-snippets"),
    (_EDIT, "highlight-matching-brackets"),
    (_EDIT, "show-grid"),
    (_EDIT, "show-map"),
    (_EDIT, "show-right-margin"),
    (_EDIT, "auto-indent"),
    (_EDIT, "use-system-font"),
})
FILES = []
