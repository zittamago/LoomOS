"""Unknown-app set AA definitions (frozen 2026-12-18).

Twenty-seventh unknown set, fresh literals/polarities after
edge-tiling row / privacy subpage / mouse-touchpad intent
probe: privacy camera disable, device-qualified touchpad and
mouse natural scroll, edge tiling reverse polarity,
notifications lock screen, interface clock date, zenity
checklist/radiolist new literals.  Settings tasks name their
panel and launch on the network panel.  All 6 gsettings keys
probe-verified present on dynabook 2026-12-18 (key names
only).  Backend scoring, deterministic reset, max 20.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-aa")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "settings": ("gnome-control-center", "設定", "Settings",
                 "ネットワーク", "Network",
                 "マウス", "Mouse", "タッチパッド", "Touchpad",
                 "プライバシーとセキュリティ", "Privacy",
                 "マルチタスク", "Multitasking",
                 "通知", "Notifications",
                 "日付と時刻", "Date & Time",
                 "システム", "System"),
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

_PRIVACY = "org.gnome.desktop.privacy"
_TOUCH = "org.gnome.desktop.peripherals.touchpad"
_MOUSE = "org.gnome.desktop.peripherals.mouse"
_IFACE = "org.gnome.desktop.interface"
_MUTTER = "org.gnome.mutter"
_NOTIF = "org.gnome.desktop.notifications"
_NET = ("gnome-control-center", "network")

TASKS = [
    _task("zenity-checklist-willow", "zenity",
          "Check willow in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-check.txt",),
          ("sh", "-c",
           "zenity --list --checklist --column=Pick "
           "--column=Choice FALSE aspen FALSE willow "
           "FALSE juniper "
           f"> {TESTDIR}/zenity-check.txt"),
          _file("zenity-check.txt", contains="willow"),
          "willow", labels=("OK", "aspen", "juniper"),
          toggle=("willow",)),
    _task("zenity-radiolist-aspen", "zenity",
          "Choose aspen in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-radio.txt",),
          ("sh", "-c",
           "zenity --list --radiolist --column=Pick "
           "--column=Choice FALSE willow FALSE aspen "
           "FALSE juniper "
           f"> {TESTDIR}/zenity-radio.txt"),
          _file("zenity-radio.txt", contains="aspen"),
          "aspen", labels=("OK", "willow", "juniper"),
          toggle=("aspen",)),
    _task("privacy-disable-camera-on", "settings",
          "Turn on camera disable in the privacy settings.",
          (f"gsettings set {_PRIVACY} disable-camera false",),
          _NET,
          _gs(_PRIVACY, "disable-camera", "true"),
          "プライバシーとセキュリティ", labels=("Privacy",),
          toggle=("カメラ",)),
    _task("touchpad-natural-scroll-off-aa", "settings",
          "Turn off touchpad natural scroll in the mouse "
          "settings.",
          (f"gsettings set {_TOUCH} natural-scroll true",),
          _NET,
          _gs(_TOUCH, "natural-scroll", "false"),
          "マウス", labels=("Mouse",),
          toggle=("ナチュラルスクロール", "スクロール")),
    _task("mouse-natural-scroll-on-aa", "settings",
          "Turn on mouse natural scroll in the mouse "
          "settings.",
          (f"gsettings set {_MOUSE} natural-scroll false",),
          _NET,
          _gs(_MOUSE, "natural-scroll", "true"),
          "マウス", labels=("Mouse",),
          toggle=("ナチュラルスクロール", "スクロール")),
    _task("mutter-edge-tiling-off-aa", "settings",
          "Turn off edge tiling in the multitasking "
          "settings.",
          (f"gsettings set {_MUTTER} edge-tiling true",),
          _NET,
          _gs(_MUTTER, "edge-tiling", "false"),
          "マルチタスク", labels=("Multitasking",),
          toggle=("ウィンドウの大きさを変更",)),
    _task("notifications-lock-screen-off-aa", "settings",
          "Turn off notifications on the lock screen in "
          "the notifications settings.",
          (f"gsettings set {_NOTIF} show-in-lock-screen true",),
          _NET,
          _gs(_NOTIF, "show-in-lock-screen", "false"),
          "通知", labels=("Notifications",),
          toggle=("ロック画面",)),
    _task("interface-clock-date-on-aa", "settings",
          "Turn on show the date in the date and time "
          "settings.",
          (f"gsettings set {_IFACE} clock-show-date false",),
          _NET,
          _gs(_IFACE, "clock-show-date", "true"),
          "日付と時刻", labels=("Date & Time",),
          toggle=("日付",)),
]
GSETTINGS_KEYS = sorted({
    (_PRIVACY, "disable-camera"),
    (_TOUCH, "natural-scroll"),
    (_MOUSE, "natural-scroll"),
    (_MUTTER, "edge-tiling"),
    (_NOTIF, "show-in-lock-screen"),
    (_IFACE, "clock-show-date"),
})
FILES = ["zenity-check.txt", "zenity-radio.txt"]
