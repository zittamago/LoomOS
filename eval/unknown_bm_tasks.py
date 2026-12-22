"""Unknown-app set BM definitions (frozen 2026-12-18).

Post-BL fixes ("an" content token; page-observed
exclusion widened to any pressable descendant). 8 fresh
bool keys, LibPinyin correct/fuzzy subpage rows +
english-input-mode. Chosen from
.desktop names + gsettings key
names only, type-b probe-verified on dynabook, prior keys
excluded. Backend scoring (gsettings), deterministic
reset, max 20 steps. Conditions: no-pack vs explore-pack.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-bm")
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
    _t("libpinyin-correct-pinyin-uei-ui-off", "libpinyin",
       _PINYIN, "correct-pinyin-uei-ui", "false",
       ("/usr/libexec/ibus-setup-libpinyin", "libpinyin"),
       "IBus LibPinyin Setup"),
    _t("libpinyin-correct-pinyin-uen-un-on", "libpinyin",
       _PINYIN, "correct-pinyin-uen-un", "true",
       ("/usr/libexec/ibus-setup-libpinyin", "libpinyin"),
       "IBus LibPinyin Setup"),
    _t("libpinyin-correct-pinyin-v-u-off", "libpinyin",
       _PINYIN, "correct-pinyin-v-u", "false",
       ("/usr/libexec/ibus-setup-libpinyin", "libpinyin"),
       "IBus LibPinyin Setup"),
    _t("libpinyin-fuzzy-pinyin-c-ch-on", "libpinyin",
       _PINYIN, "fuzzy-pinyin-c-ch", "true",
       ("/usr/libexec/ibus-setup-libpinyin", "libpinyin"),
       "IBus LibPinyin Setup"),
    _t("libpinyin-fuzzy-pinyin-l-n-off", "libpinyin",
       _PINYIN, "fuzzy-pinyin-l-n", "false",
       ("/usr/libexec/ibus-setup-libpinyin", "libpinyin"),
       "IBus LibPinyin Setup"),
    _t("libpinyin-fuzzy-pinyin-s-sh-on", "libpinyin",
       _PINYIN, "fuzzy-pinyin-s-sh", "true",
       ("/usr/libexec/ibus-setup-libpinyin", "libpinyin"),
       "IBus LibPinyin Setup"),
    _t("libpinyin-fuzzy-pinyin-z-zh-off", "libpinyin",
       _PINYIN, "fuzzy-pinyin-z-zh", "false",
       ("/usr/libexec/ibus-setup-libpinyin", "libpinyin"),
       "IBus LibPinyin Setup"),
    _t("libpinyin-english-input-mode-on", "libpinyin",
       _PINYIN, "english-input-mode", "true",
       ("/usr/libexec/ibus-setup-libpinyin", "libpinyin"),
       "IBus LibPinyin Setup"),
]
GSETTINGS_KEYS = sorted({
    (_PINYIN, "correct-pinyin-uei-ui"),
    (_PINYIN, "correct-pinyin-uen-un"),
    (_PINYIN, "correct-pinyin-v-u"),
    (_PINYIN, "fuzzy-pinyin-c-ch"),
    (_PINYIN, "fuzzy-pinyin-l-n"),
    (_PINYIN, "fuzzy-pinyin-s-sh"),
    (_PINYIN, "fuzzy-pinyin-z-zh"),
    (_PINYIN, "english-input-mode"),
})
FILES = []
