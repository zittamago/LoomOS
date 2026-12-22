"""Unknown-app set BR definitions (frozen 2026-12-18).

Chk flip / tab-verify set (post-BQ): 8 fresh bool keys,
Typing Booster x6 / IBus Setup x2. Chosen from .desktop
names + gsettings schema key names only; no UI labels viewed
before freeze beyond the BQ trajectory re-reading that
diagnosed the seams (identified chk rows are focusable with
n_actions=0 and grab_focus is refused, so focus+Enter never
flipped them; appearance-page tab presses kept raising
"page tab press not verified" despite the 0.5s poll -- the
state read used get_state_names(), which real GI accessibles
do not expose). All 8 keys type-b probe-verified on dynabook
(gsettings list-recursively bool values), prior schema+key
pairs excluded. Typing Booster launch carries
``-n typing-booster`` and its relocatable schema is addressed
in ``schema:/path/`` form (BO wiring). Backend scoring
(gsettings), deterministic reset, max 20 steps. Conditions:
no-pack vs explore-pack (setup probe packs: gschema/.mo
dialog_pages rows/negative_rows with window hint; TB pack
generated with --source-file setup/main.py so source-bound
short ja row labels lead the row map).
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-br")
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
    _t("typingbooster-colordictionary-on", "typingbooster",
       _TB, "colordictionary", "true", _TB_LAUNCH,
       "Typing Booster"),
    _t("typingbooster-colorspellcheck-on", "typingbooster",
       _TB, "colorspellcheck", "true", _TB_LAUNCH,
       "Typing Booster"),
    _t("typingbooster-coloruserdb-on", "typingbooster", _TB,
       "coloruserdb", "true", _TB_LAUNCH, "Typing Booster"),
    _t("typingbooster-labeldictionary-on", "typingbooster",
       _TB, "labeldictionary", "true", _TB_LAUNCH,
       "Typing Booster"),
    _t("typingbooster-avoidforwardkeyevent-on",
       "typingbooster", _TB, "avoidforwardkeyevent", "true",
       _TB_LAUNCH, "Typing Booster"),
    _t("typingbooster-prefercommit-off", "typingbooster", _TB,
       "prefercommit", "false", _TB_LAUNCH, "Typing Booster"),
    _t("ibussetup-enable-by-default-on", "ibussetup",
       _IBUSGEN, "enable-by-default", "true", _IBUS_LAUNCH,
       "IBus Setup"),
    _t("ibussetup-load-unicode-at-startup-on", "ibussetup",
       _IBUSEMOJI, "load-unicode-at-startup", "true",
       _IBUS_LAUNCH, "IBus Setup"),
]
GSETTINGS_KEYS = sorted({
    (_TB, "colordictionary"),
    (_TB, "colorspellcheck"),
    (_TB, "coloruserdb"),
    (_TB, "labeldictionary"),
    (_TB, "avoidforwardkeyevent"),
    (_TB, "prefercommit"),
    (_IBUSGEN, "enable-by-default"),
    (_IBUSEMOJI, "load-unicode-at-startup"),
})
FILES = []
