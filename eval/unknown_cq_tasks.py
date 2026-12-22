"""Unknown-app set CQ definitions (frozen 2026-12-19).

Shape-coverage retest, NOT fresh-key: CO tasks at opposite
polarity.  CO claim-label search did not jump to the
subpage/host panel and reveal+explore could not cross the
sidebar fold; CQ exercises host-panel identification
(リモートデスクトップ -> システム) via negotiate-port /
view-only / rdp enable / vnc enable, plus editor rows.
Backend scoring (gsettings), deterministic reset, max 20
steps.  Conditions: no-pack vs explore-pack.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-cq")
APP_PATTERNS = {
    "settings": ("gnome-control-center", "Settings", "設定"),
    "texteditor": ("gnome-text-editor", "テキストエディター",
                   "Text Editor"),
}
TITLE_PATTERNS = {
    "settings": ("Settings", "設定", "Preferences",
                 "リモートデスクトップ"),
    "texteditor": ("テキストエディター", "Text Editor",
                   "Preferences", "設定", "note-cq"),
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
        (f"mkdir -p {TESTDIR} && printf 'ab\\n' > {TESTDIR}/note-cq.txt",
         f"gsettings set {_EDIT} {key} "
         f"{'false' if want=='true' else 'true'}"),
        ("gnome-text-editor", f"{TESTDIR}/note-cq.txt"),
        _gs(_EDIT, key, want), "Text Editor",
        labels=("テキストエディター", "Text Editor"),
        toggle=tuple(key.split("-")))

def _s(name, schema, key, want, toggle):
    return _task(name, "settings",
        f"Turn {'on' if want=='true' else 'off'} "
        f"{key.replace('-', ' ')} in the Settings preferences.",
        (f"gsettings set {schema} {key} "
         f"{'false' if want=='true' else 'true'}",),
        ("gnome-control-center",),
        _gs(schema, key, want), "Settings",
        labels=("Settings",), toggle=toggle)

TASKS = [
    _s("settings-negotiate-port-off", _RDP,
       "negotiate-port", "false", ("negotiate", "port")),
    _s("settings-view-only-on", _RDP,
       "view-only", "true", ("view", "only")),
    _s("settings-rdp-enable-on", _RDP,
       "enable", "true", ("enable", "rdp")),
    _s("settings-vnc-enable-on", _VNC,
       "enable", "true", ("enable", "vnc")),
    _e("show-grid", "true"),
    _e("enable-snippets", "true"),
    _e("highlight-matching-brackets", "false"),
    _e("use-system-font", "false"),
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
