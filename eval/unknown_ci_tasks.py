"""Unknown-app set CI definitions (frozen 2026-12-19).

Fresh strict bool keys (key name absent from every prior
unknown_*_tasks.py; remaining fresh pool is mostly
GUI-less families): remote-desktop negotiate-port (aid
exercise target in Settings remote-desktop panel),
crypto.pgp, evolution-data-server, gtk exampleapp,
inspector recorder.  Type-b probe-verified on dynabook
2026-12-19, tasks name only the key.  Backend scoring
(gsettings), deterministic reset, max 20 steps.
Conditions: no-pack vs explore-pack.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-ci")
APP_PATTERNS = {
    "settings": ("gnome-control-center", "Settings", "設定"),
}
TITLE_PATTERNS = {
    "settings": ("Settings", "設定", "Preferences"),
}
APP_PROCESSES = {
    "settings": "gnome-control-center",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

def _t(name, app, schema, key, want, launch, target):
    return _task(name, app,
        f"Turn {'on' if want=='true' else 'off'} "
        f"{key.replace('-', ' ')} in the {target} preferences.",
        (f"gsettings set {schema} {key} "
         f"{'false' if want=='true' else 'true'}",),
        launch, _gs(schema, key, want), target,
        labels=(target,), toggle=tuple(key.split("-")))

_S = ("gnome-control-center",)
TASKS = [
    _t("settings-negotiate-port-off", "settings", "org.gnome.desktop.remote-desktop.rdp", "negotiate-port", "false", _S, "Settings"),
    _t("settings-ascii-armor-off", "settings", "org.gnome.crypto.pgp", "ascii-armor", "false", _S, "Settings"),
    _t("settings-encrypt-to-self-off", "settings", "org.gnome.crypto.pgp", "encrypt-to-self", "false", _S, "Settings"),
    _t("settings-camel-cipher-load-photos-off", "settings", "org.gnome.evolution-data-server", "camel-cipher-load-photos", "false", _S, "Settings"),
    _t("settings-limit-operations-in-power-saver-mode-on", "settings", "org.gnome.evolution-data-server", "limit-operations-in-power-saver-mode", "true", _S, "Settings"),
    _t("settings-show-words-on", "settings", "org.gtk.exampleapp", "show-words", "true", _S, "Settings"),
    _t("settings-debug-nodes-on", "settings", "org.gtk.gtk4.Inspector.Recorder", "debug-nodes", "true", _S, "Settings"),
    _t("settings-highlight-sequences-on", "settings", "org.gtk.gtk4.Inspector.Recorder", "highlight-sequences", "true", _S, "Settings"),
]
GSETTINGS_KEYS = sorted({
    ("org.gnome.desktop.remote-desktop.rdp", "negotiate-port"),
    ("org.gnome.crypto.pgp", "ascii-armor"),
    ("org.gnome.crypto.pgp", "encrypt-to-self"),
    ("org.gnome.evolution-data-server", "camel-cipher-load-photos"),
    ("org.gnome.evolution-data-server", "limit-operations-in-power-saver-mode"),
    ("org.gtk.exampleapp", "show-words"),
    ("org.gtk.gtk4.Inspector.Recorder", "debug-nodes"),
    ("org.gtk.gtk4.Inspector.Recorder", "highlight-sequences"),
})
FILES = []
