"""Unknown-app set V definitions (frozen 2026-12-18).

Twenty-second unknown set, fresh surfaces never tuned in
A-U/Tier1-3: notifications lock-screen, sound input
feedback, mouse left-handed, a11y status shapes, interface
overlay scrolling, touchpad tap-and-drag lock, zenity
checklist/radiolist new literals.  Settings tasks name
their panel and launch on the network panel, so switch-row
pruning retention (parent label + child toggle binding)
+ search-result row selection is the measured shape.
Chosen from gsettings key names only; no UI inspection
before freeze.  Backend scoring, deterministic reset,
max 20.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-v")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "settings": ("gnome-control-center", "設定", "Settings",
                 "ネットワーク", "Network",
                 "通知", "Notifications",
                 "サウンド", "Sound",
                 "マウス", "Mouse", "タッチパッド", "Touchpad",
                 "アクセシビリティ", "Accessibility",
                 "外観", "Appearance"),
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

_NOTIF = "org.gnome.desktop.notifications"
_SOUND = "org.gnome.desktop.sound"
_MOUSE = "org.gnome.desktop.peripherals.mouse"
_A11Y_IFACE = "org.gnome.desktop.a11y.interface"
_IFACE = "org.gnome.desktop.interface"
_TOUCHPAD = "org.gnome.desktop.peripherals.touchpad"
_NET = ("gnome-control-center", "network")

TASKS = [
    _task("zenity-checklist-omicron", "zenity",
          "Check omicron in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-check.txt",),
          ("sh", "-c",
           "zenity --list --checklist --column=Pick "
           "--column=Choice FALSE beta FALSE omicron "
           "FALSE sigma "
           f"> {TESTDIR}/zenity-check.txt"),
          _file("zenity-check.txt", contains="omicron"),
          "omicron", labels=("OK", "beta", "sigma"),
          toggle=("omicron",)),
    _task("zenity-radiolist-rho", "zenity",
          "Choose rho in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-radio.txt",),
          ("sh", "-c",
           "zenity --list --radiolist --column=Pick "
           "--column=Choice FALSE beta FALSE rho "
           "FALSE sigma "
           f"> {TESTDIR}/zenity-radio.txt"),
          _file("zenity-radio.txt", contains="rho"),
          "rho", labels=("OK", "beta", "sigma"),
          toggle=("rho",)),
    _task("notifications-lock-screen-off", "settings",
          "Turn off lock screen notifications in the "
          "notifications settings.",
          (f"gsettings set {_NOTIF} show-in-lock-screen true",),
          _NET,
          _gs(_NOTIF, "show-in-lock-screen", "false"),
          "通知", labels=("Notifications",),
          toggle=("ロック画面",)),
    _task("sound-input-feedback-on", "settings",
          "Turn on input feedback sounds in the sound "
          "settings.",
          (f"gsettings set {_SOUND} input-feedback-sounds false",),
          _NET,
          _gs(_SOUND, "input-feedback-sounds", "true"),
          "サウンド", labels=("Sound",),
          toggle=("入力フィードバック",)),
    _task("mouse-left-handed-on", "settings",
          "Turn on left handed in the mouse settings.",
          (f"gsettings set {_MOUSE} left-handed false",),
          _NET,
          _gs(_MOUSE, "left-handed", "true"),
          "マウス", labels=("Mouse",),
          toggle=("左利き",)),
    _task("a11y-status-shapes-on", "settings",
          "Turn on status shapes in the accessibility "
          "settings.",
          (f"gsettings set {_A11Y_IFACE} show-status-shapes false",),
          _NET,
          _gs(_A11Y_IFACE, "show-status-shapes", "true"),
          "アクセシビリティ", labels=("Accessibility",),
          toggle=("状態", "図形", "シェイプ")),
    _task("interface-overlay-scrolling-off", "settings",
          "Turn off overlay scrolling in the appearance "
          "settings.",
          (f"gsettings set {_IFACE} overlay-scrolling true",),
          _NET,
          _gs(_IFACE, "overlay-scrolling", "false"),
          "外観", labels=("Appearance",),
          toggle=("オーバーレイ", "スクロールバー")),
    _task("touchpad-tap-drag-lock-on", "settings",
          "Turn on tap and drag lock in the mouse settings.",
          (f"gsettings set {_TOUCHPAD} tap-and-drag-lock false",),
          _NET,
          _gs(_TOUCHPAD, "tap-and-drag-lock", "true"),
          "マウス", labels=("Mouse", "タッチパッド"),
          toggle=("ドラッグ", "ラッチ", "ロック")),
]
GSETTINGS_KEYS = sorted({
    (_NOTIF, "show-in-lock-screen"),
    (_SOUND, "input-feedback-sounds"),
    (_MOUSE, "left-handed"),
    (_A11Y_IFACE, "show-status-shapes"),
    (_IFACE, "overlay-scrolling"),
    (_TOUCHPAD, "tap-and-drag-lock"),
})
FILES = ["zenity-check.txt", "zenity-radio.txt"]
