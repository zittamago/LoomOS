"""Unknown-app set BG definitions (frozen 2026-12-18).

Post-BF shapes: explore spec S4-S7,S10,S12 + S8 observation
unification (gate_decision/guided_explore, pack schema v2,
LiveCompositor.observe).  6 fresh dialog/notebook keys
(Anthy x2, Chewing x2, Hangul, LibPinyin) + 2 fresh
main-window negative keys (Weather/Boxes window-maximized)
where the pack carries gschema row/negative maps.  Chosen
from .desktop names + gsettings key names only, type-b
probe-verified on dynabook.  Backend scoring (gsettings),
deterministic reset, max 20 steps.  Conditions: no-pack vs
explore-pack.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-bg")
APP_PATTERNS = {
    "anthy": ("ibus-setup-anthy", "IBus Anthy Setup", "Anthy"),
    "chewing": ("ibus-setup-chewing",
                "IBus Chewing Preferences", "Chewing"),
    "hangul": ("ibus-setup-hangul", "IBus Hangul Preferences",
               "Hangul"),
    "libpinyin": ("ibus-setup-libpinyin",
                  "IBus LibPinyin Setup", "LibPinyin"),
    "weather": ("gnome-weather", "Weather", "天気"),
    "boxes": ("gnome-boxes", "Boxes", "ボックス"),
}
TITLE_PATTERNS = {
    "anthy": ("IBus Anthy Setup", "Anthy", "Preferences", "設定"),
    "chewing": ("IBus Chewing Preferences", "Chewing",
                "Preferences", "設定"),
    "hangul": ("IBus Hangul Preferences", "Hangul",
               "Preferences", "設定"),
    "libpinyin": ("IBus LibPinyin Setup", "LibPinyin",
                  "Preferences", "設定"),
    "weather": ("Weather", "天気", "Preferences", "設定"),
    "boxes": ("Boxes", "ボックス", "Preferences", "設定"),
}
APP_PROCESSES = {
    "anthy": "ibus-anthy/setup/main.py",
    "chewing": "ibus-setup-chewing",
    "hangul": "ibus-hangul/setup/main.py",
    "libpinyin": "main2.py",
    "weather": "gnome-weather",
    "boxes": "gnome-boxes",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_ANTHY = "org.freedesktop.ibus.engine.anthy.common"
_CHEWING = "org.freedesktop.IBus.Chewing"
_HANGUL = "org.freedesktop.ibus.engine.hangul"
_PINYIN = "com.github.libpinyin.ibus-libpinyin.libpinyin"
_WEATHER = "org.gnome.Weather"
_BOXES = "org.gnome.boxes"

def _t(name, app, schema, key, want, launch, target):
    return _task(name, app,
        f"Turn {'on' if want=='true' else 'off'} "
        f"{key.replace('-', ' ')} in the {target} preferences.",
        (f"gsettings set {schema} {key} "
         f"{'false' if want=='true' else 'true'}",),
        launch, _gs(schema, key, want), target,
        labels=(target,), toggle=tuple(key.split("-")))

TASKS = [
    _t("anthy-show-dict-mode-off", "anthy", _ANTHY,
       "show-dict-mode", "false",
       ("/usr/libexec/ibus-setup-anthy",), "IBus Anthy Setup"),
    _t("chewing-notify-mode-change-off", "chewing", _CHEWING,
       "notify-mode-change", "false",
       ("/usr/libexec/ibus-setup-chewing",),
       "IBus Chewing Preferences"),
    _t("hangul-disable-latin-mode-on", "hangul", _HANGUL,
       "disable-latin-mode", "true",
       ("/usr/libexec/ibus-setup-hangul",),
       "IBus Hangul Preferences"),
    _t("libpinyin-correct-pinyin-off", "libpinyin", _PINYIN,
       "correct-pinyin", "false",
       ("/usr/libexec/ibus-setup-libpinyin", "libpinyin"),
       "IBus LibPinyin Setup"),
    _t("anthy-show-preferences-on", "anthy", _ANTHY,
       "show-preferences", "true",
       ("/usr/libexec/ibus-setup-anthy",), "IBus Anthy Setup"),
    _t("chewing-easy-symbol-input-off", "chewing", _CHEWING,
       "easy-symbol-input", "false",
       ("/usr/libexec/ibus-setup-chewing",),
       "IBus Chewing Preferences"),
    _t("weather-window-maximized-on", "weather", _WEATHER,
       "window-maximized", "true", ("gnome-weather",),
       "Weather"),
    _t("boxes-window-maximized-off", "boxes", _BOXES,
       "window-maximized", "false", ("gnome-boxes",), "Boxes"),
]
GSETTINGS_KEYS = sorted({
    (_ANTHY, "show-dict-mode"),
    (_CHEWING, "notify-mode-change"),
    (_HANGUL, "disable-latin-mode"),
    (_PINYIN, "correct-pinyin"),
    (_ANTHY, "show-preferences"),
    (_CHEWING, "easy-symbol-input"),
    (_WEATHER, "window-maximized"),
    (_BOXES, "window-maximized"),
})
FILES = []
