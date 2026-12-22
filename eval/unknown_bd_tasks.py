"""Unknown-app set BD definitions (frozen 2026-12-18).

Mixed-family main-window arrival set (post-BC): 8 fresh
bool keys across 8 families, launched from the app main
window where the app has one (Contacts, Web, Disks,
IBus Setup) and from the standalone setup entry where it
does not (Typing Booster, Anthy, Chewing, LibPinyin).
Chosen from .desktop names + gsettings schema key names
only; no UI labels viewed before freeze; all 8 keys
type-b probe-verified on dynabook.  BD checks whether
the BC seams (pack window-hint dialog proof, dialog-row
sibling guard, ja .mo summary normalization, below-fold
mid-stop reveal) plus row-map/negative-map generalize
across families when arrival starts at the main window,
not inside a preferences dialog.  Backend scoring
(gsettings), deterministic reset, max 20 steps.
Conditions: no-pack vs explore-pack (setup probe pack:
gschema/.mo dialog_pages rows/negative_rows with window
hint).
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-bd")
APP_PATTERNS = {
    "contacts": ("gnome-contacts", "Contacts", "連絡先"),
    "epiphany": ("epiphany", "Web", "ウェブ"),
    "disks": ("gnome-disks", "Disks", "ディスク"),
    "ibussetup": ("ibus-setup", "IBus", "Preferences"),
    "typingbooster": ("ibus-setup-typing-booster",
                      "Typing Booster", "Preferences"),
    "anthy": ("ibus-setup-anthy", "IBus Anthy Setup", "Anthy"),
    "chewing": ("ibus-setup-chewing",
                "IBus Chewing Preferences", "Chewing"),
    "libpinyin": ("ibus-setup-libpinyin",
                  "IBus LibPinyin Setup", "LibPinyin"),
}
TITLE_PATTERNS = {
    "contacts": ("Contacts", "連絡先", "Preferences", "設定"),
    "epiphany": ("Web", "ウェブ", "Preferences", "設定"),
    "disks": ("Disks", "ディスク", "Preferences", "設定"),
    "ibussetup": ("IBus", "Preferences", "設定"),
    "typingbooster": ("Typing Booster", "Preferences", "設定"),
    "anthy": ("IBus Anthy Setup", "Anthy", "Preferences",
              "設定"),
    "chewing": ("IBus Chewing Preferences", "Chewing",
                "Preferences", "設定"),
    "libpinyin": ("IBus LibPinyin Setup", "LibPinyin",
                  "Preferences", "設定"),
}
APP_PROCESSES = {
    "contacts": "gnome-contacts",
    "epiphany": "epiphany",
    "disks": "gnome-disks",
    "ibussetup": "ibus-setup",
    "typingbooster": "ibus-setup-typing-booster",
    "anthy": "ibus-anthy/setup/main.py",
    "chewing": "ibus-setup-chewing",
    "libpinyin": "main2.py",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_CONTACTS = "org.gnome.Contacts"
_EPIPSYNC = "org.gnome.Epiphany.sync"
_DISKS = "org.gnome.Disks.benchmark"
_IBUSGEN = "org.freedesktop.ibus.general"
_TB = "org.freedesktop.ibus.engine.typing-booster"
_ANTHY = "org.freedesktop.ibus.engine.anthy.common"
_CHEWING = "org.freedesktop.IBus.Chewing"
_PINYIN = "com.github.libpinyin.ibus-libpinyin.libpinyin"

def _t(name, app, schema, key, want, launch, target):
    return _task(name, app,
        f"Turn {'on' if want=='true' else 'off'} "
        f"{key.replace('-', ' ')} in the {target} preferences.",
        (f"gsettings set {schema} {key} "
         f"{'false' if want=='true' else 'true'}",),
        launch, _gs(schema, key, want), target,
        labels=(target,), toggle=tuple(key.split("-")))

TASKS = [
    _t("contacts-window-fullscreen-on", "contacts", _CONTACTS,
       "window-fullscreen", "true",
       ("gnome-contacts",), "Contacts"),
    _t("epiphany-sync-history-initial-off", "epiphany",
       _EPIPSYNC, "sync-history-initial", "false",
       ("epiphany",), "Web"),
    _t("disks-do-write-on", "disks", _DISKS,
       "do-write", "true",
       ("gnome-disks",), "Disks"),
    _t("ibussetup-embed-preedit-text-off", "ibussetup",
       _IBUSGEN, "embed-preedit-text", "false",
       ("ibus-setup",), "IBus Setup"),
    _t("typingbooster-wordpredictions-off", "typingbooster",
       _TB, "wordpredictions", "false",
       ("/usr/libexec/ibus-setup-typing-booster",),
       "Typing Booster"),
    _t("anthy-half-width-space-on", "anthy", _ANTHY,
       "half-width-space", "true",
       ("/usr/libexec/ibus-setup-anthy",), "IBus Anthy Setup"),
    _t("chewing-space-as-selection-on", "chewing", _CHEWING,
       "space-as-selection", "true",
       ("/usr/libexec/ibus-setup-chewing",),
       "IBus Chewing Preferences"),
    _t("libpinyin-auto-commit-on", "libpinyin", _PINYIN,
       "auto-commit", "true",
       ("/usr/libexec/ibus-setup-libpinyin", "libpinyin"),
       "IBus LibPinyin Setup"),
]
GSETTINGS_KEYS = sorted({
    (_CONTACTS, "window-fullscreen"),
    (_EPIPSYNC, "sync-history-initial"),
    (_DISKS, "do-write"),
    (_IBUSGEN, "embed-preedit-text"),
    (_TB, "wordpredictions"),
    (_ANTHY, "half-width-space"),
    (_CHEWING, "space-as-selection"),
    (_PINYIN, "auto-commit"),
})
FILES = []
