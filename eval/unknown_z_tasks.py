"""Unknown-app set Z definitions (frozen 2026-12-18).

Twenty-sixth unknown set, fresh surfaces/literals never
tuned in A-Y/Tier1-3: privacy microphone/sound-output
disable, touchpad natural scroll, interface animations,
mutter edge tiling, notifications banners, zenity
checklist/radiolist new literals.  Settings tasks name
their panel and launch on the network panel, so reveal/
menu-open ordering + post-walk target identification is
the measured shape.  All 6 gsettings keys probe-verified
present on dynabook 2026-12-18 (key names only, no UI
inspection).  Backend scoring, deterministic reset,
max 20.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-z")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "settings": ("gnome-control-center", "設定", "Settings",
                 "ネットワーク", "Network",
                 "サウンド", "Sound",
                 "マウス", "Mouse", "タッチパッド", "Touchpad",
                 "アクセシビリティ", "Accessibility",
                 "プライバシーとセキュリティ", "Privacy",
                 "マルチタスク", "Multitasking",
                 "通知", "Notifications",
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
_IFACE = "org.gnome.desktop.interface"
_MUTTER = "org.gnome.mutter"
_NOTIF = "org.gnome.desktop.notifications"
_NET = ("gnome-control-center", "network")

TASKS = [
    _task("zenity-checklist-maple", "zenity",
          "Check maple in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-check.txt",),
          ("sh", "-c",
           "zenity --list --checklist --column=Pick "
           "--column=Choice FALSE cedar FALSE maple "
           "FALSE birch "
           f"> {TESTDIR}/zenity-check.txt"),
          _file("zenity-check.txt", contains="maple"),
          "maple", labels=("OK", "cedar", "birch"),
          toggle=("maple",)),
    _task("zenity-radiolist-cedar", "zenity",
          "Choose cedar in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-radio.txt",),
          ("sh", "-c",
           "zenity --list --radiolist --column=Pick "
           "--column=Choice FALSE maple FALSE cedar "
           "FALSE birch "
           f"> {TESTDIR}/zenity-radio.txt"),
          _file("zenity-radio.txt", contains="cedar"),
          "cedar", labels=("OK", "maple", "birch"),
          toggle=("cedar",)),
    _task("privacy-disable-microphone-on", "settings",
          "Turn on microphone disable in the privacy "
          "settings.",
          (f"gsettings set {_PRIVACY} "
           "disable-microphone false",),
          _NET,
          _gs(_PRIVACY, "disable-microphone", "true"),
          "プライバシーとセキュリティ", labels=("Privacy",),
          toggle=("マイク",)),
    _task("touchpad-natural-scroll-off", "settings",
          "Turn off natural scroll in the mouse settings.",
          (f"gsettings set {_TOUCH} natural-scroll true",),
          _NET,
          _gs(_TOUCH, "natural-scroll", "false"),
          "マウス", labels=("Mouse",),
          toggle=("ナチュラルスクロール", "スクロール")),
    _task("interface-animations-off", "settings",
          "Turn off animations in the accessibility "
          "settings.",
          (f"gsettings set {_IFACE} enable-animations true",),
          _NET,
          _gs(_IFACE, "enable-animations", "false"),
          "アクセシビリティ", labels=("Accessibility",),
          toggle=("アニメーション",)),
    _task("privacy-disable-sound-output-on", "settings",
          "Turn on sound output disable in the privacy "
          "settings.",
          (f"gsettings set {_PRIVACY} "
           "disable-sound-output false",),
          _NET,
          _gs(_PRIVACY, "disable-sound-output", "true"),
          "プライバシーとセキュリティ", labels=("Privacy",),
          toggle=("サウンド", "出力")),
    _task("mutter-edge-tiling-on", "settings",
          "Turn on edge tiling in the multitasking "
          "settings.",
          (f"gsettings set {_MUTTER} edge-tiling false",),
          _NET,
          _gs(_MUTTER, "edge-tiling", "true"),
          "マルチタスク", labels=("Multitasking",),
          toggle=("タイル",)),
    _task("notifications-banners-off", "settings",
          "Turn off notification banners in the "
          "notifications settings.",
          (f"gsettings set {_NOTIF} show-banners true",),
          _NET,
          _gs(_NOTIF, "show-banners", "false"),
          "通知", labels=("Notifications",),
          toggle=("バナー",)),
]
GSETTINGS_KEYS = sorted({
    (_PRIVACY, "disable-microphone"),
    (_TOUCH, "natural-scroll"),
    (_IFACE, "enable-animations"),
    (_PRIVACY, "disable-sound-output"),
    (_MUTTER, "edge-tiling"),
    (_NOTIF, "show-banners"),
})
FILES = ["zenity-check.txt", "zenity-radio.txt"]
