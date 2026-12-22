"""Unknown-app set X definitions (frozen 2026-12-18).

Twenty-fourth unknown set, fresh surfaces never tuned in
A-W/Tier1-3: a11y secondary click, clock weekday, clock
date, mouse natural scroll, touchpad tap to click,
magnifier invert lightness, zenity checklist/radiolist
new literals.  Settings tasks name their panel and launch
on the network panel, so toggle-flip execution (inner
switch do_action, subpage route choice, visible-switch
chk rule) is the measured shape.  All 6 gsettings keys
probe-verified present on dynabook 2026-12-18.  Chosen
from gsettings key names only; no UI inspection before
freeze.  Backend scoring, deterministic reset, max 20.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-x")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "settings": ("gnome-control-center", "設定", "Settings",
                 "ネットワーク", "Network",
                 "通知", "Notifications",
                 "サウンド", "Sound",
                 "マウス", "Mouse", "タッチパッド", "Touchpad",
                 "アクセシビリティ", "Accessibility",
                 "外観", "Appearance",
                 "マルチタスク", "Multitasking",
                 "日付と時刻", "Date & Time", "システム",
                 "System"),
    "zenity": ("zenity", "選択", "Select"),
}
TITLE_PATTERNS = APP_PATTERNS
APP_PROCESSES = {"settings": "gnome-control-center",
                 "zenity": "zenity"}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_A11Y_MAG = "org.gnome.desktop.a11y.magnifier"
_A11Y_MOUSE = "org.gnome.desktop.a11y.mouse"
_IFACE = "org.gnome.desktop.interface"
_MOUSE = "org.gnome.desktop.peripherals.mouse"
_TOUCH = "org.gnome.desktop.peripherals.touchpad"
_NET = ("gnome-control-center", "network")

TASKS = [
    _task("zenity-checklist-phi", "zenity",
          "Check phi in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-check.txt",),
          ("sh", "-c",
           "zenity --list --checklist --column=Pick "
           "--column=Choice FALSE beta FALSE phi "
           "FALSE sigma "
           f"> {TESTDIR}/zenity-check.txt"),
          _file("zenity-check.txt", contains="phi"),
          "phi", labels=("OK", "beta", "sigma"),
          toggle=("phi",)),
    _task("zenity-radiolist-chi", "zenity",
          "Choose chi in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-radio.txt",),
          ("sh", "-c",
           "zenity --list --radiolist --column=Pick "
           "--column=Choice FALSE beta FALSE chi "
           "FALSE sigma "
           f"> {TESTDIR}/zenity-radio.txt"),
          _file("zenity-radio.txt", contains="chi"),
          "chi", labels=("OK", "beta", "sigma"),
          toggle=("chi",)),
    _task("a11y-secondary-click-on", "settings",
          "Turn on secondary click in the accessibility "
          "settings.",
          (f"gsettings set {_A11Y_MOUSE} "
           "secondary-click-enabled false",),
          _NET,
          _gs(_A11Y_MOUSE, "secondary-click-enabled", "true"),
          "アクセシビリティ", labels=("Accessibility",),
          toggle=("セカンダリクリック", "セカンダリ")),
    _task("interface-clock-weekday-on", "settings",
          "Turn on clock weekday in the date and time "
          "settings.",
          (f"gsettings set {_IFACE} clock-show-weekday false",),
          _NET,
          _gs(_IFACE, "clock-show-weekday", "true"),
          "日付と時刻", labels=("Date & Time",),
          toggle=("曜日",)),
    _task("interface-clock-date-off", "settings",
          "Turn off clock date in the date and time "
          "settings.",
          (f"gsettings set {_IFACE} clock-show-date true",),
          _NET,
          _gs(_IFACE, "clock-show-date", "false"),
          "日付と時刻", labels=("Date & Time",),
          toggle=("日付",)),
    _task("mouse-natural-scroll-on", "settings",
          "Turn on natural scroll in the mouse settings.",
          (f"gsettings set {_MOUSE} natural-scroll false",),
          _NET,
          _gs(_MOUSE, "natural-scroll", "true"),
          "マウス", labels=("Mouse",),
          toggle=("ナチュラルスクロール", "スクロール")),
    _task("touchpad-tap-to-click-on", "settings",
          "Turn on tap to click in the mouse settings.",
          (f"gsettings set {_TOUCH} tap-to-click false",),
          _NET,
          _gs(_TOUCH, "tap-to-click", "true"),
          "マウス", labels=("Mouse",),
          toggle=("タップでクリック", "タップ")),
    _task("a11y-invert-lightness-on", "settings",
          "Turn on invert lightness in the accessibility "
          "settings.",
          (f"gsettings set {_A11Y_MAG} invert-lightness false",),
          _NET,
          _gs(_A11Y_MAG, "invert-lightness", "true"),
          "アクセシビリティ", labels=("Accessibility",),
          toggle=("明度", "反転")),
]
GSETTINGS_KEYS = sorted({
    (_A11Y_MOUSE, "secondary-click-enabled"),
    (_IFACE, "clock-show-weekday"),
    (_IFACE, "clock-show-date"),
    (_MOUSE, "natural-scroll"),
    (_TOUCH, "tap-to-click"),
    (_A11Y_MAG, "invert-lightness"),
})
FILES = ["zenity-check.txt", "zenity-radio.txt"]
