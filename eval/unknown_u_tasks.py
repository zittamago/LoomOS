"""Unknown-app set U definitions (frozen 2026-12-17).

Twenty-first unknown set, fresh surfaces never tuned in
A-T/Tier1-3: a11y bouncekeys/high-contrast, power
ambient-enabled, privacy remember-app-usage, touchpad
two-finger/edge scrolling, zenity checklist/radiolist new
literals.  Settings tasks name their panel and launch on
the network panel, so Japanese target-label search vocab
+ toggle arrival funnel (raw->pruned->on_screen->flip)
is the measured shape.  Chosen from gsettings key names
only; no UI inspection before freeze.  Backend scoring,
deterministic reset, max 20.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-u")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "settings": ("gnome-control-center", "設定", "Settings",
                 "ネットワーク", "Network",
                 "アクセシビリティ", "Accessibility",
                 "電源", "Power", "プライバシー", "Privacy",
                 "マウス", "Mouse", "タッチパッド", "Touchpad"),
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

_A11Y_KBD = "org.gnome.desktop.a11y.keyboard"
_A11Y_IFACE = "org.gnome.desktop.a11y.interface"
_POWER = "org.gnome.settings-daemon.plugins.power"
_PRIV = "org.gnome.desktop.privacy"
_TOUCHPAD = "org.gnome.desktop.peripherals.touchpad"
_NET = ("gnome-control-center", "network")

TASKS = [
    _task("zenity-checklist-xi", "zenity",
          "Check xi in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-check.txt",),
          ("sh", "-c",
           "zenity --list --checklist --column=Pick "
           "--column=Choice FALSE beta FALSE xi FALSE sigma "
           f"> {TESTDIR}/zenity-check.txt"),
          _file("zenity-check.txt", contains="xi"),
          "xi", labels=("OK", "beta", "sigma"),
          toggle=("xi",)),
    _task("zenity-radiolist-pi", "zenity",
          "Choose pi in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-radio.txt",),
          ("sh", "-c",
           "zenity --list --radiolist --column=Pick "
           "--column=Choice FALSE beta FALSE pi "
           "FALSE sigma "
           f"> {TESTDIR}/zenity-radio.txt"),
          _file("zenity-radio.txt", contains="pi"),
          "pi", labels=("OK", "beta", "sigma"),
          toggle=("pi",)),
    _task("a11y-bouncekeys-on", "settings",
          "Turn on bounce keys in the accessibility settings.",
          (f"gsettings set {_A11Y_KBD} bouncekeys-enable false",),
          _NET,
          _gs(_A11Y_KBD, "bouncekeys-enable", "true"),
          "アクセシビリティ", labels=("Accessibility",),
          toggle=("バウンスキー", "バウンス・キー")),
    _task("a11y-high-contrast-on", "settings",
          "Turn on high contrast in the accessibility settings.",
          (f"gsettings set {_A11Y_IFACE} high-contrast false",),
          _NET,
          _gs(_A11Y_IFACE, "high-contrast", "true"),
          "アクセシビリティ", labels=("Accessibility",),
          toggle=("ハイコントラスト",)),
    _task("power-ambient-on", "settings",
          "Turn on automatic screen brightness in the power "
          "settings.",
          (f"gsettings set {_POWER} ambient-enabled false",),
          _NET,
          _gs(_POWER, "ambient-enabled", "true"),
          "電源", labels=("Power",),
          toggle=("画面の明るさ", "明るさ", "周囲光")),
    _task("privacy-remember-app-usage-off", "settings",
          "Turn off remember app usage in the privacy settings.",
          (f"gsettings set {_PRIV} remember-app-usage true",),
          _NET,
          _gs(_PRIV, "remember-app-usage", "false"),
          "プライバシー", labels=("Privacy",),
          toggle=("アプリの使用状況", "使用状況")),
    _task("touchpad-two-finger-scrolling-on", "settings",
          "Turn on two-finger scrolling in the mouse settings.",
          (f"gsettings set {_TOUCHPAD} "
           "two-finger-scrolling-enabled false",),
          _NET,
          _gs(_TOUCHPAD, "two-finger-scrolling-enabled", "true"),
          "マウス", labels=("Mouse", "タッチパッド"),
          toggle=("2本指スクロール", "二本指スクロール")),
    _task("touchpad-edge-scrolling-on", "settings",
          "Turn on edge scrolling in the mouse settings.",
          (f"gsettings set {_TOUCHPAD} "
           "edge-scrolling-enabled false",),
          _NET,
          _gs(_TOUCHPAD, "edge-scrolling-enabled", "true"),
          "マウス", labels=("Mouse", "タッチパッド"),
          toggle=("エッジスクロール",)),
]
GSETTINGS_KEYS = sorted({
    (_A11Y_KBD, "bouncekeys-enable"),
    (_A11Y_IFACE, "high-contrast"),
    (_POWER, "ambient-enabled"),
    (_PRIV, "remember-app-usage"),
    (_TOUCHPAD, "two-finger-scrolling-enabled"),
    (_TOUCHPAD, "edge-scrolling-enabled"),
})
FILES = ["zenity-check.txt", "zenity-radio.txt"]
