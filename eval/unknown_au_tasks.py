"""Unknown-app set AU definitions (frozen 2026-12-18).

App-seen / Task-unseen, dialog page transition + local
gschema/po entry/negative map measurement: apps (Web,
System Monitor) seen in prior sets; explore-pack condition
carries gtk_actions (AT) plus dialog_pages built at setup
time by eval/probe_gschema_map.py from the installed
gschema.xml + locale translations (entry labels per page,
negative labels known not on a page).  The 8 task keys are
fresh literals never used in any prior set, chosen from
.desktop names and gsettings schema key names only, all 8
type-b probe-verified on dynabook 2026-12-18.  Two lockdown
keys are negative-map cases (no preferences row expected).
Backend scoring (gsettings), deterministic reset, max 20
steps.  Conditions: no-pack vs explore-pack.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-au")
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
_SYNC = "org.gnome.Epiphany.sync"
_LOCK = "org.gnome.Epiphany.lockdown"
_PROC = "org.gnome.gnome-system-monitor.proctree"

TASKS = [
    _task("epiphany-webkit-features-page-on", "epiphany",
          "Turn on webkit features page in the Web preferences.",
          (f"gsettings set {_UI} webkit-features-page false",),
          ("epiphany", "about:blank"),
          _gs(_UI, "webkit-features-page", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("webkit", "features", "機能")),
    _task("epiphany-sync-with-firefox-on", "epiphany",
          "Turn on sync with firefox in the Web preferences.",
          (f"gsettings set {_SYNC} sync-with-firefox false",),
          ("epiphany", "about:blank"),
          _gs(_SYNC, "sync-with-firefox", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("firefox", "sync", "同期")),
    _task("epiphany-disable-context-menu-on", "epiphany",
          "Turn on disable context menu in the Web preferences.",
          (f"gsettings set {_LOCK} disable-context-menu false",),
          ("epiphany", "about:blank"),
          _gs(_LOCK, "disable-context-menu", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("context menu", "コンテキスト", "disable")),
    _task("epiphany-disable-quit-on", "epiphany",
          "Turn on disable quit in the Web preferences.",
          (f"gsettings set {_LOCK} disable-quit false",),
          ("epiphany", "about:blank"),
          _gs(_LOCK, "disable-quit", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("quit", "終了", "disable")),
    _task("sysmon-col-3-visible-on", "sysmon",
          "Turn on col 3 visible in the System Monitor preferences.",
          (f"gsettings set {_PROC} col-3-visible false",),
          ("gnome-system-monitor",),
          _gs(_PROC, "col-3-visible", "true"),
          "System Monitor", labels=("システムモニター",),
          toggle=("col", "列", "visible", "表示")),
    _task("sysmon-col-5-visible-off", "sysmon",
          "Turn off col 5 visible in the System Monitor preferences.",
          (f"gsettings set {_PROC} col-5-visible true",),
          ("gnome-system-monitor",),
          _gs(_PROC, "col-5-visible", "false"),
          "System Monitor", labels=("システムモニター",),
          toggle=("col", "列", "visible", "表示")),
    _task("sysmon-col-14-visible-on", "sysmon",
          "Turn on col 14 visible in the System Monitor preferences.",
          (f"gsettings set {_PROC} col-14-visible false",),
          ("gnome-system-monitor",),
          _gs(_PROC, "col-14-visible", "true"),
          "System Monitor", labels=("システムモニター",),
          toggle=("col", "列", "visible", "表示")),
    _task("sysmon-col-9-visible-on", "sysmon",
          "Turn on col 9 visible in the System Monitor preferences.",
          (f"gsettings set {_PROC} col-9-visible false",),
          ("gnome-system-monitor",),
          _gs(_PROC, "col-9-visible", "true"),
          "System Monitor", labels=("システムモニター",),
          toggle=("col", "列", "visible", "表示")),
]
GSETTINGS_KEYS = sorted({
    (_UI, "webkit-features-page"),
    (_SYNC, "sync-with-firefox"),
    (_LOCK, "disable-context-menu"),
    (_LOCK, "disable-quit"),
    (_PROC, "col-3-visible"),
    (_PROC, "col-5-visible"),
    (_PROC, "col-14-visible"),
    (_PROC, "col-9-visible"),
})
FILES = []
