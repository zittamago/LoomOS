"""Unknown-app set BE definitions (frozen 2026-12-18).

Post-BD shapes: readiness vs dialog-negative ownership,
gtk-action seed for main-window apps, GtkNotebook interior
observation.  4 fresh notebook keys (Anthy/Chewing x2) +
Calendar window-maximized negative + 3 main-window
polarity-flip shape-coverage tasks (Contacts/Web/Maps,
keys seen in earlier sets, polarity flipped) where the
pack carries a probe-verified gtk-action seed.  Backend
scoring (gsettings), deterministic reset, max 20 steps.
Conditions: no-pack vs explore-pack.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-be")
APP_PATTERNS = {
    "calendar": ("gnome-calendar", "Calendar", "カレンダー"),
    "contacts": ("gnome-contacts", "Contacts", "連絡先"),
    "epiphany": ("epiphany", "Web", "ウェブ"),
    "maps": ("gnome-maps", "Maps", "マップ"),
    "anthy": ("ibus-setup-anthy", "IBus Anthy Setup", "Anthy"),
    "chewing": ("ibus-setup-chewing",
                "IBus Chewing Preferences", "Chewing"),
}
TITLE_PATTERNS = {
    "calendar": ("Calendar", "カレンダー", "Preferences", "設定"),
    "contacts": ("Contacts", "連絡先", "Preferences", "設定"),
    "epiphany": ("Web", "ウェブ", "Preferences", "設定"),
    "maps": ("Maps", "マップ", "Preferences", "設定"),
    "anthy": ("IBus Anthy Setup", "Anthy", "Preferences", "設定"),
    "chewing": ("IBus Chewing Preferences", "Chewing",
                "Preferences", "設定"),
}
APP_PROCESSES = {
    "calendar": "gnome-calendar",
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

_CAL = "org.gnome.calendar"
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
    _t("calendar-window-maximized-on", "calendar", _CAL,
       "window-maximized", "true", ("gnome-calendar",),
       "Calendar"),
    _t("contacts-window-fullscreen-off", "contacts", _CONTACTS,
       "window-fullscreen", "false", ("gnome-contacts",),
       "Contacts"),
    _t("epiphany-bottom-url-bar-on", "epiphany", _EPIPUI,
       "bottom-url-bar", "true", ("epiphany",), "Web"),
    _t("maps-show-location-marker-off", "maps", _MAPS,
       "show-location-marker", "false",
       ("gapplication", "launch", "org.gnome.Maps"), "Maps"),
    _t("anthy-half-width-symbol-on", "anthy", _ANTHY,
       "half-width-symbol", "true",
       ("/usr/libexec/ibus-setup-anthy",), "IBus Anthy Setup"),
    _t("chewing-plain-zhuyin-on", "chewing", _CHEWING,
       "plain-zhuyin", "true",
       ("/usr/libexec/ibus-setup-chewing",),
       "IBus Chewing Preferences"),
    _t("anthy-show-segment-mode-on", "anthy", _ANTHY,
       "show-segment-mode", "true",
       ("/usr/libexec/ibus-setup-anthy",), "IBus Anthy Setup"),
    _t("chewing-esc-clean-all-buf-on", "chewing", _CHEWING,
       "esc-clean-all-buf", "true",
       ("/usr/libexec/ibus-setup-chewing",),
       "IBus Chewing Preferences"),
]
GSETTINGS_KEYS = sorted({
    (_CAL, "window-maximized"),
    (_CONTACTS, "window-fullscreen"),
    (_EPIPUI, "bottom-url-bar"),
    (_MAPS, "show-location-marker"),
    (_ANTHY, "half-width-symbol"),
    (_CHEWING, "plain-zhuyin"),
    (_ANTHY, "show-segment-mode"),
    (_CHEWING, "esc-clean-all-buf"),
})
FILES = []
