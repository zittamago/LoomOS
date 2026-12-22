"""Unknown-app set AQ definitions (frozen 2026-12-18).

Forty-third unknown set, post-AP on fresh literals: 8 tasks
across 6 desktop apps (Web x3, Papers, Showtime, Calendar,
System Monitor, Files), chosen from .desktop names and
gsettings schema key names only (all prior unknown-set keys
excluded).  All 8 keys probe-verified present (type b) on
dynabook 2026-12-18.  Epiphany.web relocatable schema path
included.  Backend scoring (gsettings), deterministic reset,
max 20 steps.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-aq")
APP_PATTERNS = {
    "epiphany": ("epiphany", "ウェブ", "Web", "Epiphany"),
    "papers": ("papers", "ドキュメントビューアー", "Papers",
               "Document Viewer"),
    "showtime": ("showtime", "Showtime", "ビデオ", "Video"),
    "calendar": ("gnome-calendar", "カレンダー", "Calendar"),
    "sysmon": ("gnome-system-monitor", "システムモニター",
               "System Monitor"),
    "nautilus": ("nautilus", "ファイル", "Files"),
}
TITLE_PATTERNS = {
    "epiphany": ("ウェブ", "Web", "Epiphany", "about"),
    "papers": ("ドキュメント", "Papers", "Document"),
    "showtime": ("Showtime", "ビデオ", "Video"),
    "calendar": ("カレンダー", "Calendar"),
    "sysmon": ("システムモニター", "System Monitor"),
    "nautilus": ("ファイル", "Files", "ホーム", "Home"),
}
APP_PROCESSES = {
    "epiphany": "epiphany",
    "papers": "papers",
    "showtime": "showtime",
    "calendar": "gnome-calendar",
    "sysmon": "gnome-system-monitor",
    "nautilus": "nautilus",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_EPIPW = "org.gnome.Epiphany.web:/org/gnome/epiphany/web/"
_PAPD = "org.gnome.Papers.Default"
_SHOW = "org.gnome.Showtime.State"
_CAL = "org.gnome.evolution-data-server.calendar"
_SYSM = "org.gnome.gnome-system-monitor"
_NAUT = "org.gnome.nautilus.preferences"

TASKS = [
    _task("epiphany-enable-site-specific-quirks-off", "epiphany",
          "Turn off enable site specific quirks in the Web preferences.",
          (f"gsettings set {_EPIPW} enable-site-specific-quirks true",),
          ("epiphany", "about:blank"),
          _gs(_EPIPW, "enable-site-specific-quirks", "false"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("site specific", "quirks", "互換")),
    _task("papers-window-maximized-on", "papers",
          "Turn on window maximized in the Papers preferences.",
          (f"gsettings set {_PAPD} window-maximized false",),
          ("papers",),
          _gs(_PAPD, "window-maximized", "true"),
          "Papers", labels=("ドキュメント", "Papers"),
          toggle=("maximized", "maximise", "最大化")),
    _task("showtime-is-maximized-on", "showtime",
          "Turn on is maximized in the Showtime preferences.",
          (f"gsettings set {_SHOW} is-maximized false",),
          ("showtime",),
          _gs(_SHOW, "is-maximized", "true"),
          "Showtime", labels=("Showtime", "ビデオ"),
          toggle=("maximized", "最大化")),
    _task("calendar-notify-completed-tasks-off", "calendar",
          "Turn off notify completed tasks in the Calendar preferences.",
          (f"gsettings set {_CAL} notify-completed-tasks true",),
          ("gnome-calendar",),
          _gs(_CAL, "notify-completed-tasks", "false"),
          "Calendar", labels=("カレンダー", "Calendar"),
          toggle=("completed tasks", "notify", "通知", "完了")),
    _task("epiphany-enable-user-js-off", "epiphany",
          "Turn off enable user js in the Web preferences.",
          (f"gsettings set {_EPIPW} enable-user-js true",),
          ("epiphany", "about:blank"),
          _gs(_EPIPW, "enable-user-js", "false"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("user js", "javascript", "スクリプト")),
    _task("sysmon-resources-memory-in-iec-on", "sysmon",
          "Turn on resources memory in iec in the System Monitor preferences.",
          (f"gsettings set {_SYSM} resources-memory-in-iec false",),
          ("gnome-system-monitor",),
          _gs(_SYSM, "resources-memory-in-iec", "true"),
          "System Monitor", labels=("システムモニター",),
          toggle=("memory", "iec", "メモリ")),
    _task("epiphany-enable-webextensions-off", "epiphany",
          "Turn off enable webextensions in the Web preferences.",
          (f"gsettings set {_EPIPW} enable-webextensions true",),
          ("epiphany", "about:blank"),
          _gs(_EPIPW, "enable-webextensions", "false"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("webextensions", "extensions", "拡張機能")),
    _task("nautilus-migrated-gtk-settings-off", "nautilus",
          "Turn off migrated gtk settings in the Files preferences.",
          (f"gsettings set {_NAUT} migrated-gtk-settings true",),
          ("nautilus",),
          _gs(_NAUT, "migrated-gtk-settings", "false"),
          "Files", labels=("ファイル", "Files"),
          toggle=("migrated", "gtk", "移行")),
]
GSETTINGS_KEYS = sorted({
    (_EPIPW, "enable-site-specific-quirks"),
    (_PAPD, "window-maximized"),
    (_SHOW, "is-maximized"),
    (_CAL, "notify-completed-tasks"),
    (_EPIPW, "enable-user-js"),
    (_SYSM, "resources-memory-in-iec"),
    (_EPIPW, "enable-webextensions"),
    (_NAUT, "migrated-gtk-settings"),
})
FILES = []
