"""Set CT: CR opposite polarity; no regression. Unknown-app set CT definitions (frozen 2026-12-19).

Shape-coverage retest, NOT fresh-key: CN fresh-pair tasks
at opposite polarity (movement countdown/notify,
media-handling automount, proxy.http enabled -- CN pack
entered the wrong subpage and dialog-row reveal churned
10x on renumbered bar ids) plus editor dialog rows
(show-map / highlight-current-line / spellcheck /
wrap-text).  Backend scoring (gsettings), deterministic
reset, max 20 steps.  Conditions: no-pack vs explore-pack.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-ct")
APP_PATTERNS = {
    "settings": ("gnome-control-center", "Settings", "設定"),
    "texteditor": ("gnome-text-editor", "テキストエディター",
                   "Text Editor"),
}
TITLE_PATTERNS = {
    "settings": ("Settings", "設定", "Preferences",
                 "リモートデスクトップ"),
    "texteditor": ("テキストエディター", "Text Editor",
                   "Preferences", "設定", "note-ct"),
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
        (f"mkdir -p {TESTDIR} && printf 'ab\\n' > {TESTDIR}/note-ct.txt",
         f"gsettings set {_EDIT} {key} "
         f"{'false' if want=='true' else 'true'}"),
        ("gnome-text-editor", f"{TESTDIR}/note-ct.txt"),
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
    _s("settings-movement-countdown-off",
       "org.gnome.desktop.break-reminders.movement",
       "countdown", "false", ("countdown",)),
    _s("settings-movement-notify-on",
       "org.gnome.desktop.break-reminders.movement",
       "notify", "true", ("notify",)),
    _s("settings-automount-on",
       "org.gnome.desktop.media-handling",
       "automount", "true", ("automount",)),
    _s("settings-proxy-http-enabled-off",
       "org.gnome.system.proxy.http",
       "enabled", "false", ("enabled", "proxy")),
    _e("show-map", "false"),
    _e("highlight-current-line", "false"),
    _e("spellcheck", "false"),
    _e("wrap-text", "false"),
]
GSETTINGS_KEYS = sorted({
    ("org.gnome.desktop.break-reminders.movement", "countdown"),
    ("org.gnome.desktop.break-reminders.movement", "notify"),
    ("org.gnome.desktop.media-handling", "automount"),
    ("org.gnome.system.proxy.http", "enabled"),
    (_EDIT, "show-map"),
    (_EDIT, "highlight-current-line"),
    (_EDIT, "spellcheck"),
    (_EDIT, "wrap-text"),
})
FILES = []
