"""Unknown-app set AW definitions (frozen 2026-12-18).

App-seen / Task-unseen, nested-dialog prefs-explore
measurement (post-AV: dialog detection walks all win
nodes; page-press budget fixed): apps (Web, System
Monitor) seen in prior sets; explore-pack condition
carries gtk_actions plus dialog_pages from
eval/probe_gschema_map.py.  The 8 task keys are fresh
literals never used in any prior set, chosen from
.desktop names and gsettings schema key names only,
all 8 type-b probe-verified on dynabook 2026-12-18.
Lockdown keys are negative-map cases.
Backend scoring (gsettings), deterministic reset, max 20
steps.  Conditions: no-pack vs explore-pack.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-aw")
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

_LOCK = "org.gnome.Epiphany.lockdown"
_SYNC = "org.gnome.Epiphany.sync"
_PROC = "org.gnome.gnome-system-monitor.proctree"

TASKS = [
    _task("epiphany-disable-arbitrary-url-on", "epiphany",
          "Turn on disable arbitrary url in the Web preferences.",
          (f"gsettings set {_LOCK} disable-arbitrary-url false",),
          ("epiphany", "about:blank"),
          _gs(_LOCK, "disable-arbitrary-url", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("arbitrary", "url", "disable")),
    _task("epiphany-disable-bookmark-editing-on", "epiphany",
          "Turn on disable bookmark editing in the Web preferences.",
          (f"gsettings set {_LOCK} disable-bookmark-editing false",),
          ("epiphany", "about:blank"),
          _gs(_LOCK, "disable-bookmark-editing", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("bookmark", "editing", "disable")),
    _task("epiphany-disable-printing-on", "epiphany",
          "Turn on disable printing in the Web preferences.",
          (f"gsettings set {_LOCK} disable-printing false",),
          ("epiphany", "about:blank"),
          _gs(_LOCK, "disable-printing", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("printing", "print", "disable")),
    _task("epiphany-sync-bookmarks-initial-off", "epiphany",
          "Turn off sync bookmarks initial in the Web preferences.",
          (f"gsettings set {_SYNC} sync-bookmarks-initial true",),
          ("epiphany", "about:blank"),
          _gs(_SYNC, "sync-bookmarks-initial", "false"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("sync", "bookmarks", "initial")),
    _task("sysmon-col-10-visible-on", "sysmon",
          "Turn on col 10 visible in the System Monitor preferences.",
          (f"gsettings set {_PROC} col-10-visible false",),
          ("gnome-system-monitor",),
          _gs(_PROC, "col-10-visible", "true"),
          "System Monitor", labels=("システムモニター",),
          toggle=("col", "列", "visible", "表示")),
    _task("sysmon-col-11-visible-on", "sysmon",
          "Turn on col 11 visible in the System Monitor preferences.",
          (f"gsettings set {_PROC} col-11-visible false",),
          ("gnome-system-monitor",),
          _gs(_PROC, "col-11-visible", "true"),
          "System Monitor", labels=("システムモニター",),
          toggle=("col", "列", "visible", "表示")),
    _task("sysmon-col-13-visible-on", "sysmon",
          "Turn on col 13 visible in the System Monitor preferences.",
          (f"gsettings set {_PROC} col-13-visible false",),
          ("gnome-system-monitor",),
          _gs(_PROC, "col-13-visible", "true"),
          "System Monitor", labels=("システムモニター",),
          toggle=("col", "列", "visible", "表示")),
    _task("sysmon-col-15-visible-off", "sysmon",
          "Turn off col 15 visible in the System Monitor preferences.",
          (f"gsettings set {_PROC} col-15-visible true",),
          ("gnome-system-monitor",),
          _gs(_PROC, "col-15-visible", "false"),
          "System Monitor", labels=("システムモニター",),
          toggle=("col", "列", "visible", "表示")),
]
GSETTINGS_KEYS = sorted({
    (_LOCK, "disable-arbitrary-url"),
    (_LOCK, "disable-bookmark-editing"),
    (_LOCK, "disable-printing"),
    (_SYNC, "sync-bookmarks-initial"),
    (_PROC, "col-10-visible"),
    (_PROC, "col-11-visible"),
    (_PROC, "col-13-visible"),
    (_PROC, "col-15-visible"),
})
FILES = []
