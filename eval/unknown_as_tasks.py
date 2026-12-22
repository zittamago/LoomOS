"""Unknown-app set AS definitions (frozen 2026-12-18).

App-seen / Task-unseen, seed-exploration measurement: apps
(Web, Calendar, System Monitor) were seen in prior sets and
are explored at setup time seeded from cheap probes
(app.preferences activation, hamburger focus press,
popover/dialog as separate screen; eval/probe_arrival.py)
before the explore-pack condition, whose pack now also
carries gtk_actions consumed at runtime (pack-gtk-action).
The 8 task keys are fresh literals never used in any prior
set, chosen from .desktop names and gsettings schema key
names only, all 8 type-b probe-verified on dynabook
2026-12-18.  Backend scoring (gsettings), deterministic
reset, max 20 steps.  Conditions: no-pack vs explore-pack.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-as")
APP_PATTERNS = {
    "epiphany": ("epiphany", "ウェブ", "Web", "Epiphany"),
    "calendar": ("gnome-calendar", "カレンダー", "Calendar"),
    "sysmon": ("gnome-system-monitor", "システムモニター",
               "System Monitor"),
}
TITLE_PATTERNS = {
    "epiphany": ("ウェブ", "Web", "Epiphany", "about"),
    "calendar": ("カレンダー", "Calendar"),
    "sysmon": ("システムモニター", "System Monitor"),
}
APP_PROCESSES = {
    "epiphany": "epiphany",
    "calendar": "gnome-calendar",
    "sysmon": "gnome-system-monitor",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_CAL = "org.gnome.evolution-data-server.calendar"
_EPIPUI = "org.gnome.Epiphany.ui"
_EPIPSYNC = "org.gnome.Epiphany.sync"
_DISKS = "org.gnome.gnome-system-monitor.disksview"

TASKS = [
    _task("calendar-defall-reminder-enabled-on", "calendar",
          "Turn on defall reminder enabled in the Calendar preferences.",
          (f"gsettings set {_CAL} defall-reminder-enabled false",),
          ("gnome-calendar",),
          _gs(_CAL, "defall-reminder-enabled", "true"),
          "Calendar", labels=("カレンダー", "Calendar"),
          toggle=("reminder", "リマインダー", "通知")),
    _task("calendar-notify-window-on-top-off", "calendar",
          "Turn off notify window on top in the Calendar preferences.",
          (f"gsettings set {_CAL} notify-window-on-top true",),
          ("gnome-calendar",),
          _gs(_CAL, "notify-window-on-top", "false"),
          "Calendar", labels=("カレンダー", "Calendar"),
          toggle=("on top", "最前面", "通知", "window")),
    _task("calendar-notify-last-snooze-from-start-on", "calendar",
          "Turn on notify last snooze from start in the Calendar preferences.",
          (f"gsettings set {_CAL} notify-last-snooze-from-start false",),
          ("gnome-calendar",),
          _gs(_CAL, "notify-last-snooze-from-start", "true"),
          "Calendar", labels=("カレンダー", "Calendar"),
          toggle=("snooze", "スヌーズ", "通知")),
    _task("epiphany-expand-tabs-bar-off", "epiphany",
          "Turn off expand tabs bar in the Web preferences.",
          (f"gsettings set {_EPIPUI} expand-tabs-bar true",),
          ("epiphany", "about:blank"),
          _gs(_EPIPUI, "expand-tabs-bar", "false"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("tabs bar", "タブバー", "タブ")),
    _task("epiphany-keep-window-open-on", "epiphany",
          "Turn on keep window open in the Web preferences.",
          (f"gsettings set {_EPIPUI} keep-window-open false",),
          ("epiphany", "about:blank"),
          _gs(_EPIPUI, "keep-window-open", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("keep window", "ウィンドウ", "window")),
    _task("epiphany-sync-bookmarks-enabled-on", "epiphany",
          "Turn on sync bookmarks enabled in the Web preferences.",
          (f"gsettings set {_EPIPSYNC} sync-bookmarks-enabled false",),
          ("epiphany", "about:blank"),
          _gs(_EPIPSYNC, "sync-bookmarks-enabled", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("bookmarks", "ブックマーク", "sync", "同期")),
    _task("sysmon-col-device-visible-off", "sysmon",
          "Turn off col device visible in the System Monitor preferences.",
          (f"gsettings set {_DISKS} col-device-visible true",),
          ("gnome-system-monitor",),
          _gs(_DISKS, "col-device-visible", "false"),
          "System Monitor", labels=("システムモニター",),
          toggle=("device", "デバイス")),
    _task("sysmon-col-directory-visible-off", "sysmon",
          "Turn off col directory visible in the System Monitor preferences.",
          (f"gsettings set {_DISKS} col-directory-visible true",),
          ("gnome-system-monitor",),
          _gs(_DISKS, "col-directory-visible", "false"),
          "System Monitor", labels=("システムモニター",),
          toggle=("directory", "ディレクトリ")),
]
GSETTINGS_KEYS = sorted({
    (_CAL, "defall-reminder-enabled"),
    (_CAL, "notify-window-on-top"),
    (_CAL, "notify-last-snooze-from-start"),
    (_EPIPUI, "expand-tabs-bar"),
    (_EPIPUI, "keep-window-open"),
    (_EPIPSYNC, "sync-bookmarks-enabled"),
    (_DISKS, "col-device-visible"),
    (_DISKS, "col-directory-visible"),
})
FILES = []
