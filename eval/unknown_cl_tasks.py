"""Unknown-app set CL definitions (frozen 2026-12-19).

Fresh strict bool keys: full-schema scan on dynabook
2026-12-19 found only 22 bool keys whose name appears in
no prior unknown_*_tasks.py (lockdown / login-screen /
wwan / inspector / night-light / needs-term / sysmon col
f-string keys already used in AX).  CL takes 8 of them:
night-light-enabled (Settings display row), inspector
dark / record-events, wwan unlock-sim, login-screen
enable-password-authentication, lockdown
disable-application-handlers / disable-command-line /
disable-log-out.  Lockdown/login keys may be
designed-unclosable (deny schema / dconf lock, cf. BZ/CG);
counted as-is, no rerun.  Type-b + writable probe-verified
on dynabook 2026-12-19, tasks name only the key.  Backend
scoring (gsettings), deterministic reset, max 20 steps.
Conditions: no-pack vs explore-pack.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-cl")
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

TASKS = [
    _t("settings-night-light-enabled-on",
       "org.gnome.settings-daemon.plugins.color",
       "night-light-enabled", "true"),
    _t("settings-dark-on",
       "org.gtk.gtk4.Inspector.Recorder", "dark", "true"),
    _t("settings-record-events-on",
       "org.gtk.gtk4.Inspector.Recorder",
       "record-events", "true"),
    _t("settings-unlock-sim-on",
       "org.gnome.settings-daemon.plugins.wwan",
       "unlock-sim", "true"),
    _t("settings-enable-password-authentication-off",
       "org.gnome.login-screen",
       "enable-password-authentication", "false"),
    _t("settings-disable-application-handlers-on",
       "org.gnome.desktop.lockdown",
       "disable-application-handlers", "true"),
    _t("settings-disable-command-line-on",
       "org.gnome.desktop.lockdown",
       "disable-command-line", "true"),
    _t("settings-disable-log-out-on",
       "org.gnome.desktop.lockdown",
       "disable-log-out", "true"),
]
GSETTINGS_KEYS = sorted({
    ("org.gnome.settings-daemon.plugins.color",
     "night-light-enabled"),
    ("org.gtk.gtk4.Inspector.Recorder", "dark"),
    ("org.gtk.gtk4.Inspector.Recorder", "record-events"),
    ("org.gnome.settings-daemon.plugins.wwan", "unlock-sim"),
    ("org.gnome.login-screen",
     "enable-password-authentication"),
    ("org.gnome.desktop.lockdown",
     "disable-application-handlers"),
    ("org.gnome.desktop.lockdown", "disable-command-line"),
    ("org.gnome.desktop.lockdown", "disable-log-out"),
})
FILES = []
