"""Unknown-app set J definitions (frozen 2026-12-17).

Tenth unknown set, first fresh set after hierarchy anchor +
diff-first snapshot: Settings keys never tuned in A-I/Tier1-3
(clock seconds, hot corners, touchpad disable-while-typing,
event sounds, visual bell) and Zenity dialog shapes never tuned
(checklist, scale, calendar).  Chosen from .desktop + gsettings
key names only; no UI inspection before freeze.  Two conditions,
same definitions: no-pack / with-pack (probe_unknown_f generic
probe).  Backend scoring, deterministic reset, max 20.
Freeze SHA in .sha256 file.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-j")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "datetime": ("gnome-control-center", "設定", "Settings",
                 "日付", "Date", "時刻", "Time"),
    "multitasking": ("gnome-control-center", "設定",
                     "Settings", "マルチタスク",
                     "Multitasking"),
    "mouse": ("gnome-control-center", "設定", "Settings",
              "マウス", "Mouse", "タッチパッド", "Touchpad"),
    "sound": ("gnome-control-center", "設定", "Settings",
              "サウンド", "Sound"),
    "accessibility": ("gnome-control-center", "設定",
                      "Settings", "アクセシビリティ",
                      "Accessibility"),
    "zenity": ("zenity", "選択", "Choice", "カレンダー",
               "Calendar"),
}
TITLE_PATTERNS = APP_PATTERNS
APP_PROCESSES = {
    "datetime": "gnome-control-center",
    "multitasking": "gnome-control-center",
    "mouse": "gnome-control-center",
    "sound": "gnome-control-center",
    "accessibility": "gnome-control-center",
    "zenity": "zenity",
}

def _nonempty(rel):
    return lambda s: bool(
        (s.get("files", {}).get(rel) or "").strip())

def _task(name, app, prompt, reset, launch, check, target,
          labels=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

TASKS = [
    _task("datetime-clock-seconds-on", "datetime",
          "Turn on clock show seconds in the date and time "
          "settings.",
          ("gsettings set org.gnome.desktop.interface "
           "clock-show-seconds false",),
          ("gnome-control-center", "datetime"),
          _gs("org.gnome.desktop.interface",
              "clock-show-seconds", "true"),
          "日付", labels=("Date", "秒", "seconds")),
    _task("multitasking-hot-corners-off", "multitasking",
          "Turn off enable hot corners in the multitasking "
          "settings.",
          ("gsettings set org.gnome.desktop.interface "
           "enable-hot-corners true",),
          ("gnome-control-center", "multitasking"),
          _gs("org.gnome.desktop.interface",
              "enable-hot-corners", "false"),
          "マルチタスク", labels=("Multitasking", "ホットコーナー",
                                  "hot corners")),
    _task("touchpad-disable-while-typing-off", "mouse",
          "Turn off disable while typing for touchpad in the "
          "mouse settings.",
          ("gsettings set "
           "org.gnome.desktop.peripherals.touchpad "
           "disable-while-typing true",),
          ("gnome-control-center", "mouse"),
          _gs("org.gnome.desktop.peripherals.touchpad",
              "disable-while-typing", "false"),
          "マウス", labels=("Mouse", "タッチパッド", "入力中")),
    _task("sound-event-sounds-off", "sound",
          "Turn off event sounds in the sound settings.",
          ("gsettings set org.gnome.desktop.sound "
           "event-sounds true",),
          ("gnome-control-center", "sound"),
          _gs("org.gnome.desktop.sound",
              "event-sounds", "false"),
          "サウンド", labels=("Sound", "イベント", "event")),
    _task("accessibility-visual-bell-on", "accessibility",
          "Turn on visual bell in the accessibility settings.",
          ("gsettings set org.gnome.desktop.wm.preferences "
           "visual-bell false",),
          ("gnome-control-center", "universal-access"),
          _gs("org.gnome.desktop.wm.preferences",
              "visual-bell", "true"),
          "アクセシビリティ", labels=("Accessibility", "視覚",
                                      "visual")),
    _task("zenity-checklist-beta", "zenity",
          "Check beta in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-check.txt",),
          ("sh", "-c",
           "zenity --list --checklist --column=Pick "
           "--column=Choice FALSE alpha FALSE beta FALSE gamma "
           f"> {TESTDIR}/zenity-check.txt"),
          _file("zenity-check.txt", contains="beta"),
          "beta", labels=("OK", "alpha", "gamma")),
    _task("zenity-scale-70", "zenity",
          "Set the scale to 70 and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-scale.txt",),
          ("sh", "-c",
           "zenity --scale --value=20 --min-value=0 "
           f"--max-value=100 > {TESTDIR}/zenity-scale.txt"),
          _file("zenity-scale.txt", contains="70"),
          "70", labels=("OK",)),
    _task("zenity-calendar-ok", "zenity",
          "Press OK in the calendar dialog.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-cal.txt",),
          ("sh", "-c",
           "zenity --calendar --day=15 --month=6 --year=2026 "
           f"> {TESTDIR}/zenity-cal.txt"),
          _nonempty("zenity-cal.txt"),
          "OK", labels=("カレンダー", "Calendar")),
]
GSETTINGS_KEYS = sorted({
    ("org.gnome.desktop.interface", "clock-show-seconds"),
    ("org.gnome.desktop.interface", "enable-hot-corners"),
    ("org.gnome.desktop.peripherals.touchpad",
     "disable-while-typing"),
    ("org.gnome.desktop.sound", "event-sounds"),
    ("org.gnome.desktop.wm.preferences", "visual-bell"),
})
FILES = ["zenity-check.txt", "zenity-scale.txt",
         "zenity-cal.txt"]
