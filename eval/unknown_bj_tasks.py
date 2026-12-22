"""Unknown-app set BJ definitions (frozen 2026-12-18).

Post-BI fresh set, no shape change: notebook/page
interior reach + dialog-row flip completion on new keys.
8 fresh bool keys, LibPinyin x5 / Bopomofo x2 / Chewing. Chosen from .desktop names + gsettings key
names only, type-b probe-verified on dynabook, prior keys
excluded. Backend scoring (gsettings), deterministic
reset, max 20 steps. Conditions: no-pack vs explore-pack.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-bj")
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
    _t("libpinyin-fuzzy-pinyin-off", "libpinyin", _PINYIN,
       "fuzzy-pinyin", "false",
       ("/usr/libexec/ibus-setup-libpinyin", "libpinyin"),
       "IBus LibPinyin Setup"),
    _t("bopomofo-incomplete-pinyin-on", "bopomofo", _BOPO,
       "incomplete-pinyin", "true",
       ("/usr/libexec/ibus-setup-libpinyin", "bopomofo"),
       "IBus Bopomofo Setup"),
    _t("chewing-enable-fullwidth-toggle-key-off", "chewing",
       _CHEWING, "enable-fullwidth-toggle-key", "false",
       ("/usr/libexec/ibus-setup-chewing",),
       "IBus Chewing Preferences"),
    _t("libpinyin-enable-cloud-input-on", "libpinyin", _PINYIN,
       "enable-cloud-input", "true",
       ("/usr/libexec/ibus-setup-libpinyin", "libpinyin"),
       "IBus LibPinyin Setup"),
    _t("libpinyin-init-full-punct-off", "libpinyin", _PINYIN,
       "init-full-punct", "false",
       ("/usr/libexec/ibus-setup-libpinyin", "libpinyin"),
       "IBus LibPinyin Setup"),
    _t("bopomofo-init-full-on", "bopomofo", _BOPO,
       "init-full", "true",
       ("/usr/libexec/ibus-setup-libpinyin", "bopomofo"),
       "IBus Bopomofo Setup"),
    _t("libpinyin-shift-select-candidate-on", "libpinyin",
       _PINYIN, "shift-select-candidate", "true",
       ("/usr/libexec/ibus-setup-libpinyin", "libpinyin"),
       "IBus LibPinyin Setup"),
    _t("libpinyin-lua-extension-off", "libpinyin", _PINYIN,
       "lua-extension", "false",
       ("/usr/libexec/ibus-setup-libpinyin", "libpinyin"),
       "IBus LibPinyin Setup"),
]
GSETTINGS_KEYS = sorted({
    (_PINYIN, "fuzzy-pinyin"),
    (_BOPO, "incomplete-pinyin"),
    (_CHEWING, "enable-fullwidth-toggle-key"),
    (_PINYIN, "enable-cloud-input"),
    (_PINYIN, "init-full-punct"),
    (_BOPO, "init-full"),
    (_PINYIN, "shift-select-candidate"),
    (_PINYIN, "lua-extension"),
})
FILES = []
