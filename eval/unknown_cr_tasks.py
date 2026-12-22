"""Unknown-app set CR definitions (frozen 2026-12-19).

Shape-coverage retest, NOT fresh-key: CP tasks at opposite
polarity (movement countdown/notify, automount, proxy.http
enabled -- CP Settings tasks burned 20 rule steps without
reaching the row) plus editor dialog rows.  CQ host-panel
identification applies to subpage claims; CR checks no
regression on panel-claim tasks.  Backend scoring
(gsettings), deterministic reset, max 20 steps.
Conditions: no-pack vs explore-pack.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-cr")
APP_PATTERNS = {
    "settings": ("gnome-control-center", "Settings", "設定"),
    "texteditor": ("gnome-text-editor", "テキストエディター",
                   "Text Editor"),
}
TITLE_PATTERNS = {
    "settings": ("Settings", "設定", "Preferences",
                 "リモートデスクトップ"),
    "texteditor": ("テキストエディター", "Text Editor",
                   "Preferences", "設定", "note-cr"),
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
        (f"mkdir -p {TESTDIR} && printf 'ab\\n' > {TESTDIR}/note-cr.txt",
         f"gsettings set {_EDIT} {key} "
         f"{'false' if want=='true' else 'true'}"),
        ("gnome-text-editor", f"{TESTDIR}/note-cr.txt"),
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
    _s("settings-movement-countdown-on",
       "org.gnome.desktop.break-reminders.movement",
       "countdown", "true", ("countdown",)),
    _s("settings-movement-notify-off",
       "org.gnome.desktop.break-reminders.movement",
       "notify", "false", ("notify",)),
    _s("settings-automount-off",
       "org.gnome.desktop.media-handling",
       "automount", "false", ("automount",)),
    _s("settings-proxy-http-enabled-on",
       "org.gnome.system.proxy.http",
       "enabled", "true", ("enabled", "proxy")),
    _e("show-map", "true"),
    _e("highlight-current-line", "true"),
    _e("spellcheck", "true"),
    _e("wrap-text", "true"),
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
