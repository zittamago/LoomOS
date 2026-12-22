"""Unknown-app set AV definitions (frozen 2026-12-18).

App-seen / Task-unseen, prefs-explore precedence inside
an arrived dialog measurement (post-AU: explore fired 0
times; generic-menu/model menu suppressed, visible-target
decline narrowed): apps (Web, System Monitor) seen in
prior sets; explore-pack condition carries gtk_actions
plus dialog_pages from eval/probe_gschema_map.py.  The 8
task keys are fresh literals never used in any prior set,
chosen from .desktop names and gsettings schema key names
only, all 8 type-b probe-verified on dynabook 2026-12-18.
One lockdown key is a negative-map case.
Backend scoring (gsettings), deterministic reset, max 20
steps.  Conditions: no-pack vs explore-pack.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-av")
APP_PATTERNS = {
    "epiphany": ("epiphany", "ウェブ", "Web", "Epiphany"),
    "sysmon": ("gnome-system-monitor", "システムモニター",
               "System Monitor"),
}
TITLE_PATTERNS = {
    "epiphany": ("ウェブ", "Web", "Epiphany", "about",
                 "Blank page"),
    "sysmon": ("システムモニター", "System Monitor"),
}
APP_PROCESSES = {
    "epiphany": "epiphany",
    "sysmon": "gnome-system-monitor",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_UI = "org.gnome.Epiphany.ui"
_LOCK = "org.gnome.Epiphany.lockdown"
_PROC = "org.gnome.gnome-system-monitor.proctree"

TASKS = [
    _task("epiphany-webkit-internal-on", "epiphany",
          "Turn on webkit features page show internal in the Web preferences.",
          (f"gsettings set {_UI} webkit-features-page-show-internal false",),
          ("epiphany", "about:blank"),
          _gs(_UI, "webkit-features-page-show-internal", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("webkit", "internal", "機能")),
    _task("epiphany-disable-save-to-disk-on", "epiphany",
          "Turn on disable save to disk in the Web preferences.",
          (f"gsettings set {_LOCK} disable-save-to-disk false",),
          ("epiphany", "about:blank"),
          _gs(_LOCK, "disable-save-to-disk", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("save to disk", "保存", "disable")),
    _task("sysmon-col-0-visible-off", "sysmon",
          "Turn off col 0 visible in the System Monitor preferences.",
          (f"gsettings set {_PROC} col-0-visible true",),
          ("gnome-system-monitor",),
          _gs(_PROC, "col-0-visible", "false"),
          "System Monitor", labels=("システムモニター",),
          toggle=("col", "列", "visible", "表示")),
    _task("sysmon-col-1-visible-on", "sysmon",
          "Turn on col 1 visible in the System Monitor preferences.",
          (f"gsettings set {_PROC} col-1-visible false",),
          ("gnome-system-monitor",),
          _gs(_PROC, "col-1-visible", "true"),
          "System Monitor", labels=("システムモニター",),
          toggle=("col", "列", "visible", "表示")),
    _task("sysmon-col-4-visible-on", "sysmon",
          "Turn on col 4 visible in the System Monitor preferences.",
          (f"gsettings set {_PROC} col-4-visible false",),
          ("gnome-system-monitor",),
          _gs(_PROC, "col-4-visible", "true"),
          "System Monitor", labels=("システムモニター",),
          toggle=("col", "列", "visible", "表示")),
    _task("sysmon-col-6-visible-on", "sysmon",
          "Turn on col 6 visible in the System Monitor preferences.",
          (f"gsettings set {_PROC} col-6-visible false",),
          ("gnome-system-monitor",),
          _gs(_PROC, "col-6-visible", "true"),
          "System Monitor", labels=("システムモニター",),
          toggle=("col", "列", "visible", "表示")),
    _task("sysmon-col-7-visible-on", "sysmon",
          "Turn on col 7 visible in the System Monitor preferences.",
          (f"gsettings set {_PROC} col-7-visible false",),
          ("gnome-system-monitor",),
          _gs(_PROC, "col-7-visible", "true"),
          "System Monitor", labels=("システムモニター",),
          toggle=("col", "列", "visible", "表示")),
    _task("sysmon-col-8-visible-off", "sysmon",
          "Turn off col 8 visible in the System Monitor preferences.",
          (f"gsettings set {_PROC} col-8-visible true",),
          ("gnome-system-monitor",),
          _gs(_PROC, "col-8-visible", "false"),
          "System Monitor", labels=("システムモニター",),
          toggle=("col", "列", "visible", "表示")),
]
GSETTINGS_KEYS = sorted({
    (_UI, "webkit-features-page-show-internal"),
    (_LOCK, "disable-save-to-disk"),
    (_PROC, "col-0-visible"),
    (_PROC, "col-1-visible"),
    (_PROC, "col-4-visible"),
    (_PROC, "col-6-visible"),
    (_PROC, "col-7-visible"),
    (_PROC, "col-8-visible"),
})
FILES = []
