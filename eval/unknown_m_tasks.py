"""Unknown-app set M definitions (frozen 2026-12-17).

Thirteenth unknown set, post-L shapes with new literals
(checklist zeta btn-item, password unknown-m, file-pick-m
portal) plus fresh surfaces never tuned in A-L/Tier1-3:
touchpad tap-and-drag, power idle-dim, interface
locate-pointer, zenity progress cancel and directory
selection.  Chosen from .desktop +
gsettings key names only; no UI inspection before freeze.
Two conditions, same definitions: no-pack / with-pack
(probe_unknown_f).  Backend scoring, deterministic reset,
max 20.  Freeze SHA in .sha256 file.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-m")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "settings": ("gnome-control-center", "設定", "Settings",
                 "マウス", "Mouse", "タッチパッド", "Touchpad",
                 "電源", "Power"),
    "zenity": ("zenity", "ファイル", "File", "パスワード",
               "Password", "進捗", "Progress"),
}
TITLE_PATTERNS = APP_PATTERNS
APP_PROCESSES = {
    "settings": "gnome-control-center",
    "zenity": "zenity",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_TP = "org.gnome.desktop.peripherals.touchpad"
_PWR = "org.gnome.settings-daemon.plugins.power"

TASKS = [
    _task("zenity-checklist-zeta", "zenity",
          "Check zeta in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-check.txt",),
          ("sh", "-c",
           "zenity --list --checklist --column=Pick "
           "--column=Choice FALSE alpha FALSE zeta FALSE omega "
           f"> {TESTDIR}/zenity-check.txt"),
          _file("zenity-check.txt", contains="zeta"),
          "zeta", labels=("OK", "alpha", "omega")),
    _task("zenity-password-unknown-m", "zenity",
          "Type 'unknown-m' in the password field and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-password.txt",),
          ("sh", "-c",
           "zenity --password "
           f"> {TESTDIR}/zenity-password.txt"),
          _file("zenity-password.txt", contains="unknown-m"),
          "unknown-m", labels=("OK", "パスワード", "Password")),
    _task("zenity-file-pick-m", "zenity",
          "Press OK in the file dialog.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-file.txt "
           f"&& touch {_Q}/pick-m.txt",),
          ("sh", "-c",
           f"zenity --file-selection --filename={TESTDIR}/pick-m.txt "
           f"> {TESTDIR}/zenity-file.txt"),
          _file("zenity-file.txt", contains="pick-m.txt"),
          "OK", labels=("ファイル", "File")),
    _task("touchpad-tap-and-drag-on", "settings",
          "Turn on tap and drag for the touchpad in the "
          "mouse settings.",
          (f"gsettings set {_TP} tap-and-drag false",),
          ("gnome-control-center", "mouse"),
          _gs(_TP, "tap-and-drag", "true"),
          "タッチパッド", labels=("Touchpad", "マウス")),
    _task("power-idle-dim-on", "settings",
          "Turn on idle dim for power saving in the power "
          "settings.",
          (f"gsettings set {_PWR} idle-dim false",),
          ("gnome-control-center", "power"),
          _gs(_PWR, "idle-dim", "true"),
          "電源", labels=("Power",)),
    _task("zenity-progress-cancel", "zenity",
          "Press Cancel in the progress dialog.",
          (f"mkdir -p {_Q} && echo pending > {_Q}/zenity-progress.txt",),
          ("sh", "-c",
           "(sleep 30; echo 100) | zenity --progress "
           "--text=unknown-m-progress; "
           f"echo done > {TESTDIR}/zenity-progress.txt"),
          _file("zenity-progress.txt", contains="done"),
          "Cancel", labels=("キャンセル", "Cancel")),
    _task("zenity-directory-pick-m", "zenity",
          "Press OK in the file dialog.",
          (f"mkdir -p {_Q}/dir-m && rm -f {_Q}/zenity-dir.txt",),
          ("sh", "-c",
           "zenity --file-selection --directory "
           f"--filename={TESTDIR}/dir-m "
           f"> {TESTDIR}/zenity-dir.txt"),
          _file("zenity-dir.txt", contains="dir-m"),
          "OK", labels=("ファイル", "File")),
    _task("interface-locate-pointer-on", "settings",
          "Turn on locate pointer in the accessibility settings.",
          ("gsettings set org.gnome.desktop.interface "
           "locate-pointer false",),
          ("gnome-control-center", "universal-access"),
          _gs("org.gnome.desktop.interface",
              "locate-pointer", "true"),
          "アクセシビリティ", labels=("Accessibility",)),
]
GSETTINGS_KEYS = sorted({
    (_TP, "tap-and-drag"),
    (_PWR, "idle-dim"),
    ("org.gnome.desktop.interface", "locate-pointer"),
})
FILES = ["zenity-check.txt", "zenity-password.txt",
         "zenity-file.txt", "zenity-progress.txt",
         "zenity-dir.txt"]
