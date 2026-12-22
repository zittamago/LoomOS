"""Unknown-app set BC definitions (frozen 2026-12-18).

Fresh App-unseen set: 4 IBus engine setup apps never used
in any prior unknown set (checked eval/unknown_*_tasks.py
app processes + keys), 2 bool tasks each -- IBus Anthy
Setup, IBus Hangul Preferences, IBus Chewing Preferences,
IBus LibPinyin Setup.  Chosen from .desktop names and
gsettings schema key names only; no UI labels viewed
before freeze; all 8 keys type-b probe-verified on
dynabook (gsettings range = type b, get succeeds).
BC checks whether the BB subpage-entry / AX-AY row-map /
negative-map shapes generalize beyond Ptyxis/System
Monitor/Web to standalone Gtk setup dialogs with no
gtk-action seed.  Backend scoring (gsettings),
deterministic reset, max 20 steps.
Conditions: no-pack vs explore-pack (setup probe pack:
gschema/.mo dialog_pages rows/negative_rows).
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-bc")
APP_PATTERNS = {
    "anthy": ("ibus-setup-anthy", "IBus Anthy Setup", "Anthy"),
    "hangul": ("ibus-setup-hangul", "IBus Hangul Preferences",
               "Hangul"),
    "chewing": ("ibus-setup-chewing",
                "IBus Chewing Preferences", "Chewing"),
    "libpinyin": ("ibus-setup-libpinyin",
                  "IBus LibPinyin Setup", "LibPinyin"),
}
TITLE_PATTERNS = {
    "anthy": ("IBus Anthy Setup", "Anthy", "Preferences",
              "設定"),
    "hangul": ("IBus Hangul Preferences", "Hangul",
               "Preferences", "設定"),
    "chewing": ("IBus Chewing Preferences", "Chewing",
                "Preferences", "設定"),
    "libpinyin": ("IBus LibPinyin Setup", "LibPinyin",
                  "Preferences", "設定"),
}
APP_PROCESSES = {
    "anthy": "ibus-anthy/setup/main.py",
    "hangul": "ibus-hangul/setup/main.py",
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

_ANTHY = "org.freedesktop.ibus.engine.anthy.common"
_HANGUL = "org.freedesktop.ibus.engine.hangul"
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
    _t("anthy-half-width-number-on", "anthy", _ANTHY,
       "half-width-number", "true",
       ("/usr/libexec/ibus-setup-anthy",), "IBus Anthy Setup"),
    _t("anthy-latin-with-shift-off", "anthy", _ANTHY,
       "latin-with-shift", "false",
       ("/usr/libexec/ibus-setup-anthy",), "IBus Anthy Setup"),
    _t("hangul-auto-reorder-off", "hangul", _HANGUL,
       "auto-reorder", "false",
       ("/usr/libexec/ibus-setup-hangul",),
       "IBus Hangul Preferences"),
    _t("hangul-word-commit-on", "hangul", _HANGUL,
       "word-commit", "true",
       ("/usr/libexec/ibus-setup-hangul",),
       "IBus Hangul Preferences"),
    _t("chewing-show-page-number-on", "chewing", _CHEWING,
       "show-page-number", "true",
       ("/usr/libexec/ibus-setup-chewing",),
       "IBus Chewing Preferences"),
    _t("chewing-vertical-lookup-table-on", "chewing", _CHEWING,
       "vertical-lookup-table", "true",
       ("/usr/libexec/ibus-setup-chewing",),
       "IBus Chewing Preferences"),
    _t("libpinyin-emoji-candidate-off", "libpinyin", _PINYIN,
       "emoji-candidate", "false",
       ("/usr/libexec/ibus-setup-libpinyin", "libpinyin"),
       "IBus LibPinyin Setup"),
    _t("libpinyin-double-pinyin-on", "libpinyin", _PINYIN,
       "double-pinyin", "true",
       ("/usr/libexec/ibus-setup-libpinyin", "libpinyin"),
       "IBus LibPinyin Setup"),
]
GSETTINGS_KEYS = sorted({
    (_ANTHY, "half-width-number"),
    (_ANTHY, "latin-with-shift"),
    (_HANGUL, "auto-reorder"),
    (_HANGUL, "word-commit"),
    (_CHEWING, "show-page-number"),
    (_CHEWING, "vertical-lookup-table"),
    (_PINYIN, "emoji-candidate"),
    (_PINYIN, "double-pinyin"),
})
FILES = []
