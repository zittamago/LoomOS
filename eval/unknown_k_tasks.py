"""Unknown-app set K definitions (frozen 2026-12-17).

Eleventh unknown set, post-J checklist/scale shapes with new
literals (checklist delta, scale 35) plus fresh surfaces never
tuned in A-J/Tier1-3: break-reminder notify-upcoming (eyesight)
and notify-overdue (movement), screensaver idle-activation,
Zenity color-selection / forms / file-selection dialogs.
Chosen from .desktop + gsettings key names only; no UI
inspection before freeze.  Two conditions, same definitions:
no-pack / with-pack (probe_unknown_f generic probe).
Backend scoring, deterministic reset, max 20.
Freeze SHA in .sha256 file.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-k")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "wellbeing": ("gnome-control-center", "設定", "Settings",
                  "ウェルビーイング", "Wellbeing"),
    "privacy": ("gnome-control-center", "設定", "Settings",
                "プライバシー", "Privacy", "画面ロック",
                "Screen Lock"),
    "zenity": ("zenity", "色", "Color", "ファイル", "File"),
}
TITLE_PATTERNS = APP_PATTERNS
APP_PROCESSES = {
    "wellbeing": "gnome-control-center",
    "privacy": "gnome-control-center",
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

_EYE = "org.gnome.desktop.break-reminders.eyesight"
_MOV = "org.gnome.desktop.break-reminders.movement"
_SAV = "org.gnome.desktop.screensaver"

TASKS = [
    _task("zenity-checklist-delta", "zenity",
          "Check delta in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-check.txt",),
          ("sh", "-c",
           "zenity --list --checklist --column=Pick "
           "--column=Choice FALSE alpha FALSE delta FALSE omega "
           f"> {TESTDIR}/zenity-check.txt"),
          _file("zenity-check.txt", contains="delta"),
          "delta", labels=("OK", "alpha", "omega")),
    _task("zenity-scale-35", "zenity",
          "Set the scale to 35 and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-scale.txt",),
          ("sh", "-c",
           "zenity --scale --value=80 --min-value=0 "
           f"--max-value=100 > {TESTDIR}/zenity-scale.txt"),
          _file("zenity-scale.txt", contains="35"),
          "35", labels=("OK",)),
    _task("wellbeing-eyesight-notify-upcoming-on", "wellbeing",
          "Turn on notify upcoming for eye break reminders "
          "in the wellbeing settings.",
          (f"gsettings set {_EYE} notify-upcoming false",),
          ("gnome-control-center", "wellbeing"),
          _gs(_EYE, "notify-upcoming", "true"),
          "ウェルビーイング", labels=("Wellbeing", "目", "eye")),
    _task("wellbeing-movement-notify-overdue-on", "wellbeing",
          "Turn on notify overdue for movement break "
          "reminders in the wellbeing settings.",
          (f"gsettings set {_MOV} notify-overdue false",),
          ("gnome-control-center", "wellbeing"),
          _gs(_MOV, "notify-overdue", "true"),
          "ウェルビーイング",
          labels=("Wellbeing", "運動", "movement")),
    _task("privacy-idle-activation-off", "privacy",
          "Turn off idle activation for screensaver in the "
          "privacy settings.",
          (f"gsettings set {_SAV} idle-activation-enabled true",),
          ("gnome-control-center", "privacy"),
          _gs(_SAV, "idle-activation-enabled", "false"),
          "プライバシー", labels=("Privacy", "画面ロック")),
    _task("zenity-color-ok", "zenity",
          "Press OK in the color dialog.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-color.txt",),
          ("sh", "-c",
           "zenity --color-selection "
           f"> {TESTDIR}/zenity-color.txt"),
          _nonempty("zenity-color.txt"),
          "OK", labels=("色", "Color")),
    _task("zenity-forms-entry", "zenity",
          "Type 'unknown-k' in the entry field and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-forms.txt",),
          ("sh", "-c",
           "zenity --forms --add-entry=Name "
           f"> {TESTDIR}/zenity-forms.txt"),
          _file("zenity-forms.txt", contains="unknown-k"),
          "unknown-k", labels=("OK", "Name")),
    _task("zenity-file-ok", "zenity",
          "Press OK in the file dialog.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-file.txt "
           f"&& touch {_Q}/pick.txt",),
          ("sh", "-c",
           f"zenity --file-selection --filename={TESTDIR}/pick.txt "
           f"> {TESTDIR}/zenity-file.txt"),
          _file("zenity-file.txt", contains="pick.txt"),
          "OK", labels=("ファイル", "File")),
]
GSETTINGS_KEYS = sorted({
    (_EYE, "notify-upcoming"),
    (_MOV, "notify-overdue"),
    (_SAV, "idle-activation-enabled"),
})
FILES = ["zenity-check.txt", "zenity-scale.txt",
         "zenity-color.txt", "zenity-forms.txt",
         "zenity-file.txt"]
