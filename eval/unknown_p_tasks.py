"""Unknown-app set P definitions (frozen 2026-12-17).

Sixteenth unknown set, post-O shapes: native intent term
generation (word splitting, enabled->services) and
transition history guard.  Fresh surfaces never tuned in
A-O/Tier1-3: privacy remove-old-trash, media-handling
automount-open/autorun-never, a11y screen-magnifier,
interface clock-show-seconds/enable-animations, zenity
scale/checklist new literals.  Chosen from .desktop +
gsettings key names only; no UI inspection before freeze.
Two conditions: no-pack / with-pack.  Backend scoring,
deterministic reset, max 20.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-p")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "settings": ("gnome-control-center", "設定", "Settings",
                 "プライバシー", "Privacy", "メディア",
                 "Media", "アクセシビリティ",
                 "Accessibility", "外観", "Appearance"),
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

_PRIV = "org.gnome.desktop.privacy"
_MEDIA = "org.gnome.desktop.media-handling"
_A11Y = "org.gnome.desktop.a11y.applications"
_IFACE = "org.gnome.desktop.interface"

TASKS = [
    _task("zenity-checklist-iota", "zenity",
          "Check iota in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-check.txt",),
          ("sh", "-c",
           "zenity --list --checklist --column=Pick "
           "--column=Choice FALSE alpha FALSE iota FALSE omega "
           f"> {TESTDIR}/zenity-check.txt"),
          _file("zenity-check.txt", contains="iota"),
          "iota", labels=("OK", "alpha", "omega")),
    _task("zenity-scale-65", "zenity",
          "Set the scale to 65 and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-scale.txt",),
          ("sh", "-c",
           "zenity --scale --min-value=0 --max-value=100 "
           f"--value=10 > {TESTDIR}/zenity-scale.txt"),
          _file("zenity-scale.txt", contains="65"),
          "65", labels=("OK",)),
    _task("privacy-remove-old-trash-on", "settings",
          "Turn on remove old trash files in the privacy "
          "settings.",
          (f"gsettings set {_PRIV} remove-old-trash-files false",),
          ("gnome-control-center", "privacy"),
          _gs(_PRIV, "remove-old-trash-files", "true"),
          "プライバシー", labels=("Privacy",)),
    _task("media-automount-open-off", "settings",
          "Turn off automount open in the media settings.",
          (f"gsettings set {_MEDIA} automount-open true",),
          ("gnome-control-center", "removable-media"),
          _gs(_MEDIA, "automount-open", "false"),
          "メディア", labels=("Media",)),
    _task("media-autorun-never-on", "settings",
          "Turn on autorun never in the media settings.",
          (f"gsettings set {_MEDIA} autorun-never false",),
          ("gnome-control-center", "removable-media"),
          _gs(_MEDIA, "autorun-never", "true"),
          "メディア", labels=("Media",)),
    _task("a11y-screen-magnifier-on", "settings",
          "Turn on screen magnifier in the accessibility "
          "settings.",
          (f"gsettings set {_A11Y} screen-magnifier-enabled false",),
          ("gnome-control-center", "universal-access"),
          _gs(_A11Y, "screen-magnifier-enabled", "true"),
          "アクセシビリティ", labels=("Accessibility",)),
    _task("interface-clock-seconds-on", "settings",
          "Turn on clock show seconds in the appearance "
          "settings.",
          (f"gsettings set {_IFACE} clock-show-seconds false",),
          ("gnome-control-center", "appearance"),
          _gs(_IFACE, "clock-show-seconds", "true"),
          "外観", labels=("Appearance",)),
    _task("interface-animations-off", "settings",
          "Turn off enable animations in the appearance "
          "settings.",
          (f"gsettings set {_IFACE} enable-animations true",),
          ("gnome-control-center", "appearance"),
          _gs(_IFACE, "enable-animations", "false"),
          "外観", labels=("Appearance",)),
]
GSETTINGS_KEYS = sorted({
    (_PRIV, "remove-old-trash-files"),
    (_MEDIA, "automount-open"),
    (_MEDIA, "autorun-never"),
    (_A11Y, "screen-magnifier-enabled"),
    (_IFACE, "clock-show-seconds"),
    (_IFACE, "enable-animations"),
})
FILES = ["zenity-check.txt", "zenity-scale.txt"]
