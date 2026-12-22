"""Unknown-app set Y definitions (frozen 2026-12-18).

Twenty-fifth unknown set, fresh surfaces never tuned in
A-X/Tier1-3: a11y screen reader, touchpad disable while
typing, sound event sounds, privacy camera disable, wm
raise on click, interface locate pointer, zenity
checklist/radiolist new literals.  Settings tasks name
their panel and launch on the network panel, so subpage
scroll-into-view observation (list-item switch retention,
scr/Tab reveal, visible-switch chk) is the measured
shape.  All 6 gsettings keys probe-verified present on
dynabook 2026-12-18.  Chosen from gsettings key names
only; no UI inspection before freeze.  Backend scoring,
deterministic reset, max 20.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-y")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "settings": ("gnome-control-center", "設定", "Settings",
                 "ネットワーク", "Network",
                 "サウンド", "Sound",
                 "マウス", "Mouse", "タッチパッド", "Touchpad",
                 "アクセシビリティ", "Accessibility",
                 "プライバシーとセキュリティ", "Privacy",
                 "マルチタスク", "Multitasking",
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

_A11Y_APPS = "org.gnome.desktop.a11y.applications"
_TOUCH = "org.gnome.desktop.peripherals.touchpad"
_SOUND = "org.gnome.desktop.sound"
_PRIVACY = "org.gnome.desktop.privacy"
_WM = "org.gnome.desktop.wm.preferences"
_IFACE = "org.gnome.desktop.interface"
_NET = ("gnome-control-center", "network")

TASKS = [
    _task("zenity-checklist-psi", "zenity",
          "Check psi in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-check.txt",),
          ("sh", "-c",
           "zenity --list --checklist --column=Pick "
           "--column=Choice FALSE delta FALSE psi "
           "FALSE omega "
           f"> {TESTDIR}/zenity-check.txt"),
          _file("zenity-check.txt", contains="psi"),
          "psi", labels=("OK", "delta", "omega"),
          toggle=("psi",)),
    _task("zenity-radiolist-omega", "zenity",
          "Choose omega in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-radio.txt",),
          ("sh", "-c",
           "zenity --list --radiolist --column=Pick "
           "--column=Choice FALSE delta FALSE omega "
           "FALSE psi "
           f"> {TESTDIR}/zenity-radio.txt"),
          _file("zenity-radio.txt", contains="omega"),
          "omega", labels=("OK", "delta", "psi"),
          toggle=("omega",)),
    _task("a11y-screen-reader-on", "settings",
          "Turn on screen reader in the accessibility "
          "settings.",
          (f"gsettings set {_A11Y_APPS} "
           "screen-reader-enabled false",),
          _NET,
          _gs(_A11Y_APPS, "screen-reader-enabled", "true"),
          "アクセシビリティ", labels=("Accessibility",),
          toggle=("スクリーンリーダー",)),
    _task("touchpad-disable-while-typing-on", "settings",
          "Turn on disable while typing in the mouse "
          "settings.",
          (f"gsettings set {_TOUCH} "
           "disable-while-typing false",),
          _NET,
          _gs(_TOUCH, "disable-while-typing", "true"),
          "マウス", labels=("Mouse",),
          toggle=("入力中", "タイピング")),
    _task("sound-event-sounds-off", "settings",
          "Turn off event sounds in the sound settings.",
          (f"gsettings set {_SOUND} event-sounds true",),
          _NET,
          _gs(_SOUND, "event-sounds", "false"),
          "サウンド", labels=("Sound",),
          toggle=("イベントサウンド", "サウンド")),
    _task("privacy-disable-camera-on", "settings",
          "Turn on camera disable in the privacy settings.",
          (f"gsettings set {_PRIVACY} disable-camera false",),
          _NET,
          _gs(_PRIVACY, "disable-camera", "true"),
          "プライバシーとセキュリティ", labels=("Privacy",),
          toggle=("カメラ",)),
    _task("wm-raise-on-click-on", "settings",
          "Turn on raise on click in the multitasking "
          "settings.",
          (f"gsettings set {_WM} raise-on-click false",),
          _NET,
          _gs(_WM, "raise-on-click", "true"),
          "マルチタスク", labels=("Multitasking",),
          toggle=("クリック",)),
    _task("interface-locate-pointer-on", "settings",
          "Turn on locate pointer in the accessibility "
          "settings.",
          (f"gsettings set {_IFACE} locate-pointer false",),
          _NET,
          _gs(_IFACE, "locate-pointer", "true"),
          "アクセシビリティ", labels=("Accessibility",),
          toggle=("ポインターの位置",)),
]
GSETTINGS_KEYS = sorted({
    (_A11Y_APPS, "screen-reader-enabled"),
    (_TOUCH, "disable-while-typing"),
    (_SOUND, "event-sounds"),
    (_PRIVACY, "disable-camera"),
    (_WM, "raise-on-click"),
    (_IFACE, "locate-pointer"),
})
FILES = ["zenity-check.txt", "zenity-radio.txt"]
