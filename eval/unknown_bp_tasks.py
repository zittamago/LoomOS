"""Unknown-app set BP definitions (frozen 2026-12-18).

Sidebar page tab walk set (post-BO): 8 fresh bool keys,
Typing Booster x6 / IBus Setup panel x2. Chosen from
.desktop names + gsettings schema key names only; no UI
labels viewed before freeze beyond the BO trajectory
re-reading that diagnosed the seam (TB page 1 has no chk
rows, only noact sidebar page tabs, so prefs-explore
never fired and the model closed the window); all 8 keys
type-b probe-verified on dynabook (gsettings
list-recursively bool values), prior schema+key pairs
excluded. Typing Booster launch carries
``-n typing-booster`` and its relocatable schema is
addressed in ``schema:/path/`` form (BO wiring).
Backend scoring (gsettings), deterministic reset,
max 20 steps. Conditions: no-pack vs explore-pack
(setup probe packs: gschema/.mo dialog_pages
rows/negative_rows with window hint).
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-bp")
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
    _t("typingbooster-addspaceoncommit-off", "typingbooster",
       _TB, "addspaceoncommit", "false",
       _TB_LAUNCH, "Typing Booster"),
    _t("typingbooster-colorcomposepreview-off",
       "typingbooster", _TB, "colorcomposepreview", "false",
       _TB_LAUNCH, "Typing Booster"),
    _t("typingbooster-disableinterminals-on", "typingbooster",
       _TB, "disableinterminals", "true",
       _TB_LAUNCH, "Typing Booster"),
    _t("typingbooster-labelbusy-off", "typingbooster",
       _TB, "labelbusy", "false",
       _TB_LAUNCH, "Typing Booster"),
    _t("typingbooster-showstatusinfoinaux-on",
       "typingbooster", _TB, "showstatusinfoinaux", "true",
       _TB_LAUNCH, "Typing Booster"),
    _t("typingbooster-tabenable-on", "typingbooster",
       _TB, "tabenable", "true",
       _TB_LAUNCH, "Typing Booster"),
    _t("ibussetup-use-custom-icon-on", "ibussetup",
       _IBUSPANEL, "use-custom-icon", "true",
       _IBUS_LAUNCH, "IBus Setup"),
    _t("ibussetup-use-glyph-from-engine-lang-off",
       "ibussetup", _IBUSPANEL,
       "use-glyph-from-engine-lang", "false",
       _IBUS_LAUNCH, "IBus Setup"),
]
GSETTINGS_KEYS = sorted({
    (_TB, "addspaceoncommit"),
    (_TB, "colorcomposepreview"),
    (_TB, "disableinterminals"),
    (_TB, "labelbusy"),
    (_TB, "showstatusinfoinaux"),
    (_TB, "tabenable"),
    (_IBUSPANEL, "use-custom-icon"),
    (_IBUSPANEL, "use-glyph-from-engine-lang"),
})
FILES = []
