"""Unknown-app set N definitions (frozen 2026-12-17).

Fourteenth unknown set, post-M shapes with new literals
(checklist eta btn+Space, touchpad tap-and-drag and power
idle-dim via expanded pack allowlist) plus fresh surfaces
never tuned in A-M/Tier1-3: sound volume-above-100, wm
auto-raise, mutter workspaces-only-on-primary, zenity
font-selection and entry hide-text.  Chosen from .desktop +
gsettings key names only; no UI inspection before freeze.
Two conditions: no-pack / with-pack (probe_unknown_f).
Backend scoring, deterministic reset, max 20.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-n")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "settings": ("gnome-control-center", "設定", "Settings",
                 "マウス", "Mouse", "タッチパッド", "Touchpad",
                 "電源", "Power", "サウンド", "Sound",
                 "マルチタスク", "Multitasking"),
    "zenity": ("zenity", "フォント", "Font", "パスワード",
               "Password", "入力", "Entry"),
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

_TP = "org.gnome.desktop.peripherals.touchpad"
_PWR = "org.gnome.settings-daemon.plugins.power"
_SND = "org.gnome.desktop.sound"
_WM = "org.gnome.desktop.wm.preferences"
_MUT = "org.gnome.mutter"

TASKS = [
    _task("zenity-checklist-eta", "zenity",
          "Check eta in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-check.txt",),
          ("sh", "-c",
           "zenity --list --checklist --column=Pick "
           "--column=Choice FALSE alpha FALSE eta FALSE omega "
           f"> {TESTDIR}/zenity-check.txt"),
          _file("zenity-check.txt", contains="eta"),
          "eta", labels=("OK", "alpha", "omega")),
    _task("touchpad-tap-and-drag-on-n", "settings",
          "Turn on tap and drag for the touchpad in the "
          "mouse settings.",
          (f"gsettings set {_TP} tap-and-drag false",),
          ("gnome-control-center", "mouse"),
          _gs(_TP, "tap-and-drag", "true"),
          "タッチパッド", labels=("Touchpad", "マウス")),
    _task("power-idle-dim-on-n", "settings",
          "Turn on idle dim for power saving in the power "
          "settings.",
          (f"gsettings set {_PWR} idle-dim false",),
          ("gnome-control-center", "power"),
          _gs(_PWR, "idle-dim", "true"),
          "電源", labels=("Power",)),
    _task("sound-volume-above-100-on", "settings",
          "Turn on allow volume above 100 percent in the "
          "sound settings.",
          (f"gsettings set {_SND} "
           "allow-volume-above-100-percent false",),
          ("gnome-control-center", "sound"),
          _gs(_SND, "allow-volume-above-100-percent", "true"),
          "サウンド", labels=("Sound",)),
    _task("wm-auto-raise-on", "settings",
          "Turn on auto raise for windows in the "
          "multitasking settings.",
          (f"gsettings set {_WM} auto-raise false",),
          ("gnome-control-center", "multitasking"),
          _gs(_WM, "auto-raise", "true"),
          "マルチタスク", labels=("Multitasking",)),
    _task("mutter-workspaces-primary-on", "settings",
          "Turn on workspaces only on primary in the "
          "multitasking settings.",
          (f"gsettings set {_MUT} "
           "workspaces-only-on-primary false",),
          ("gnome-control-center", "multitasking"),
          _gs(_MUT, "workspaces-only-on-primary", "true"),
          "マルチタスク", labels=("Multitasking",)),
    _task("zenity-font-ok", "zenity",
          "Press OK in the font dialog.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-font.txt",),
          ("sh", "-c",
           f"zenity --font-selection > {TESTDIR}/zenity-font.txt"),
          _file("zenity-font.txt", contains=" "),
          "OK", labels=("フォント", "Font")),
    _task("zenity-entry-hide-text", "zenity",
          "Type 'unknown-n' in the password field and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-entry.txt",),
          ("sh", "-c",
           "zenity --entry --hide-text "
           f"> {TESTDIR}/zenity-entry.txt"),
          _file("zenity-entry.txt", contains="unknown-n"),
          "unknown-n", labels=("OK", "Password")),
]
GSETTINGS_KEYS = sorted({
    (_TP, "tap-and-drag"), (_PWR, "idle-dim"),
    (_SND, "allow-volume-above-100-percent"),
    (_WM, "auto-raise"), (_MUT, "workspaces-only-on-primary"),
})
FILES = ["zenity-check.txt", "zenity-font.txt",
         "zenity-entry.txt"]
