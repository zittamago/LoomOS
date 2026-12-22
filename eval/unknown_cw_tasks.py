"""Set CW: CU polarity, backend-named duplicate enable.

Shape-coverage retest, NOT fresh-key.  CU seam: rdp.enable
and vnc.enable are same-page duplicate generic keys; the
page-enable guard correctly declined both.  CW exercises
dconf-diff exploration: setup flips each chk row, diffs
candidate schemas, records explored_rows ("rdp enable" /
"vnc enable" -> observed tab/row labels), and the task
names the backend.  Backend scoring, max 20 steps.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-cw")
APP_PATTERNS = {
    "settings": ("gnome-control-center", "Settings", "設定"),
    "texteditor": ("gnome-text-editor", "テキストエディター",
                   "Text Editor"),
}
TITLE_PATTERNS = {
    "settings": ("Settings", "設定", "Preferences",
                 "リモートデスクトップ"),
    "texteditor": ("テキストエディター", "Text Editor",
                   "Preferences", "設定", "note-cw"),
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
        (f"mkdir -p {TESTDIR} && printf 'ab\\n' > {TESTDIR}/note-cw.txt",
         f"gsettings set {_EDIT} {key} "
         f"{'false' if want=='true' else 'true'}"),
        ("gnome-text-editor", f"{TESTDIR}/note-cw.txt"),
        _gs(_EDIT, key, want), "Text Editor",
        labels=("テキストエディター", "Text Editor"),
        toggle=tuple(key.split("-")))

def _s(name, schema, key, want, toggle):
    # Duplicate generic keys name their backend ("rdp
    # enable"); other keys keep the CU prompt shape.
    words = f"{toggle[1]} enable" if key == "enable" \
        else key.replace("-", " ")
    return _task(name, "settings",
        f"Turn {'on' if want=='true' else 'off'} "
        f"{words} in the Settings preferences.",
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
