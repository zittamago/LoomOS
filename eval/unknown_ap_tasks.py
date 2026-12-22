"""Unknown-app set AP definitions (frozen 2026-12-18).

Forty-second unknown set, post-AO on fresh literals: 8 tasks
across 6 desktop apps (Web x3, Software, System Monitor,
Papers, Calendar, Showtime), chosen from .desktop names and
gsettings schema key names only (all prior unknown-set keys
excluded).  All 8 keys probe-verified present (type b) on
dynabook 2026-12-18.  Epiphany.web relocatable schema path
included.  Backend scoring (gsettings), deterministic reset,
max 20 steps.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-ap")
APP_PATTERNS = {
    "epiphany": ("epiphany", "ウェブ", "Web", "Epiphany"),
    "software": ("gnome-software", "ソフトウェア", "Software"),
    "sysmon": ("gnome-system-monitor", "システムモニター",
               "System Monitor"),
    "papers": ("papers", "ドキュメントビューアー", "Papers",
               "Document Viewer"),
    "calendar": ("gnome-calendar", "カレンダー", "Calendar"),
    "showtime": ("showtime", "Showtime", "ビデオ", "Video"),
}
TITLE_PATTERNS = {
    "epiphany": ("ウェブ", "Web", "Epiphany", "about"),
    "software": ("ソフトウェア", "Software"),
    "sysmon": ("システムモニター", "System Monitor"),
    "papers": ("ドキュメント", "Papers", "Document"),
    "calendar": ("カレンダー", "Calendar"),
    "showtime": ("Showtime", "ビデオ", "Video"),
}
APP_PROCESSES = {
    "epiphany": "epiphany",
    "software": "gnome-software",
    "sysmon": "gnome-system-monitor",
    "papers": "papers",
    "calendar": "gnome-calendar",
    "showtime": "showtime",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_EPIP = "org.gnome.Epiphany"
_EPIPW = "org.gnome.Epiphany.web:/org/gnome/epiphany/web/"
_SOFT = "org.gnome.software"
_SYSMD = "org.gnome.gnome-system-monitor.disksview"
_PAPD = "org.gnome.Papers.Default"
_CAL = "org.gnome.evolution-data-server.calendar"
_SHOW = "org.gnome.Showtime.State"

TASKS = [
    _task("epiphany-restore-session-delaying-loads-off", "epiphany",
          "Turn off restore session delaying loads in the Web preferences.",
          (f"gsettings set {_EPIP} restore-session-delaying-loads true",),
          ("epiphany", "about:blank"),
          _gs(_EPIP, "restore-session-delaying-loads", "false"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("restore", "delaying", "loads", "セッション")),
    _task("software-external-appstream-system-wide-off", "software",
          "Turn off external appstream system wide in the Software preferences.",
          (f"gsettings set {_SOFT} external-appstream-system-wide true",),
          ("gnome-software",),
          _gs(_SOFT, "external-appstream-system-wide", "false"),
          "Software", labels=("ソフトウェア", "Software"),
          toggle=("external", "appstream", "外部")),
    _task("sysmon-col-type-visible-off", "sysmon",
          "Turn off col type visible in the System Monitor preferences.",
          (f"gsettings set {_SYSMD} col-type-visible true",),
          ("gnome-system-monitor",),
          _gs(_SYSMD, "col-type-visible", "false"),
          "System Monitor", labels=("システムモニター",),
          toggle=("type", "種類", "タイプ")),
    _task("papers-fullscreen-on", "papers",
          "Turn on fullscreen in the Papers preferences.",
          (f"gsettings set {_PAPD} fullscreen false",),
          ("papers",),
          _gs(_PAPD, "fullscreen", "true"),
          "Papers", labels=("ドキュメント", "Papers"),
          toggle=("fullscreen", "full screen", "全画面")),
    _task("epiphany-enable-user-css-off", "epiphany",
          "Turn off enable user css in the Web preferences.",
          (f"gsettings set {_EPIPW} enable-user-css true",),
          ("epiphany", "about:blank"),
          _gs(_EPIPW, "enable-user-css", "false"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("user css", "css", "スタイル")),
    _task("epiphany-use-gnome-fonts-on", "epiphany",
          "Turn on use gnome fonts in the Web preferences.",
          (f"gsettings set {_EPIPW} use-gnome-fonts false",),
          ("epiphany", "about:blank"),
          _gs(_EPIPW, "use-gnome-fonts", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("gnome fonts", "fonts", "フォント")),
    _task("calendar-notify-past-events-off", "calendar",
          "Turn off notify past events in the Calendar preferences.",
          (f"gsettings set {_CAL} notify-past-events true",),
          ("gnome-calendar",),
          _gs(_CAL, "notify-past-events", "false"),
          "Calendar", labels=("カレンダー", "Calendar"),
          toggle=("past events", "notify", "通知", "過去")),
    _task("showtime-looping-on", "showtime",
          "Turn on looping in the Showtime preferences.",
          (f"gsettings set {_SHOW} looping false",),
          ("showtime",),
          _gs(_SHOW, "looping", "true"),
          "Showtime", labels=("Showtime", "ビデオ"),
          toggle=("looping", "loop", "ループ", "繰り返し")),
]
GSETTINGS_KEYS = sorted({
    (_EPIP, "restore-session-delaying-loads"),
    (_SOFT, "external-appstream-system-wide"),
    (_SYSMD, "col-type-visible"),
    (_PAPD, "fullscreen"),
    (_EPIPW, "enable-user-css"),
    (_EPIPW, "use-gnome-fonts"),
    (_CAL, "notify-past-events"),
    (_SHOW, "looping"),
})
FILES = []
