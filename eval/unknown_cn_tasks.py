"""Unknown-app set CN definitions (frozen 2026-12-19).

Fresh remainder: full-schema scan on dynabook 2026-12-19
(used-key list from every prior unknown_*_tasks.py) found
only 4 bool keys whose name appears in no prior set, all
lockdown (disable-print-setup, disable-user-switching,
mount-removable-storage-devices-as-read-only,
user-administration-disabled; designed-unclosable deny
schema, counted as-is) -- toolkit-accessibility excluded
(turning it off breaks AT-SPI observation itself).  CN
takes those 4 plus 4 fresh schema+key pairs whose key
name was used under other schemas (movement countdown /
notify, media-handling automount, proxy.http enabled).
Type-b + writable probe-verified on dynabook 2026-12-19,
tasks name only the key.  Backend scoring (gsettings),
deterministic reset, max 20 steps.  Conditions: no-pack
vs explore-pack.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-cn")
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

def _t(name, schema, key, want):
    return _task(name, "settings",
        f"Turn {'on' if want=='true' else 'off'} "
        f"{key.replace('-', ' ')} in the Settings preferences.",
        (f"gsettings set {schema} {key} "
         f"{'false' if want=='true' else 'true'}",),
        ("gnome-control-center",),
        _gs(schema, key, want), "Settings",
        labels=("Settings",), toggle=tuple(key.split("-")))

_LOCK = "org.gnome.desktop.lockdown"
_MOVE = "org.gnome.desktop.break-reminders.movement"
TASKS = [
    _t("settings-disable-print-setup-on", _LOCK,
       "disable-print-setup", "true"),
    _t("settings-disable-user-switching-on", _LOCK,
       "disable-user-switching", "true"),
    _t("settings-mount-removable-read-only-on", _LOCK,
       "mount-removable-storage-devices-as-read-only",
       "true"),
    _t("settings-user-administration-disabled-on", _LOCK,
       "user-administration-disabled", "true"),
    _t("settings-movement-countdown-on", _MOVE,
       "countdown", "true"),
    _t("settings-movement-notify-off", _MOVE,
       "notify", "false"),
    _t("settings-automount-off",
       "org.gnome.desktop.media-handling",
       "automount", "false"),
    _t("settings-proxy-http-enabled-on",
       "org.gnome.system.proxy.http", "enabled", "true"),
]
GSETTINGS_KEYS = sorted({
    (_LOCK, "disable-print-setup"),
    (_LOCK, "disable-user-switching"),
    (_LOCK, "mount-removable-storage-devices-as-read-only"),
    (_LOCK, "user-administration-disabled"),
    (_MOVE, "countdown"),
    (_MOVE, "notify"),
    ("org.gnome.desktop.media-handling", "automount"),
    ("org.gnome.system.proxy.http", "enabled"),
})
FILES = []
