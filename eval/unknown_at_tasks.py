"""Unknown-app set AT definitions (frozen 2026-12-18).

App-seen / Task-unseen, gtk-action arrival measurement: apps
(Web, System Monitor) were seen in prior sets and are explored
at setup time seeded from cheap probes before the explore-pack
condition; set AT adds main-session dialog-arrival verification
(snapshot diff, target-row reach) and the gtk-action settle
rule.  The 8 task keys are fresh literals never used in any
prior set, chosen from .desktop names and gsettings schema key
names only, all 8 type-b probe-verified on dynabook 2026-12-18.
Backend scoring (gsettings), deterministic reset, max 20 steps.
Conditions: no-pack vs explore-pack.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-at")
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

_SYNC = "org.gnome.Epiphany.sync"
_UI = "org.gnome.Epiphany.ui"
_LOCK = "org.gnome.Epiphany.lockdown"
_PROC = "org.gnome.gnome-system-monitor.proctree"

TASKS = [
    _task("epiphany-sync-history-enabled-on", "epiphany",
          "Turn on sync history enabled in the Web preferences.",
          (f"gsettings set {_SYNC} sync-history-enabled false",),
          ("epiphany", "about:blank"),
          _gs(_SYNC, "sync-history-enabled", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("history", "履歴", "sync", "同期")),
    _task("epiphany-sync-open-tabs-enabled-on", "epiphany",
          "Turn on sync open tabs enabled in the Web preferences.",
          (f"gsettings set {_SYNC} sync-open-tabs-enabled false",),
          ("epiphany", "about:blank"),
          _gs(_SYNC, "sync-open-tabs-enabled", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("open tabs", "タブ", "sync", "同期")),
    _task("epiphany-sync-passwords-enabled-on", "epiphany",
          "Turn on sync passwords enabled in the Web preferences.",
          (f"gsettings set {_SYNC} sync-passwords-enabled false",),
          ("epiphany", "about:blank"),
          _gs(_SYNC, "sync-passwords-enabled", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("passwords", "パスワード", "sync", "同期")),
    _task("epiphany-bottom-url-bar-on", "epiphany",
          "Turn on bottom url bar in the Web preferences.",
          (f"gsettings set {_UI} bottom-url-bar false",),
          ("epiphany", "about:blank"),
          _gs(_UI, "bottom-url-bar", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("url bar", "アドレスバー", "bottom", "下")),
    _task("epiphany-disable-history-on", "epiphany",
          "Turn on disable history in the Web preferences.",
          (f"gsettings set {_LOCK} disable-history false",),
          ("epiphany", "about:blank"),
          _gs(_LOCK, "disable-history", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("history", "履歴", "disable", "無効")),
    _task("epiphany-disable-fullscreen-on", "epiphany",
          "Turn on disable fullscreen in the Web preferences.",
          (f"gsettings set {_LOCK} disable-fullscreen false",),
          ("epiphany", "about:blank"),
          _gs(_LOCK, "disable-fullscreen", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("fullscreen", "全画面", "disable", "無効")),
    _task("sysmon-col-2-visible-on", "sysmon",
          "Turn on col 2 visible in the System Monitor preferences.",
          (f"gsettings set {_PROC} col-2-visible false",),
          ("gnome-system-monitor",),
          _gs(_PROC, "col-2-visible", "true"),
          "System Monitor", labels=("システムモニター",),
          toggle=("col", "列", "visible", "表示")),
    _task("sysmon-col-12-visible-off", "sysmon",
          "Turn off col 12 visible in the System Monitor preferences.",
          (f"gsettings set {_PROC} col-12-visible true",),
          ("gnome-system-monitor",),
          _gs(_PROC, "col-12-visible", "false"),
          "System Monitor", labels=("システムモニター",),
          toggle=("col", "列", "visible", "表示")),
]
GSETTINGS_KEYS = sorted({
    (_SYNC, "sync-history-enabled"),
    (_SYNC, "sync-open-tabs-enabled"),
    (_SYNC, "sync-passwords-enabled"),
    (_UI, "bottom-url-bar"),
    (_LOCK, "disable-history"),
    (_LOCK, "disable-fullscreen"),
    (_PROC, "col-2-visible"),
    (_PROC, "col-12-visible"),
})
FILES = []
