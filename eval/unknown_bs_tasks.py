"""Unknown-app set BS definitions (frozen 2026-12-18).

Window-activation / focus-proof set (post-BR): 8 fresh bool
keys, Typing Booster x6 / IBus Setup x2. Chosen from .desktop
names + gsettings schema key names only; no UI labels viewed
before freeze beyond the BR trajectory re-reading and the BS
activation probe that diagnosed the seam (first chk press
raised grab_focus refused, second attempt's walk landed;
frame ACTIVE and Tab reaches chk rows immediately, but
unnamed toggle/spin/combo focusables between chk rows made
the focus-probe label tuple repeat unchanged, so the walk
broke its phase as wrapped before a deep row; nothing proved
window activation before keys, and a successful grab was
trusted without focus landing on the candidate). All 8 keys
type-b probe-verified on dynabook (gsettings list-recursively
bool values), prior schema+key pairs excluded. Typing
Booster launch carries ``-n typing-booster`` and its
relocatable schema is addressed in ``schema:/path/`` form
(BO wiring). Backend scoring (gsettings), deterministic
reset, max 20 steps. Conditions: no-pack vs explore-pack
(setup probe packs: gschema/.mo dialog_pages
rows/negative_rows with window hint; TB pack generated with
--source-file setup/main.py so source-bound short ja row
labels lead the row map).
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-bs")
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

_IBUSGEN = "org.freedesktop.ibus.general"
_IBUSEMOJI = "org.freedesktop.ibus.panel.emoji"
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
    _t("typingbooster-colorm17npreedit-on", "typingbooster",
       _TB, "colorm17npreedit", "true", _TB_LAUNCH,
       "Typing Booster"),
    _t("typingbooster-colorpreeditspellcheck-on",
       "typingbooster", _TB, "colorpreeditspellcheck",
       "true", _TB_LAUNCH, "Typing Booster"),
    _t("typingbooster-labeluserdb-on", "typingbooster", _TB,
       "labeluserdb", "true", _TB_LAUNCH, "Typing Booster"),
    _t("typingbooster-preeditstyleonlywhenlookup-on",
       "typingbooster", _TB, "preeditstyleonlywhenlookup",
       "true", _TB_LAUNCH, "Typing Booster"),
    _t("typingbooster-aichatenable-off", "typingbooster",
       _TB, "aichatenable", "false", _TB_LAUNCH,
       "Typing Booster"),
    _t("typingbooster-unicodedataall-on", "typingbooster",
       _TB, "unicodedataall", "true", _TB_LAUNCH,
       "Typing Booster"),
    _t("ibussetup-has-partial-match-off", "ibussetup",
       _IBUSEMOJI, "has-partial-match", "false",
       _IBUS_LAUNCH, "IBus Setup"),
    _t("ibussetup-load-emoji-at-startup-off", "ibussetup",
       _IBUSEMOJI, "load-emoji-at-startup", "false",
       _IBUS_LAUNCH, "IBus Setup"),
]
GSETTINGS_KEYS = sorted({
    (_TB, "colorm17npreedit"),
    (_TB, "colorpreeditspellcheck"),
    (_TB, "labeluserdb"),
    (_TB, "preeditstyleonlywhenlookup"),
    (_TB, "aichatenable"),
    (_TB, "unicodedataall"),
    (_IBUSEMOJI, "has-partial-match"),
    (_IBUSEMOJI, "load-emoji-at-startup"),
})
FILES = []
