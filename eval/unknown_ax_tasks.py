"""Unknown-app set AX definitions (frozen 2026-12-18).

App-seen / Task-unseen, dialog target-row identification
measurement (post-AW: pack dialog_pages carry structured
rows key-words -> row labels from local gschema summary +
.mo quoted column names; dialog-row rule flips the
identified row inside the nested prefs dialog; live
nested focus chain).  App (System Monitor) seen in prior
sets; the 8 task keys are fresh literals never used in
any prior set (proctree col-16..23-visible), chosen from
.desktop names and gsettings schema key names only, all
8 type-b probe-verified on dynabook 2026-12-18.
Backend scoring (gsettings), deterministic reset, max 20
steps.  Conditions: no-pack vs explore-pack.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-ax")
APP_PATTERNS = {
    "sysmon": ("gnome-system-monitor", "システムモニター",
               "System Monitor"),
}
TITLE_PATTERNS = {
    "sysmon": ("システムモニター", "System Monitor"),
}
APP_PROCESSES = {
    "sysmon": "gnome-system-monitor",
}

def _task(name, prompt, reset, check):
    return Tier1Task(name, "sysmon", prompt, reset,
                     ("gnome-system-monitor",), check,
                     "System Monitor", max_steps=20,
                     target_labels=("システムモニター",),
                     toggle_labels=("col", "列", "visible", "表示"),
                     app_patterns=APP_PATTERNS["sysmon"],
                     title_patterns=TITLE_PATTERNS["sysmon"])

_PROC = "org.gnome.gnome-system-monitor.proctree"

def _on(n):
    return _task(f"sysmon-col-{n}-visible-on",
                 f"Turn on col {n} visible in the System "
                 "Monitor preferences.",
                 (f"gsettings set {_PROC} col-{n}-visible false",),
                 _gs(_PROC, f"col-{n}-visible", "true"))

TASKS = [_on(n) for n in (16, 17, 18, 19, 20, 21, 22)] + [
    _task("sysmon-col-23-visible-off",
          "Turn off col 23 visible in the System Monitor "
          "preferences.",
          (f"gsettings set {_PROC} col-23-visible true",),
          _gs(_PROC, "col-23-visible", "false")),
]
GSETTINGS_KEYS = sorted(
    (_PROC, f"col-{n}-visible") for n in range(16, 24))
FILES = []
