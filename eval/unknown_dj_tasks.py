"""Set DJ: L0 nav-graph arrival (Settings subpage + editor rows).

Shape-coverage retest, NOT fresh-key: rdp enable (CW/CY),
a11y keyboard subpage rows (CA/BZ typing seam) and Text
Editor rows (DA/DB) reused in one polarity; DI is the
opposite.  Held-chord (600ms) mnemonic proof rerun of DH/DG polarity
(off polarity starts slowkeys ON; instant chord was rejected
inside slowkeys-delay, held 600ms chord is the fix under test). Pack condition =
nav-graph pack only (setup probe materialized all panels,
flip-diff recorded routes);
no-pack condition has no pack.  Backend scoring, max 20.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-dj")
APP_PATTERNS = {
    "settings": ("gnome-control-center", "Settings", "設定"),
    "texteditor": ("gnome-text-editor", "テキストエディター",
                   "Text Editor"),
}
TITLE_PATTERNS = {
    "settings": ("Settings", "設定", "Preferences",
                 "リモートデスクトップ", "タイピング",
                 "システム", "アクセシビリティ"),
    "texteditor": ("テキストエディター", "Text Editor",
                   "Preferences", "設定", "note-dj"),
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
_KBD = "org.gnome.desktop.a11y.keyboard"
def _e(key, want):
    return _task(f"texteditor-{key}-{'on' if want=='true' else 'off'}",
        "texteditor",
        f"Turn {'on' if want=='true' else 'off'} "
        f"{key.replace('-', ' ')} in the Text Editor preferences.",
        (f"mkdir -p {TESTDIR} && printf 'ab\\n' > {TESTDIR}/note-dj.txt",
         f"gsettings set {_EDIT} {key} "
         f"{'false' if want=='true' else 'true'}"),
        ("gnome-text-editor", f"{TESTDIR}/note-dj.txt"),
        _gs(_EDIT, key, want), "Text Editor",
        labels=("テキストエディター", "Text Editor"),
        toggle=tuple(key.split("-")))

def _s(name, schema, key, want, words, toggle):
    return _task(name, "settings",
        f"Turn {'on' if want=='true' else 'off'} "
        f"{words} in the Settings preferences.",
        (f"gsettings set {schema} {key} "
         f"{'false' if want=='true' else 'true'}",),
        ("gnome-control-center",),
        _gs(schema, key, want), "Settings",
        labels=("Settings",), toggle=toggle)

TASKS = [
    _s("settings-rdp-enable-off", _RDP, "enable", "false",
       "rdp enable", ("enable", "rdp")),
    _s("settings-bouncekeys-enable-off", _KBD,
       "bouncekeys-enable", "false", "bouncekeys enable",
       ("bouncekeys", "enable")),
    _s("settings-stickykeys-enable-off", _KBD,
       "stickykeys-enable", "false", "stickykeys enable",
       ("stickykeys", "enable")),
    _s("settings-slowkeys-enable-off", _KBD,
       "slowkeys-enable", "false", "slowkeys enable",
       ("slowkeys", "enable")),
    _e("show-grid", "false"),
    _e("enable-snippets", "false"),
    _e("show-map", "false"),
    _e("wrap-text", "false"),
]
GSETTINGS_KEYS = sorted({
    (_RDP, "enable"),
    (_KBD, "bouncekeys-enable"),
    (_KBD, "stickykeys-enable"),
    (_KBD, "slowkeys-enable"),
    (_EDIT, "show-grid"),
    (_EDIT, "enable-snippets"),
    (_EDIT, "show-map"),
    (_EDIT, "wrap-text"),
})
FILES = []
