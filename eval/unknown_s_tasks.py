"""Unknown-app set S definitions (frozen 2026-12-17).

Nineteenth unknown set, fresh surfaces never tuned in
A-R/Tier1-3: a11y stickykeys/togglekeys, keyboard repeat,
search disable-external, mutter center-new-windows, color
night-light-schedule-automatic, zenity checklist/radiolist
new literals.  Settings tasks name their panel and launch
on the network panel, so panel navigation (search-entry /
native panel spec) is part of the measured shape.  Chosen
from .desktop + gsettings key names only; no UI inspection
before freeze.  Backend scoring, deterministic reset,
max 20.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-s")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "settings": ("gnome-control-center", "設定", "Settings",
                 "ネットワーク", "Network",
                 "アクセシビリティ", "Accessibility",
                 "キーボード", "Keyboard", "検索", "Search",
                 "マルチタスク", "Multitasking",
                 "ディスプレイ", "Display"),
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
_KBD = "org.gnome.desktop.peripherals.keyboard"
_SEARCH = "org.gnome.desktop.search-providers"
_MUTTER = "org.gnome.mutter"
_COLOR = "org.gnome.settings-daemon.plugins.color"
_NET = ("gnome-control-center", "network")

TASKS = [
    _task("zenity-checklist-mu", "zenity",
          "Check mu in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-check.txt",),
          ("sh", "-c",
           "zenity --list --checklist --column=Pick "
           "--column=Choice FALSE alpha FALSE mu FALSE omega "
           f"> {TESTDIR}/zenity-check.txt"),
          _file("zenity-check.txt", contains="mu"),
          "mu", labels=("OK", "alpha", "omega")),
    _task("zenity-radiolist-epsilon", "zenity",
          "Choose epsilon in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-radio.txt",),
          ("sh", "-c",
           "zenity --list --radiolist --column=Pick "
           "--column=Choice FALSE alpha FALSE epsilon "
           "FALSE omega "
           f"> {TESTDIR}/zenity-radio.txt"),
          _file("zenity-radio.txt", contains="epsilon"),
          "epsilon", labels=("OK", "alpha", "omega")),
    _task("a11y-stickykeys-on", "settings",
          "Turn on sticky keys in the accessibility settings.",
          (f"gsettings set {_A11Y_KBD} stickykeys-enable false",),
          _NET,
          _gs(_A11Y_KBD, "stickykeys-enable", "true"),
          "アクセシビリティ", labels=("Accessibility",)),
    _task("a11y-togglekeys-on", "settings",
          "Turn on toggle keys in the accessibility settings.",
          (f"gsettings set {_A11Y_KBD} togglekeys-enable false",),
          _NET,
          _gs(_A11Y_KBD, "togglekeys-enable", "true"),
          "アクセシビリティ", labels=("Accessibility",)),
    _task("keyboard-repeat-off", "settings",
          "Turn off key repeat in the keyboard settings.",
          (f"gsettings set {_KBD} repeat true",),
          _NET,
          _gs(_KBD, "repeat", "false"),
          "キーボード", labels=("Keyboard",)),
    _task("search-disable-external-on", "settings",
          "Turn on disable external search providers in the "
          "search settings.",
          (f"gsettings set {_SEARCH} disable-external false",),
          _NET,
          _gs(_SEARCH, "disable-external", "true"),
          "検索", labels=("Search",)),
    _task("mutter-center-new-windows-on", "settings",
          "Turn on center new windows in the multitasking "
          "settings.",
          (f"gsettings set {_MUTTER} center-new-windows false",),
          _NET,
          _gs(_MUTTER, "center-new-windows", "true"),
          "マルチタスク", labels=("Multitasking",)),
    _task("display-night-light-schedule-auto-on", "settings",
          "Turn on automatic night light schedule in the "
          "display settings.",
          (f"gsettings set {_COLOR} "
           "night-light-schedule-automatic false",),
          _NET,
          _gs(_COLOR, "night-light-schedule-automatic", "true"),
          "ディスプレイ", labels=("Display",)),
]
GSETTINGS_KEYS = sorted({
    (_A11Y_KBD, "stickykeys-enable"),
    (_A11Y_KBD, "togglekeys-enable"),
    (_KBD, "repeat"),
    (_SEARCH, "disable-external"),
    (_MUTTER, "center-new-windows"),
    (_COLOR, "night-light-schedule-automatic"),
})
FILES = ["zenity-check.txt", "zenity-radio.txt"]
