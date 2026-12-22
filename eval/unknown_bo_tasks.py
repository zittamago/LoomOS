"""Unknown-app set BO definitions (frozen 2026-12-18).

IBus Setup / Typing Booster seam set (post-BN): 8 fresh
bool keys, IBus Setup general+panel x4 / Typing Booster
x4. Chosen from .desktop names + gsettings schema key
names only; no UI labels viewed before freeze beyond the
BN trajectory re-reading that diagnosed the seams; all 8
keys type-b probe-verified on dynabook, prior schema+key
pairs excluded. Wiring fixes from BN: Typing Booster
launch carries ``-n typing-booster`` (without it the
setup tool prints help and exits) and its relocatable
schema is addressed in ``schema:/path/`` form for
reset/scoring; app/title patterns are exact app names
(no generic Preferences/IBus substring that matched the
leftover Anthy dialog). Backend scoring (gsettings),
deterministic reset, max 20 steps. Conditions: no-pack
vs explore-pack (setup probe packs: gschema/.mo
dialog_pages rows/negative_rows with window hint).
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-bo")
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
    # cmdline is python3 .../ibus-typing-booster/setup/
    # main.py -n typing-booster; the wrapper name never
    # appears, so cleanup must match the script path.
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
    _t("ibussetup-use-xmodmap-off", "ibussetup",
       _IBUSGEN, "use-xmodmap", "false",
       _IBUS_LAUNCH, "IBus Setup"),
    _t("ibussetup-show-icon-on-systray-off", "ibussetup",
       _IBUSPANEL, "show-icon-on-systray", "false",
       _IBUS_LAUNCH, "IBus Setup"),
    _t("ibussetup-use-custom-font-on", "ibussetup",
       _IBUSPANEL, "use-custom-font", "true",
       _IBUS_LAUNCH, "IBus Setup"),
    _t("ibussetup-use-system-keyboard-layout-on",
       "ibussetup", _IBUSGEN,
       "use-system-keyboard-layout", "true",
       _IBUS_LAUNCH, "IBus Setup"),
    _t("typingbooster-asciidigits-on", "typingbooster",
       _TB, "asciidigits", "true",
       _TB_LAUNCH, "Typing Booster"),
    _t("typingbooster-shownumberofcandidates-on",
       "typingbooster", _TB, "shownumberofcandidates",
       "true", _TB_LAUNCH, "Typing Booster"),
    _t("typingbooster-useibuskeymap-on", "typingbooster",
       _TB, "useibuskeymap", "true",
       _TB_LAUNCH, "Typing Booster"),
    _t("typingbooster-rememberinputmode-off",
       "typingbooster", _TB, "rememberinputmode", "false",
       _TB_LAUNCH, "Typing Booster"),
]
GSETTINGS_KEYS = sorted({
    (_IBUSGEN, "use-xmodmap"),
    (_IBUSPANEL, "show-icon-on-systray"),
    (_IBUSPANEL, "use-custom-font"),
    (_IBUSGEN, "use-system-keyboard-layout"),
    (_TB, "asciidigits"),
    (_TB, "shownumberofcandidates"),
    (_TB, "useibuskeymap"),
    (_TB, "rememberinputmode"),
})
FILES = []
