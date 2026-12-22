"""Unknown-app set T definitions (frozen 2026-12-17).

Twentieth unknown set, fresh surfaces never tuned in
A-S/Tier1-3: a11y mousekeys/slowkeys, mutter
workspaces-only-on-primary, interface
show-battery-percentage, notifications show-banners,
privacy hide-identity, zenity checklist/radiolist new
literals.  Settings tasks name their panel and launch on
the network panel, so target-label search jump + switch
settle detection is part of the measured shape.  Chosen
from gsettings key names only; no UI inspection before
freeze.  Backend scoring, deterministic reset, max 20.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-t")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "settings": ("gnome-control-center", "設定", "Settings",
                 "ネットワーク", "Network",
                 "アクセシビリティ", "Accessibility",
                 "マルチタスク", "Multitasking",
                 "電源", "Power", "通知", "Notifications",
                 "プライバシー", "Privacy"),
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

_A11Y_KBD = "org.gnome.desktop.a11y.keyboard"
_MUTTER = "org.gnome.mutter"
_IFACE = "org.gnome.desktop.interface"
_NOTIF = "org.gnome.desktop.notifications"
_PRIV = "org.gnome.desktop.privacy"
_NET = ("gnome-control-center", "network")

TASKS = [
    _task("zenity-checklist-nu", "zenity",
          "Check nu in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-check.txt",),
          ("sh", "-c",
           "zenity --list --checklist --column=Pick "
           "--column=Choice FALSE beta FALSE nu FALSE sigma "
           f"> {TESTDIR}/zenity-check.txt"),
          _file("zenity-check.txt", contains="nu"),
          "nu", labels=("OK", "beta", "sigma")),
    _task("zenity-radiolist-zeta", "zenity",
          "Choose zeta in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-radio.txt",),
          ("sh", "-c",
           "zenity --list --radiolist --column=Pick "
           "--column=Choice FALSE beta FALSE zeta "
           "FALSE sigma "
           f"> {TESTDIR}/zenity-radio.txt"),
          _file("zenity-radio.txt", contains="zeta"),
          "zeta", labels=("OK", "beta", "sigma")),
    _task("a11y-mousekeys-on", "settings",
          "Turn on mouse keys in the accessibility settings.",
          (f"gsettings set {_A11Y_KBD} mousekeys-enable false",),
          _NET,
          _gs(_A11Y_KBD, "mousekeys-enable", "true"),
          "アクセシビリティ", labels=("Accessibility",)),
    _task("a11y-slowkeys-on", "settings",
          "Turn on slow keys in the accessibility settings.",
          (f"gsettings set {_A11Y_KBD} slowkeys-enable false",),
          _NET,
          _gs(_A11Y_KBD, "slowkeys-enable", "true"),
          "アクセシビリティ", labels=("Accessibility",)),
    _task("mutter-workspaces-primary-off", "settings",
          "Turn off workspaces only on primary display in "
          "the multitasking settings.",
          (f"gsettings set {_MUTTER} "
           "workspaces-only-on-primary true",),
          _NET,
          _gs(_MUTTER, "workspaces-only-on-primary", "false"),
          "マルチタスク", labels=("Multitasking",)),
    _task("power-battery-percentage-on", "settings",
          "Turn on show battery percentage in the power "
          "settings.",
          (f"gsettings set {_IFACE} "
           "show-battery-percentage false",),
          _NET,
          _gs(_IFACE, "show-battery-percentage", "true"),
          "電源", labels=("Power",)),
    _task("notifications-banners-off", "settings",
          "Turn off notification banners in the "
          "notifications settings.",
          (f"gsettings set {_NOTIF} show-banners true",),
          _NET,
          _gs(_NOTIF, "show-banners", "false"),
          "通知", labels=("Notifications",)),
    _task("privacy-hide-identity-on", "settings",
          "Turn on hide identity in the privacy settings.",
          (f"gsettings set {_PRIV} hide-identity false",),
          _NET,
          _gs(_PRIV, "hide-identity", "true"),
          "プライバシー", labels=("Privacy",)),
]
GSETTINGS_KEYS = sorted({
    (_A11Y_KBD, "mousekeys-enable"),
    (_A11Y_KBD, "slowkeys-enable"),
    (_MUTTER, "workspaces-only-on-primary"),
    (_IFACE, "show-battery-percentage"),
    (_NOTIF, "show-banners"),
    (_PRIV, "hide-identity"),
})
FILES = ["zenity-check.txt", "zenity-radio.txt"]
