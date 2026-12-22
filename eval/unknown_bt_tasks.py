"""Unknown-app set BT definitions (frozen 2026-12-18).

Shift+Tab reverse-walk set (post-BS): 8 fresh bool keys,
LibPinyin x6 / Typing Booster x2 -- the last unused bool
keys of both schemas. Chosen from .desktop names +
gsettings schema key names only; no UI labels viewed
before freeze beyond the BS trajectory re-reading that
diagnosed the seam (deep appearance-page row labeluserdb
past the 40-Tab forward budget; walk reach, not focus
proof). All 8 keys type-b probe-verified on dynabook
(gsettings list-recursively bool values, range type b),
prior schema+key pairs excluded. Typing Booster launch
carries ``-n typing-booster`` and its relocatable schema
is addressed in ``schema:/path/`` form (BO wiring).
Backend scoring (gsettings), deterministic reset, max 20
steps. Conditions: no-pack vs explore-pack (setup probe
packs: gschema/.mo dialog_pages rows/negative_rows with
window hint; TB pack generated with
--source-file setup/main.py so source-bound short ja row
labels lead the row map).
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-bt")
APP_PATTERNS = {
    "libpinyin": ("ibus-setup-libpinyin",
                  "IBus LibPinyin Setup", "LibPinyin"),
    "typingbooster": ("ibus-setup-typing-booster",),
}
TITLE_PATTERNS = {
    "libpinyin": ("IBus LibPinyin Setup", "LibPinyin",
                  "Preferences", "設定"),
    "typingbooster": ("typing-booster", "Typing Booster"),
}
APP_PROCESSES = {
    "libpinyin": "main2.py",
    "typingbooster": "ibus-typing-booster/setup/main.py",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_PINYIN = "com.github.libpinyin.ibus-libpinyin.libpinyin"
_TB = ("org.freedesktop.ibus.engine.typing-booster"
       ":/org/freedesktop/ibus/engine/typing-booster/")

def _t(name, app, schema, key, want, launch, target):
    return _task(name, app,
        f"Turn {'on' if want=='true' else 'off'} "
        f"{key.replace('-', ' ')} in the {target} preferences.",
        (f"gsettings set {schema} {key} "
         f"{'false' if want=='true' else 'true'}",),
        launch, _gs(schema, key, want), target,
        labels=(target,), toggle=tuple(key.split("-")))

_PINYIN_LAUNCH = ("/usr/libexec/ibus-setup-libpinyin",
                  "libpinyin")
_TB_LAUNCH = ("/usr/libexec/ibus-setup-typing-booster",
              "-n", "typing-booster")

TASKS = [
    _t("libpinyin-export-bigram-phrase-off", "libpinyin",
       _PINYIN, "export-bigram-phrase", "false",
       _PINYIN_LAUNCH, "IBus LibPinyin Setup"),
    _t("libpinyin-export-user-phrase-off", "libpinyin",
       _PINYIN, "export-user-phrase", "false",
       _PINYIN_LAUNCH, "IBus LibPinyin Setup"),
    _t("libpinyin-incomplete-pinyin-off", "libpinyin",
       _PINYIN, "incomplete-pinyin", "false",
       _PINYIN_LAUNCH, "IBus LibPinyin Setup"),
    _t("libpinyin-init-full-on", "libpinyin",
       _PINYIN, "init-full", "true",
       _PINYIN_LAUNCH, "IBus LibPinyin Setup"),
    _t("libpinyin-init-simplified-chinese-off", "libpinyin",
       _PINYIN, "init-simplified-chinese", "false",
       _PINYIN_LAUNCH, "IBus LibPinyin Setup"),
    _t("libpinyin-remember-every-input-off", "libpinyin",
       _PINYIN, "remember-every-input", "false",
       _PINYIN_LAUNCH, "IBus LibPinyin Setup"),
    _t("typingbooster-inputmode-off", "typingbooster",
       _TB, "inputmode", "false", _TB_LAUNCH,
       "Typing Booster"),
    _t("typingbooster-rememberlastusedpreeditime-on",
       "typingbooster", _TB, "rememberlastusedpreeditime",
       "true", _TB_LAUNCH, "Typing Booster"),
]
GSETTINGS_KEYS = sorted({
    (_PINYIN, "export-bigram-phrase"),
    (_PINYIN, "export-user-phrase"),
    (_PINYIN, "incomplete-pinyin"),
    (_PINYIN, "init-full"),
    (_PINYIN, "init-simplified-chinese"),
    (_PINYIN, "remember-every-input"),
    (_TB, "inputmode"),
    (_TB, "rememberlastusedpreeditime"),
})
FILES = []
