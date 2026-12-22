"""Unknown-app set AR definitions (frozen 2026-12-18).

App-seen / Task-unseen measurement (Gemini explore review):
apps were all seen in prior unknown sets and are explored at
setup time (cheap arrival probes + isolated lightweight
exploration, eval/probe_arrival.py) before the with-pack
condition; the 8 task keys are fresh literals never used in
any prior set, chosen from .desktop names and gsettings schema
key names only, all 8 type-b probe-verified on dynabook
2026-12-18.  Backend scoring (gsettings), deterministic reset,
max 20 steps.  Conditions: no-pack vs explore-pack.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-ar")
APP_PATTERNS = {
    "epiphany": ("epiphany", "ウェブ", "Web", "Epiphany"),
    "calendar": ("gnome-calendar", "カレンダー", "Calendar"),
    "maps": ("gnome-maps", "マップ", "Maps", "地図"),
    "snapshot": ("snapshot", "カメラ", "Snapshot", "Camera"),
}
TITLE_PATTERNS = {
    "epiphany": ("ウェブ", "Web", "Epiphany", "about"),
    "calendar": ("カレンダー", "Calendar"),
    "maps": ("マップ", "Maps", "地図"),
    "snapshot": ("カメラ", "Snapshot", "Camera"),
}
APP_PROCESSES = {
    "epiphany": "epiphany",
    "calendar": "gnome-calendar",
    "maps": "gnome-maps",
    "snapshot": "snapshot",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_EPIPW = "org.gnome.Epiphany.web:/org/gnome/epiphany/web/"
_CAL = "org.gnome.evolution-data-server.calendar"
_MAPS = "org.gnome.Maps"
_SNAP = "org.gnome.Snapshot"

TASKS = [
    _task("epiphany-enable-website-data-storage-off", "epiphany",
          "Turn off enable website data storage in the Web preferences.",
          (f"gsettings set {_EPIPW} enable-website-data-storage true",),
          ("epiphany", "about:blank"),
          _gs(_EPIPW, "enable-website-data-storage", "false"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("website data", "storage", "データ", "保存")),
    _task("calendar-notify-enable-audio-off", "calendar",
          "Turn off notify enable audio in the Calendar preferences.",
          (f"gsettings set {_CAL} notify-enable-audio true",),
          ("gnome-calendar",),
          _gs(_CAL, "notify-enable-audio", "false"),
          "Calendar", labels=("カレンダー", "Calendar"),
          toggle=("audio", "sound", "通知音", "サウンド")),
    _task("calendar-notify-enable-display-off", "calendar",
          "Turn off notify enable display in the Calendar preferences.",
          (f"gsettings set {_CAL} notify-enable-display true",),
          ("gnome-calendar",),
          _gs(_CAL, "notify-enable-display", "false"),
          "Calendar", labels=("カレンダー", "Calendar"),
          toggle=("display", "notification", "通知", "表示")),
    _task("calendar-contacts-reminder-enabled-on", "calendar",
          "Turn on contacts reminder enabled in the Calendar preferences.",
          (f"gsettings set {_CAL} contacts-reminder-enabled false",),
          ("gnome-calendar",),
          _gs(_CAL, "contacts-reminder-enabled", "true"),
          "Calendar", labels=("カレンダー", "Calendar"),
          toggle=("contacts", "reminder", "連絡先", "リマインダー")),
    _task("maps-window-maximized-on", "maps",
          "Turn on window maximized in the Maps preferences.",
          (f"gsettings set {_MAPS} window-maximized false",),
          ("gnome-maps",),
          _gs(_MAPS, "window-maximized", "true"),
          "Maps", labels=("マップ", "Maps"),
          toggle=("maximized", "最大化")),
    _task("snapshot-is-maximized-on", "snapshot",
          "Turn on is maximized in the Camera preferences.",
          (f"gsettings set {_SNAP} is-maximized false",),
          ("snapshot",),
          _gs(_SNAP, "is-maximized", "true"),
          "Camera", labels=("カメラ", "Snapshot"),
          toggle=("maximized", "最大化")),
    _task("calendar-notify-with-tray-off", "calendar",
          "Turn off notify with tray in the Calendar preferences.",
          (f"gsettings set {_CAL} notify-with-tray true",),
          ("gnome-calendar",),
          _gs(_CAL, "notify-with-tray", "false"),
          "Calendar", labels=("カレンダー", "Calendar"),
          toggle=("tray", "notification", "通知", "トレイ")),
    _task("calendar-delete-meeting-on-decline-off", "calendar",
          "Turn off delete meeting on decline in the Calendar preferences.",
          (f"gsettings set {_CAL} delete-meeting-on-decline true",),
          ("gnome-calendar",),
          _gs(_CAL, "delete-meeting-on-decline", "false"),
          "Calendar", labels=("カレンダー", "Calendar"),
          toggle=("decline", "meeting", "辞退", "会議")),
]
GSETTINGS_KEYS = sorted({
    (_EPIPW, "enable-website-data-storage"),
    (_CAL, "notify-enable-audio"),
    (_CAL, "notify-enable-display"),
    (_CAL, "contacts-reminder-enabled"),
    (_MAPS, "window-maximized"),
    (_SNAP, "is-maximized"),
    (_CAL, "notify-with-tray"),
    (_CAL, "delete-meeting-on-decline"),
})
FILES = []
