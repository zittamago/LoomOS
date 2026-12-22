"""Unknown-app set W definitions (frozen 2026-12-18).

Twenty-third unknown set, fresh surfaces never tuned in
A-V/Tier1-3: a11y text caret, screen keyboard, magnifier
cross hairs, dwell click, cursor blink, mutter auto
maximize, zenity checklist/radiolist new literals.
Settings tasks name their panel and launch on the network
panel, so search-confirm guard (no indexed result rows;
native fallback instead of Enter mis-navigation), nested
switch-row collapse and pack intent schema-context
disambiguation are the measured shapes.  All 6 gsettings
keys probe-verified present on dynabook 2026-12-18.
Chosen from gsettings key names only; no UI inspection
before freeze.  Backend scoring, deterministic reset,
max 20.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-w")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "settings": ("gnome-control-center", "設定", "Settings",
                 "ネットワーク", "Network",
                 "通知", "Notifications",
                 "サウンド", "Sound",
                 "マウス", "Mouse", "タッチパッド", "Touchpad",
                 "アクセシビリティ", "Accessibility",
                 "外観", "Appearance",
                 "マルチタスク", "Multitasking"),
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

_A11Y = "org.gnome.desktop.a11y"
_A11Y_APP = "org.gnome.desktop.a11y.applications"
_A11Y_MAG = "org.gnome.desktop.a11y.magnifier"
_A11Y_MOUSE = "org.gnome.desktop.a11y.mouse"
_IFACE = "org.gnome.desktop.interface"
_MUTTER = "org.gnome.mutter"
_NET = ("gnome-control-center", "network")

TASKS = [
    _task("zenity-checklist-tau", "zenity",
          "Check tau in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-check.txt",),
          ("sh", "-c",
           "zenity --list --checklist --column=Pick "
           "--column=Choice FALSE beta FALSE tau "
           "FALSE sigma "
           f"> {TESTDIR}/zenity-check.txt"),
          _file("zenity-check.txt", contains="tau"),
          "tau", labels=("OK", "beta", "sigma"),
          toggle=("tau",)),
    _task("zenity-radiolist-upsilon", "zenity",
          "Choose upsilon in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-radio.txt",),
          ("sh", "-c",
           "zenity --list --radiolist --column=Pick "
           "--column=Choice FALSE beta FALSE upsilon "
           "FALSE sigma "
           f"> {TESTDIR}/zenity-radio.txt"),
          _file("zenity-radio.txt", contains="upsilon"),
          "upsilon", labels=("OK", "beta", "sigma"),
          toggle=("upsilon",)),
    _task("a11y-text-caret-on", "settings",
          "Turn on always show text caret in the "
          "accessibility settings.",
          (f"gsettings set {_A11Y} always-show-text-caret false",),
          _NET,
          _gs(_A11Y, "always-show-text-caret", "true"),
          "アクセシビリティ", labels=("Accessibility",),
          toggle=("テキストカーソル", "カーソル")),
    _task("a11y-screen-keyboard-on", "settings",
          "Turn on screen keyboard in the accessibility "
          "settings.",
          (f"gsettings set {_A11Y_APP} screen-keyboard-enabled false",),
          _NET,
          _gs(_A11Y_APP, "screen-keyboard-enabled", "true"),
          "アクセシビリティ", labels=("Accessibility",),
          toggle=("スクリーンキーボード", "キーボード")),
    _task("a11y-cross-hairs-on", "settings",
          "Turn on show cross hairs in the accessibility "
          "settings.",
          (f"gsettings set {_A11Y_MAG} show-cross-hairs false",),
          _NET,
          _gs(_A11Y_MAG, "show-cross-hairs", "true"),
          "アクセシビリティ", labels=("Accessibility",),
          toggle=("十字線", "十字")),
    _task("a11y-dwell-click-on", "settings",
          "Turn on dwell click in the accessibility "
          "settings.",
          (f"gsettings set {_A11Y_MOUSE} dwell-click-enabled false",),
          _NET,
          _gs(_A11Y_MOUSE, "dwell-click-enabled", "true"),
          "アクセシビリティ", labels=("Accessibility",),
          toggle=("ドウェル",)),
    _task("interface-cursor-blink-off", "settings",
          "Turn off cursor blink in the accessibility "
          "settings.",
          (f"gsettings set {_IFACE} cursor-blink true",),
          _NET,
          _gs(_IFACE, "cursor-blink", "false"),
          "アクセシビリティ", labels=("Accessibility",),
          toggle=("カーソル", "点滅")),
    _task("mutter-auto-maximize-off", "settings",
          "Turn off auto maximize in the multitasking "
          "settings.",
          (f"gsettings set {_MUTTER} auto-maximize true",),
          _NET,
          _gs(_MUTTER, "auto-maximize", "false"),
          "マルチタスク", labels=("Multitasking",),
          toggle=("最大化",)),
]
GSETTINGS_KEYS = sorted({
    (_A11Y, "always-show-text-caret"),
    (_A11Y_APP, "screen-keyboard-enabled"),
    (_A11Y_MAG, "show-cross-hairs"),
    (_A11Y_MOUSE, "dwell-click-enabled"),
    (_IFACE, "cursor-blink"),
    (_MUTTER, "auto-maximize"),
})
FILES = ["zenity-check.txt", "zenity-radio.txt"]
