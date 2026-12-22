"""Unknown-app set BH definitions (frozen 2026-12-18).

Post-BG shapes: btn row flip (toggle-action table cell
observed as chk, pair merge, plain-button dialog row),
multilingual .mo (gettext-domain inference for IBus
gschema files that declare none, ja/ko/zh_CN/zh_TW .mo
discovery, installed setup-source key->label material),
Shell app-id feasibility (probe only, not a task).
8 fresh bool keys, dialog/notebook families Anthy x2 /
Chewing x2 / Hangul / LibPinyin x2 / Typing Booster.
Chosen from .desktop names + gsettings key names only,
type-b probe-verified on dynabook, prior keys excluded.
Backend scoring (gsettings), deterministic reset,
max 20 steps.  Conditions: no-pack vs explore-pack.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-bh")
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
}
APP_PROCESSES = {
    "anthy": "ibus-anthy/setup/main.py",
    "chewing": "ibus-setup-chewing",
    "hangul": "ibus-hangul/setup/main.py",
    "libpinyin": "main2.py",
    "typingbooster": "ibus-setup-typing-booster",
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

def _t(name, app, schema, key, want, launch, target):
    return _task(name, app,
        f"Turn {'on' if want=='true' else 'off'} "
        f"{key.replace('-', ' ')} in the {target} preferences.",
        (f"gsettings set {schema} {key} "
         f"{'false' if want=='true' else 'true'}",),
        launch, _gs(schema, key, want), target,
        labels=(target,), toggle=tuple(key.split("-")))

TASKS = [
    _t("anthy-show-dict-config-on", "anthy", _ANTHY,
       "show-dict-config", "true",
       ("/usr/libexec/ibus-setup-anthy",), "IBus Anthy Setup"),
    _t("chewing-add-phrase-direction-off", "chewing", _CHEWING,
       "add-phrase-direction", "false",
       ("/usr/libexec/ibus-setup-chewing",),
       "IBus Chewing Preferences"),
    _t("hangul-use-event-forwarding-on", "hangul", _HANGUL,
       "use-event-forwarding", "true",
       ("/usr/libexec/ibus-setup-hangul",),
       "IBus Hangul Preferences"),
    _t("libpinyin-comma-period-page-on", "libpinyin", _PINYIN,
       "comma-period-page", "true",
       ("/usr/libexec/ibus-setup-libpinyin", "libpinyin"),
       "IBus LibPinyin Setup"),
    _t("anthy-handakuten-on", "anthy", _ANTHY_THUMB,
       "handakuten", "true",
       ("/usr/libexec/ibus-setup-anthy",), "IBus Anthy Setup"),
    _t("chewing-phrase-choice-from-last-on", "chewing",
       _CHEWING, "phrase-choice-from-last", "true",
       ("/usr/libexec/ibus-setup-chewing",),
       "IBus Chewing Preferences"),
    _t("libpinyin-square-bracket-page-off", "libpinyin",
       _PINYIN, "square-bracket-page", "false",
       ("/usr/libexec/ibus-setup-libpinyin", "libpinyin"),
       "IBus LibPinyin Setup"),
    _t("typingbooster-emojipredictions-off", "typingbooster",
       _TB, "emojipredictions", "false",
       ("/usr/libexec/ibus-setup-typing-booster",),
       "Typing Booster"),
]
GSETTINGS_KEYS = sorted({
    (_ANTHY, "show-dict-config"),
    (_CHEWING, "add-phrase-direction"),
    (_HANGUL, "use-event-forwarding"),
    (_PINYIN, "comma-period-page"),
    (_ANTHY_THUMB, "handakuten"),
    (_CHEWING, "phrase-choice-from-last"),
    (_PINYIN, "square-bracket-page"),
    (_TB, "emojipredictions"),
})
FILES = []
