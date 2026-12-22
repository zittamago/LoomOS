"""Unknown-app set Q definitions (frozen 2026-12-17).

Seventeenth unknown set, fresh surfaces never tuned in
A-P/Tier1-3: privacy remove-old-temp/report-technical/
send-software-usage, media automount, wm audible-bell,
mutter attach-modal-dialogs, zenity checklist/radiolist
new literals.  Chosen from .desktop + gsettings key
names only; no UI inspection before freeze.  Two
conditions: no-pack / with-pack.  Backend scoring,
deterministic reset, max 20.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-q")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "settings": ("gnome-control-center", "設定", "Settings",
                 "プライバシー", "Privacy", "メディア",
                 "Media", "マルチタスク", "Multitasking",
                 "サウンド", "Sound"),
    "zenity": ("zenity", "選択", "Select"),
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
_MEDIA = "org.gnome.desktop.media-handling"
_WM = "org.gnome.desktop.wm.preferences"
_MUT = "org.gnome.mutter"

TASKS = [
    _task("zenity-checklist-kappa", "zenity",
          "Check kappa in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-check.txt",),
          ("sh", "-c",
           "zenity --list --checklist --column=Pick "
           "--column=Choice FALSE alpha FALSE kappa FALSE omega "
           f"> {TESTDIR}/zenity-check.txt"),
          _file("zenity-check.txt", contains="kappa"),
          "kappa", labels=("OK", "alpha", "omega")),
    _task("zenity-radiolist-gamma", "zenity",
          "Choose gamma in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-radio.txt",),
          ("sh", "-c",
           "zenity --list --radiolist --column=Pick "
           "--column=Choice FALSE alpha FALSE gamma FALSE omega "
           f"> {TESTDIR}/zenity-radio.txt"),
          _file("zenity-radio.txt", contains="gamma"),
          "gamma", labels=("OK", "alpha", "omega")),
    _task("privacy-remove-old-temp-on", "settings",
          "Turn on remove old temp files in the privacy "
          "settings.",
          (f"gsettings set {_PRIV} remove-old-temp-files false",),
          ("gnome-control-center", "privacy"),
          _gs(_PRIV, "remove-old-temp-files", "true"),
          "プライバシー", labels=("Privacy",)),
    _task("privacy-report-technical-off", "settings",
          "Turn off report technical problems in the privacy "
          "settings.",
          (f"gsettings set {_PRIV} report-technical-problems true",),
          ("gnome-control-center", "privacy"),
          _gs(_PRIV, "report-technical-problems", "false"),
          "プライバシー", labels=("Privacy",)),
    _task("privacy-send-usage-stats-off", "settings",
          "Turn off send software usage stats in the privacy "
          "settings.",
          (f"gsettings set {_PRIV} send-software-usage-stats true",),
          ("gnome-control-center", "privacy"),
          _gs(_PRIV, "send-software-usage-stats", "false"),
          "プライバシー", labels=("Privacy",)),
    _task("media-automount-off", "settings",
          "Turn off automount in the media settings.",
          (f"gsettings set {_MEDIA} automount true",),
          ("gnome-control-center", "removable-media"),
          _gs(_MEDIA, "automount", "false"),
          "メディア", labels=("Media",)),
    _task("wm-audible-bell-off", "settings",
          "Turn off audible bell in the sound settings.",
          (f"gsettings set {_WM} audible-bell true",),
          ("gnome-control-center", "sound"),
          _gs(_WM, "audible-bell", "false"),
          "サウンド", labels=("Sound",)),
    _task("mutter-attach-modal-off", "settings",
          "Turn off attach modal dialogs in the multitasking "
          "settings.",
          (f"gsettings set {_MUT} attach-modal-dialogs true",),
          ("gnome-control-center", "multitasking"),
          _gs(_MUT, "attach-modal-dialogs", "false"),
          "マルチタスク", labels=("Multitasking",)),
]
GSETTINGS_KEYS = sorted({
    (_PRIV, "remove-old-temp-files"),
    (_PRIV, "report-technical-problems"),
    (_PRIV, "send-software-usage-stats"),
    (_MEDIA, "automount"),
    (_WM, "audible-bell"),
    (_MUT, "attach-modal-dialogs"),
})
FILES = ["zenity-check.txt", "zenity-radio.txt"]
