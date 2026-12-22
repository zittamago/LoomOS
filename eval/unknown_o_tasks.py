"""Unknown-app set O definitions (frozen 2026-12-17).

Fifteenth unknown set, post-N shapes: GUI transition map in
setup-pack (1-hop probe, eval/probe_transition.py) and
checklist toggle probe (eval/probe_checklist.py: act/select/
focus/Space/column-keys all fail to toggle the zenity row;
check box is unnamed with no AT-SPI actions).  Fresh
surfaces never tuned in A-N/Tier1-3: zenity radiolist and
calendar, privacy/calendar/datetime/location/media-handling
bool families (pack-probeable allowlist), and an About-panel
copy from the Settings root (transition-map navigation).
Chosen from .desktop + gsettings key names only; no UI
inspection before freeze.  Two conditions: no-pack /
with-pack (probe_unknown_f native pack + transition pack).
Backend scoring, deterministic reset, max 20.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-o")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "settings": ("gnome-control-center", "設定", "Settings",
                 "プライバシー", "Privacy", "カレンダー",
                 "Calendar", "日時", "Date", "位置情報",
                 "Location", "情報", "About"),
    "zenity": ("zenity", "カレンダー", "Calendar", "選択",
               "Select"),
}
TITLE_PATTERNS = APP_PATTERNS
APP_PROCESSES = {"settings": "gnome-control-center",
                 "zenity": "zenity"}

def _task(name, app, prompt, reset, launch, check, target,
          labels=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_PRIV = "org.gnome.desktop.privacy"
_CAL = "org.gnome.desktop.calendar"
_DT = "org.gnome.desktop.datetime"
_LOC = "org.gnome.system.location"
_MEDIA = "org.gnome.desktop.media-handling"

def _clipboard(state, needle):
    return needle in (state.get("files", {})
                      .get("clipboard") or "")

TASKS = [
    _task("zenity-checklist-theta", "zenity",
          "Check theta in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-check.txt",),
          ("sh", "-c",
           "zenity --list --checklist --column=Pick "
           "--column=Choice FALSE alpha FALSE theta FALSE omega "
           f"> {TESTDIR}/zenity-check.txt"),
          _file("zenity-check.txt", contains="theta"),
          "theta", labels=("OK", "alpha", "omega")),
    _task("zenity-radiolist-beta", "zenity",
          "Choose beta in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-radio.txt",),
          ("sh", "-c",
           "zenity --list --radiolist --column=Pick "
           "--column=Choice FALSE alpha FALSE beta FALSE omega "
           f"> {TESTDIR}/zenity-radio.txt"),
          _file("zenity-radio.txt", contains="beta"),
          "beta", labels=("OK", "alpha", "omega")),
    _task("privacy-remember-recent-off", "settings",
          "Turn off remember recent files in the privacy "
          "settings.",
          (f"gsettings set {_PRIV} remember-recent-files true",),
          ("gnome-control-center", "privacy"),
          _gs(_PRIV, "remember-recent-files", "false"),
          "プライバシー", labels=("Privacy",)),
    _task("calendar-show-weekdate-on", "settings",
          "Turn on show week date in the calendar settings.",
          (f"gsettings set {_CAL} show-weekdate false",),
          ("gnome-control-center", "calendar"),
          _gs(_CAL, "show-weekdate", "true"),
          "カレンダー", labels=("Calendar",)),
    _task("datetime-automatic-timezone-on", "settings",
          "Turn on automatic timezone in the date and time "
          "settings.",
          (f"gsettings set {_DT} automatic-timezone false",),
          ("gnome-control-center", "datetime"),
          _gs(_DT, "automatic-timezone", "true"),
          "日時", labels=("Date", "Time")),
    _task("location-enabled-on", "settings",
          "Turn on location services in the privacy settings.",
          (f"gsettings set {_LOC} enabled false",),
          ("gnome-control-center", "privacy"),
          _gs(_LOC, "enabled", "true"),
          "位置情報", labels=("Location", "プライバシー")),
    _task("zenity-calendar-ok", "zenity",
          "Press OK in the calendar dialog.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-cal.txt",),
          ("sh", "-c",
           f"zenity --calendar > {TESTDIR}/zenity-cal.txt"),
          _file("zenity-cal.txt", contains="/"),
          "OK", labels=("カレンダー", "Calendar")),
    _task("settings-about-copy-fedora", "settings",
          "Copy the name Fedora to the clipboard from the "
          "about settings.",
          ("wl-copy --clear || true",),
          ("gnome-control-center",),
          lambda state: _clipboard(state, "Fedora"),
          "Fedora", labels=("情報", "About")),
]
GSETTINGS_KEYS = sorted({
    (_PRIV, "remember-recent-files"),
    (_CAL, "show-weekdate"),
    (_DT, "automatic-timezone"),
    (_LOC, "enabled"),
})
FILES = ["zenity-check.txt", "zenity-radio.txt",
         "zenity-cal.txt"]
