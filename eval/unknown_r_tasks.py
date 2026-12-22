"""Unknown-app set R definitions (frozen 2026-12-17).

Eighteenth unknown set, fresh surfaces never tuned in
A-Q/Tier1-3: mouse middle-click-emulation/accel-profile,
interface gtk-enable-primary-paste, keyboard numlock-state,
wm focus-mode/resize-with-right-button, zenity checklist/
radiolist new literals.  Chosen from .desktop + gsettings
key names only; no UI inspection before freeze.  Conditions:
raw vs MT-ChatML (AIOS_CHAT_TEMPLATE), no-pack.  Backend
scoring, deterministic reset, max 20.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-r")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "settings": ("gnome-control-center", "設定", "Settings",
                 "マウス", "Mouse", "キーボード", "Keyboard",
                 "マルチタスク", "Multitasking"),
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

_MOUSE = "org.gnome.desktop.peripherals.mouse"
_KBD = "org.gnome.desktop.peripherals.keyboard"
_IFACE = "org.gnome.desktop.interface"
_WM = "org.gnome.desktop.wm.preferences"

TASKS = [
    _task("zenity-checklist-lambda", "zenity",
          "Check lambda in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-check.txt",),
          ("sh", "-c",
           "zenity --list --checklist --column=Pick "
           "--column=Choice FALSE alpha FALSE lambda FALSE omega "
           f"> {TESTDIR}/zenity-check.txt"),
          _file("zenity-check.txt", contains="lambda"),
          "lambda", labels=("OK", "alpha", "omega")),
    _task("zenity-radiolist-delta", "zenity",
          "Choose delta in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-radio.txt",),
          ("sh", "-c",
           "zenity --list --radiolist --column=Pick "
           "--column=Choice FALSE alpha FALSE delta FALSE omega "
           f"> {TESTDIR}/zenity-radio.txt"),
          _file("zenity-radio.txt", contains="delta"),
          "delta", labels=("OK", "alpha", "omega")),
    _task("mouse-middle-click-emulation-on", "settings",
          "Turn on middle click emulation in the mouse settings.",
          (f"gsettings set {_MOUSE} middle-click-emulation false",),
          ("gnome-control-center", "mouse"),
          _gs(_MOUSE, "middle-click-emulation", "true"),
          "マウス", labels=("Mouse",)),
    _task("mouse-accel-profile-flat", "settings",
          "Set the mouse acceleration profile to flat in the "
          "mouse settings.",
          (f"gsettings set {_MOUSE} accel-profile 'adaptive'",),
          ("gnome-control-center", "mouse"),
          _gs(_MOUSE, "accel-profile", "'flat'"),
          "マウス", labels=("Mouse",)),
    _task("interface-primary-paste-on", "settings",
          "Turn on primary paste in the settings.",
          (f"gsettings set {_IFACE} gtk-enable-primary-paste false",),
          ("gnome-control-center", "multitasking"),
          _gs(_IFACE, "gtk-enable-primary-paste", "true"),
          "設定", labels=("Settings",)),
    _task("keyboard-numlock-state-on", "settings",
          "Set the numlock state to on in the keyboard settings.",
          (f"gsettings set {_KBD} numlock-state 'off'",),
          ("gnome-control-center", "keyboard"),
          _gs(_KBD, "numlock-state", "'on'"),
          "キーボード", labels=("Keyboard",)),
    _task("wm-focus-mode-sloppy", "settings",
          "Set the window focus mode to sloppy in the settings.",
          (f"gsettings set {_WM} focus-mode 'click'",),
          ("gnome-control-center", "multitasking"),
          _gs(_WM, "focus-mode", "'sloppy'"),
          "設定", labels=("Settings",)),
    _task("wm-resize-right-button-on", "settings",
          "Turn on resize with right button in the settings.",
          (f"gsettings set {_WM} resize-with-right-button false",),
          ("gnome-control-center", "multitasking"),
          _gs(_WM, "resize-with-right-button", "true"),
          "設定", labels=("Settings",)),
]
GSETTINGS_KEYS = sorted({
    (_MOUSE, "middle-click-emulation"),
    (_MOUSE, "accel-profile"),
    (_IFACE, "gtk-enable-primary-paste"),
    (_KBD, "numlock-state"),
    (_WM, "focus-mode"),
    (_WM, "resize-with-right-button"),
})
FILES = ["zenity-check.txt", "zenity-radio.txt"]
