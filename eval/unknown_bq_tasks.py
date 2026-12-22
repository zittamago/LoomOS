"""Unknown-app set BQ definitions (frozen 2026-12-18).

TB row identification set (post-BP): 8 fresh bool keys,
Typing Booster x6 / IBus Setup panel x2. Chosen from
.desktop names + gsettings schema key names only; no UI
labels viewed before freeze beyond the BP trajectory
re-reading that diagnosed the seam (pack TB rows carried
en summaries / ja tooltip descriptions, not the short ja
row labels, so dialog-row never identified the target
row on the options page); all 8 keys type-b probe-verified
on dynabook (gsettings list-recursively bool values),
prior schema+key pairs excluded. Typing Booster launch
carries ``-n typing-booster`` and its relocatable schema
is addressed in ``schema:/path/`` form (BO wiring).
Backend scoring (gsettings), deterministic reset,
max 20 steps. Conditions: no-pack vs explore-pack
(setup probe packs: gschema/.mo dialog_pages
rows/negative_rows with window hint; TB pack generated
with --source-file setup/main.py so source-bound short
ja row labels lead the row map).
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-bq")
APP_PATTERNS = {
    "ibussetup": ("ibus-setup",),
    "typingbooster": ("ibus-setup-typing-booster",),
}
TITLE_PATTERNS = {
    "ibussetup": ("IBus の設定", "IBus Preferences",
                  "IBus Setup"),
    "typingbooster": ("typing-booster", "Typing Booster"),
}
APP_PROCESSES = {
    "ibussetup": "ibus-setup",
    "typingbooster": "ibus-typing-booster/setup/main.py",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_IBUSPANEL = "org.freedesktop.ibus.panel"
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

_IBUS_LAUNCH = ("ibus-setup",)
_TB_LAUNCH = ("/usr/libexec/ibus-setup-typing-booster",
              "-n", "typing-booster")

TASKS = [
    _t("typingbooster-arrowkeysreopenpreedit-on",
       "typingbooster", _TB, "arrowkeysreopenpreedit",
       "true", _TB_LAUNCH, "Typing Booster"),
    _t("typingbooster-colorinlinecompletion-off",
       "typingbooster", _TB, "colorinlinecompletion",
       "false", _TB_LAUNCH, "Typing Booster"),
    _t("typingbooster-flagdictionary-on", "typingbooster",
       _TB, "flagdictionary", "true",
       _TB_LAUNCH, "Typing Booster"),
    _t("typingbooster-labelspellcheck-on", "typingbooster",
       _TB, "labelspellcheck", "true",
       _TB_LAUNCH, "Typing Booster"),
    _t("typingbooster-offtherecord-on", "typingbooster",
       _TB, "offtherecord", "true",
       _TB_LAUNCH, "Typing Booster"),
    _t("typingbooster-showfinalform-on", "typingbooster",
       _TB, "showfinalform", "true",
       _TB_LAUNCH, "Typing Booster"),
    _t("ibussetup-follow-input-cursor-when-always-shown-on",
       "ibussetup", _IBUSPANEL,
       "follow-input-cursor-when-always-shown", "true",
       _IBUS_LAUNCH, "IBus Setup"),
    _t("ibussetup-use-custom-theme-on", "ibussetup",
       _IBUSPANEL, "use-custom-theme", "true",
       _IBUS_LAUNCH, "IBus Setup"),
]
GSETTINGS_KEYS = sorted({
    (_TB, "arrowkeysreopenpreedit"),
    (_TB, "colorinlinecompletion"),
    (_TB, "flagdictionary"),
    (_TB, "labelspellcheck"),
    (_TB, "offtherecord"),
    (_TB, "showfinalform"),
    (_IBUSPANEL, "follow-input-cursor-when-always-shown"),
    (_IBUSPANEL, "use-custom-theme"),
})
FILES = []
