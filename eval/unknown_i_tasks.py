"""Unknown-app set I definitions (frozen 2026-12-17).

Ninth unknown set, post-H shapes (dialog list-select,
question-confirm, settings subpage activation) on fresh
surfaces never tuned in A-H/Tier1-3: Settings keyboard/
mouse/notifications/multitasking keys not in the built-in
registry, Zenity list/question/info dialogs with new
literals/polarity, Seahorse. Chosen from .desktop +
gsettings key names only; no UI inspection before freeze.
Two conditions, same definitions: no-pack / with-pack
(probe_unknown_f generic probe). Backend scoring,
deterministic reset, max 20. Freeze SHA in .sha256 file.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-i")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "keyboard": ("gnome-control-center", "設定", "Settings",
                 "キーボード", "Keyboard"),
    "mouse": ("gnome-control-center", "設定", "Settings",
              "マウス", "Mouse"),
    "notifications": ("gnome-control-center", "設定",
                      "Settings", "通知", "Notifications"),
    "multitasking": ("gnome-control-center", "設定",
                     "Settings", "マルチタスク",
                     "Multitasking"),
    "zenity": ("zenity", "選択", "Choice", "質問",
               "Question", "情報", "Information"),
    "seahorse": ("seahorse", "パスワード", "Passwords",
                 "鍵", "Keys"),
}
TITLE_PATTERNS = APP_PATTERNS
APP_PROCESSES = {
    "keyboard": "gnome-control-center",
    "mouse": "gnome-control-center",
    "notifications": "gnome-control-center",
    "multitasking": "gnome-control-center",
    "zenity": "zenity",
    "seahorse": "seahorse",
}

def _clip_contains(*needles):
    return lambda s: any(
        n in (s.get("files", {}).get("clipboard") or "")
        for n in needles)

def _task(name, app, prompt, reset, launch, check, target,
          labels=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

TASKS = [
    _task("keyboard-repeat-off", "keyboard",
          "Turn off keyboard repeat in the keyboard settings.",
          ("gsettings set org.gnome.desktop.peripherals.keyboard "
           "repeat true",),
          ("gnome-control-center", "keyboard"),
          _gs("org.gnome.desktop.peripherals.keyboard",
              "repeat", "false"),
          "キーボード", labels=("Keyboard", "リピート", "繰り返し")),
    _task("mouse-left-handed-on", "mouse",
          "Turn on left handed for mouse in the mouse settings.",
          ("gsettings set org.gnome.desktop.peripherals.mouse "
           "left-handed false",),
          ("gnome-control-center", "mouse"),
          _gs("org.gnome.desktop.peripherals.mouse",
              "left-handed", "true"),
          "マウス", labels=("Mouse", "左利き")),
    _task("notifications-lock-screen-off", "notifications",
          "Turn off show in lock screen for notifications in "
          "the notifications settings.",
          ("gsettings set org.gnome.desktop.notifications "
           "show-in-lock-screen true",),
          ("gnome-control-center", "notifications"),
          _gs("org.gnome.desktop.notifications",
              "show-in-lock-screen", "false"),
          "通知", labels=("Notifications", "ロック画面")),
    _task("multitasking-dynamic-workspaces-off", "multitasking",
          "Turn off dynamic workspaces in the multitasking "
          "settings.",
          ("gsettings set org.gnome.mutter "
           "dynamic-workspaces true",),
          ("gnome-control-center", "multitasking"),
          _gs("org.gnome.mutter", "dynamic-workspaces", "false"),
          "マルチタスク", labels=("Multitasking", "ワークスペース")),
    _task("zenity-list-gamma", "zenity",
          "Choose gamma in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-list.txt",),
          ("sh", "-c",
           "zenity --list --column=Choice alpha beta gamma "
           f"> {TESTDIR}/zenity-list.txt"),
          _file("zenity-list.txt", contains="gamma"),
          "gamma", labels=("OK", "alpha", "beta")),
    _task("zenity-question-no", "zenity",
          "Press No in the question dialog.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-q.txt",),
          ("sh", "-c",
           "zenity --question --text=Continue?; "
           f"echo $? > {TESTDIR}/zenity-q.txt"),
          _file("zenity-q.txt", contains="1"),
          "いいえ", labels=("No", "はい", "Yes")),
    _task("zenity-info-ok", "zenity",
          "Press OK in the info dialog.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-info.txt",),
          ("sh", "-c",
           "zenity --info --text=Done; "
           f"echo $? > {TESTDIR}/zenity-info.txt"),
          _file("zenity-info.txt", contains="0"),
          "OK", labels=("情報", "Information")),
    _task("seahorse-copy-passwords", "seahorse",
          "Copy the name Passwords to the clipboard in the "
          "passwords app.",
          ("printf '' | wl-copy",),
          ("seahorse",),
          _clip_contains("Passwords", "パスワード"),
          "パスワード", labels=("Passwords",)),
]
GSETTINGS_KEYS = sorted({
    ("org.gnome.desktop.peripherals.keyboard", "repeat"),
    ("org.gnome.desktop.peripherals.mouse", "left-handed"),
    ("org.gnome.desktop.notifications", "show-in-lock-screen"),
    ("org.gnome.mutter", "dynamic-workspaces"),
})
FILES = ["zenity-list.txt", "zenity-q.txt", "zenity-info.txt"]
