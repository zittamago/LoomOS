"""Unknown-app set BF definitions (frozen 2026-12-18).

Post-BE shapes: empty-snapshot app identification (seed /
negative proof from application identity when no window
title is observed) and GtkNotebook tab press verification
(selected/focused readback, select_child / focus+Space
fallback, unverified press raises).  5 fresh notebook keys
(Anthy x2, Chewing x3) + Contacts window-maximized negative
(fresh) + 2 main-window polarity-flip shape-coverage tasks
(Web expand-tabs-bar, Maps window-maximized; keys seen in
earlier sets, polarity flipped) where the pack carries a
probe-verified gtk-action seed / negative map.  Chosen from
.desktop names + gsettings key names only, type-b
probe-verified on dynabook.  Backend scoring (gsettings),
deterministic reset, max 20 steps.  Conditions: no-pack vs
explore-pack.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-bf")
APP_PATTERNS = {
    "contacts": ("gnome-contacts", "Contacts", "連絡先"),
    "epiphany": ("epiphany", "Web", "ウェブ"),
    "maps": ("gnome-maps", "Maps", "マップ"),
    "anthy": ("ibus-setup-anthy", "IBus Anthy Setup", "Anthy"),
    "chewing": ("ibus-setup-chewing",
                "IBus Chewing Preferences", "Chewing"),
}
TITLE_PATTERNS = {
    "contacts": ("Contacts", "連絡先", "Preferences", "設定"),
    "epiphany": ("Web", "ウェブ", "Preferences", "設定"),
    "maps": ("Maps", "マップ", "Preferences", "設定"),
    "anthy": ("IBus Anthy Setup", "Anthy", "Preferences", "設定"),
    "chewing": ("IBus Chewing Preferences", "Chewing",
                "Preferences", "設定"),
}
APP_PROCESSES = {
    "contacts": "gnome-contacts",
    "epiphany": "epiphany",
    "maps": "gnome-maps",
    "anthy": "ibus-anthy/setup/main.py",
    "chewing": "ibus-setup-chewing",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_CONTACTS = "org.gnome.Contacts"
_EPIPUI = "org.gnome.Epiphany.ui"
_MAPS = "org.gnome.Maps"
_ANTHY = "org.freedesktop.ibus.engine.anthy.common"
_CHEWING = "org.freedesktop.IBus.Chewing"

def _t(name, app, schema, key, want, launch, target):
    return _task(name, app,
        f"Turn {'on' if want=='true' else 'off'} "
        f"{key.replace('-', ' ')} in the {target} preferences.",
        (f"gsettings set {schema} {key} "
         f"{'false' if want=='true' else 'true'}",),
        launch, _gs(schema, key, want), target,
        labels=(target,), toggle=tuple(key.split("-")))

TASKS = [
    _t("epiphany-expand-tabs-bar-on", "epiphany", _EPIPUI,
       "expand-tabs-bar", "true", ("epiphany",), "Web"),
    _t("maps-window-maximized-off", "maps", _MAPS,
       "window-maximized", "false",
       ("gapplication", "launch", "org.gnome.Maps"), "Maps"),
    _t("contacts-window-maximized-on", "contacts", _CONTACTS,
       "window-maximized", "true", ("gnome-contacts",),
       "Contacts"),
    _t("anthy-show-input-mode-on", "anthy", _ANTHY,
       "show-input-mode", "true",
       ("/usr/libexec/ibus-setup-anthy",), "IBus Anthy Setup"),
    _t("chewing-auto-shift-cur-on", "chewing", _CHEWING,
       "auto-shift-cur", "true",
       ("/usr/libexec/ibus-setup-chewing",),
       "IBus Chewing Preferences"),
    _t("anthy-show-typing-method-on", "anthy", _ANTHY,
       "show-typing-method", "true",
       ("/usr/libexec/ibus-setup-anthy",), "IBus Anthy Setup"),
    _t("chewing-clean-buffer-focus-out-on", "chewing",
       _CHEWING, "clean-buffer-focus-out", "true",
       ("/usr/libexec/ibus-setup-chewing",),
       "IBus Chewing Preferences"),
    _t("chewing-show-systray-on", "chewing", _CHEWING,
       "show-systray", "true",
       ("/usr/libexec/ibus-setup-chewing",),
       "IBus Chewing Preferences"),
]
GSETTINGS_KEYS = sorted({
    (_EPIPUI, "expand-tabs-bar"),
    (_MAPS, "window-maximized"),
    (_CONTACTS, "window-maximized"),
    (_ANTHY, "show-input-mode"),
    (_CHEWING, "auto-shift-cur"),
    (_ANTHY, "show-typing-method"),
    (_CHEWING, "clean-buffer-focus-out"),
    (_CHEWING, "show-systray"),
})
FILES = []
