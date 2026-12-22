"""Unknown-app set BN definitions (frozen 2026-12-18).

Mixed-family set (post-BM): 8 fresh bool keys across
6 families -- Connections / Calculator / Baobab main
windows (state/negative keys), IBus Setup general+panel,
Typing Booster x2, LibPinyin fuzzy row. Chosen from
.desktop names + gsettings schema key names only; no UI
labels viewed before freeze; all 8 keys type-b
probe-verified on dynabook, prior schema+key pairs
excluded. Backend scoring (gsettings), deterministic
reset, max 20 steps. Conditions: no-pack vs
explore-pack (setup probe packs: gschema/.mo
dialog_pages rows/negative_rows with window hint).
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-bn")
APP_PATTERNS = {
    "connections": ("gnome-connections", "Connections",
                    "接続"),
    "calculator": ("gnome-calculator", "電卓", "Calculator"),
    "baobab": ("baobab", "Baobab", "ディスク使用量"),
    "ibussetup": ("ibus-setup", "IBus", "Preferences"),
    "typingbooster": ("ibus-setup-typing-booster",
                      "Typing Booster", "Preferences"),
    "libpinyin": ("ibus-setup-libpinyin",
                  "IBus LibPinyin Setup", "LibPinyin"),
}
TITLE_PATTERNS = {
    "connections": ("Connections", "接続", "Preferences",
                    "設定"),
    "calculator": ("電卓", "Calculator", "Preferences",
                   "設定"),
    "baobab": ("Baobab", "ディスク使用量", "Preferences",
               "設定"),
    "ibussetup": ("IBus", "Preferences", "設定"),
    "typingbooster": ("Typing Booster", "Preferences",
                      "設定"),
    "libpinyin": ("IBus LibPinyin Setup", "LibPinyin",
                  "Preferences", "設定"),
}
APP_PROCESSES = {
    "connections": "gnome-connections",
    "calculator": "gnome-calculator",
    "baobab": "baobab",
    "ibussetup": "ibus-setup",
    "typingbooster": "ibus-setup-typing-booster",
    "libpinyin": "main2.py",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_CONN = "org.gnome.Connections"
_CALC = "org.gnome.calculator"
_BAOBAB = "org.gnome.baobab.ui"
_IBUSGEN = "org.freedesktop.ibus.general"
_IBUSPANEL = "org.freedesktop.ibus.panel"
_TB = "org.freedesktop.ibus.engine.typing-booster"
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
    _t("connections-first-run-off", "connections", _CONN,
       "first-run", "false",
       ("gnome-connections",), "Connections"),
    _t("calculator-window-maximized-on", "calculator", _CALC,
       "window-maximized", "true",
       ("gnome-calculator",), "Calculator"),
    _t("baobab-is-maximized-on", "baobab", _BAOBAB,
       "is-maximized", "true",
       ("baobab",), "Baobab"),
    _t("ibussetup-use-global-engine-on", "ibussetup",
       _IBUSGEN, "use-global-engine", "true",
       ("ibus-setup",), "IBus Setup"),
    _t("ibussetup-show-im-name-off", "ibussetup",
       _IBUSPANEL, "show-im-name", "false",
       ("ibus-setup",), "IBus Setup"),
    _t("typingbooster-autocapitalize-on", "typingbooster",
       _TB, "autocapitalize", "true",
       ("/usr/libexec/ibus-setup-typing-booster",),
       "Typing Booster"),
    _t("typingbooster-errorsound-on", "typingbooster",
       _TB, "errorsound", "true",
       ("/usr/libexec/ibus-setup-typing-booster",),
       "Typing Booster"),
    _t("libpinyin-fuzzy-pinyin-l-r-on", "libpinyin",
       _PINYIN, "fuzzy-pinyin-l-r", "true",
       ("/usr/libexec/ibus-setup-libpinyin", "libpinyin"),
       "IBus LibPinyin Setup"),
]
GSETTINGS_KEYS = sorted({
    (_CONN, "first-run"),
    (_CALC, "window-maximized"),
    (_BAOBAB, "is-maximized"),
    (_IBUSGEN, "use-global-engine"),
    (_IBUSPANEL, "show-im-name"),
    (_TB, "autocapitalize"),
    (_TB, "errorsound"),
    (_PINYIN, "fuzzy-pinyin-l-r"),
})
FILES = []
