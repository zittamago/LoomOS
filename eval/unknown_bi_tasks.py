"""Unknown-app set BI definitions (frozen 2026-12-18).

Post-BH shape: chk candidates prefer the toggle action
(activate was a no-op for Anthy/LibPinyin toggle cells).
8 fresh bool keys, LibPinyin x4 / Bopomofo x2 / Chewing /
Anthy thumb. Chosen from .desktop names + gsettings key
names only, type-b probe-verified on dynabook, prior keys
excluded. Backend scoring (gsettings), deterministic
reset, max 20 steps. Conditions: no-pack vs explore-pack.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-bi")
APP_PATTERNS = {
    "anthy": ("ibus-setup-anthy", "IBus Anthy Setup", "Anthy"),
    "chewing": ("ibus-setup-chewing",
                "IBus Chewing Preferences", "Chewing"),
    "hangul": ("ibus-setup-hangul", "IBus Hangul Preferences",
               "Hangul"),
    "libpinyin": ("ibus-setup-libpinyin",
                  "IBus LibPinyin Setup", "LibPinyin"),
    "typingbooster": ("ibus-setup-typing-booster",
                      "Typing Booster", "Preferences"),
    "bopomofo": ("ibus-setup-libpinyin", "Bopomofo",
                 "LibPinyin", "Preferences"),
}
TITLE_PATTERNS = {
    "anthy": ("IBus Anthy Setup", "Anthy", "Preferences", "設定"),
    "chewing": ("IBus Chewing Preferences", "Chewing",
                "Preferences", "設定"),
    "hangul": ("IBus Hangul Preferences", "Hangul",
               "Preferences", "設定"),
    "libpinyin": ("IBus LibPinyin Setup", "LibPinyin",
                  "Preferences", "設定"),
    "typingbooster": ("Typing Booster", "Preferences", "設定"),
    "bopomofo": ("Bopomofo", "LibPinyin", "Preferences", "設定"),
}
APP_PROCESSES = {
    "anthy": "ibus-anthy/setup/main.py",
    "chewing": "ibus-setup-chewing",
    "hangul": "ibus-hangul/setup/main.py",
    "libpinyin": "main2.py",
    "typingbooster": "ibus-setup-typing-booster",
    "bopomofo": "main2.py",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_ANTHY = "org.freedesktop.ibus.engine.anthy.common"
_ANTHY_THUMB = "org.freedesktop.ibus.engine.anthy.thumb"
_CHEWING = "org.freedesktop.IBus.Chewing"
_HANGUL = "org.freedesktop.ibus.engine.hangul"
_PINYIN = "com.github.libpinyin.ibus-libpinyin.libpinyin"
_TB = "org.freedesktop.ibus.engine.typing-booster"
_BOPO = "com.github.libpinyin.ibus-libpinyin.libbopomofo"

def _t(name, app, schema, key, want, launch, target):
    return _task(name, app,
        f"Turn {'on' if want=='true' else 'off'} "
        f"{key.replace('-', ' ')} in the {target} preferences.",
        (f"gsettings set {schema} {key} "
         f"{'false' if want=='true' else 'true'}",),
        launch, _gs(schema, key, want), target,
        labels=(target,), toggle=tuple(key.split("-")))

TASKS = [
    _t("libpinyin-dynamic-adjust-off", "libpinyin", _PINYIN,
       "dynamic-adjust", "false",
       ("/usr/libexec/ibus-setup-libpinyin", "libpinyin"),
       "IBus LibPinyin Setup"),
    _t("bopomofo-enter-key-off", "bopomofo", _BOPO,
       "enter-key", "false",
       ("/usr/libexec/ibus-setup-libpinyin", "bopomofo"),
       "IBus Bopomofo Setup"),
    _t("chewing-default-use-english-mode-on", "chewing",
       _CHEWING, "default-use-english-mode", "true",
       ("/usr/libexec/ibus-setup-chewing",),
       "IBus Chewing Preferences"),
    _t("libpinyin-english-candidate-off", "libpinyin", _PINYIN,
       "english-candidate", "false",
       ("/usr/libexec/ibus-setup-libpinyin", "libpinyin"),
       "IBus LibPinyin Setup"),
    _t("anthy-keyboard-layout-mode-off", "anthy", _ANTHY_THUMB,
       "keyboard-layout-mode", "false",
       ("/usr/libexec/ibus-setup-anthy",), "IBus Anthy Setup"),
    _t("libpinyin-minus-equal-page-off", "libpinyin", _PINYIN,
       "minus-equal-page", "false",
       ("/usr/libexec/ibus-setup-libpinyin", "libpinyin"),
       "IBus LibPinyin Setup"),
    _t("bopomofo-remember-every-input-on", "bopomofo", _BOPO,
       "remember-every-input", "true",
       ("/usr/libexec/ibus-setup-libpinyin", "bopomofo"),
       "IBus Bopomofo Setup"),
    _t("libpinyin-suggestion-candidate-on", "libpinyin",
       _PINYIN, "suggestion-candidate", "true",
       ("/usr/libexec/ibus-setup-libpinyin", "libpinyin"),
       "IBus LibPinyin Setup"),
]
GSETTINGS_KEYS = sorted({
    (_PINYIN, "dynamic-adjust"),
    (_BOPO, "enter-key"),
    (_CHEWING, "default-use-english-mode"),
    (_PINYIN, "english-candidate"),
    (_ANTHY_THUMB, "keyboard-layout-mode"),
    (_PINYIN, "minus-equal-page"),
    (_BOPO, "remember-every-input"),
    (_PINYIN, "suggestion-candidate"),
})
FILES = []
