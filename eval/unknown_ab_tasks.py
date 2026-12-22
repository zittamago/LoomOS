"""Unknown-app set AB definitions (frozen 2026-12-18).

Twenty-eighth unknown set, deliberately beyond Settings/Zenity:
8 tasks across 8 desktop apps (Calculator, Text Editor, Files,
Software, System Monitor, Maps, Snapshot, Ptyxis), chosen from
.desktop names and `gsettings list-keys` key names only; no UI
label of these preference surfaces was inspected before
freezing.  All 8 keys probe-verified present on dynabook
2026-12-18.  Backend scoring (gsettings), deterministic reset,
max 20 steps.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-ab")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "calculator": ("gnome-calculator", "電卓", "Calculator"),
    "texteditor": ("gnome-text-editor", "テキストエディター",
                   "Text Editor"),
    "nautilus": ("nautilus", "ファイル", "Files"),
    "software": ("gnome-software", "ソフトウェア", "Software"),
    "sysmon": ("gnome-system-monitor", "システムモニター",
               "System Monitor"),
    "maps": ("gnome-maps", "マップ", "Maps", "地図"),
    "snapshot": ("snapshot", "カメラ", "Snapshot", "Camera"),
    "ptyxis": ("ptyxis", "ターミナル", "Terminal"),
}
TITLE_PATTERNS = {
    "calculator": ("電卓", "Calculator"),
    "texteditor": ("テキストエディター", "Text Editor", "note-ab"),
    "nautilus": ("ファイル", "Files", "aios-unknown-ab"),
    "software": ("ソフトウェア", "Software"),
    "sysmon": ("システムモニター", "System Monitor"),
    "maps": ("マップ", "Maps", "地図"),
    "snapshot": ("カメラ", "Snapshot", "Camera"),
    "ptyxis": ("Ptyxis", "ターミナル", "Terminal", "ホーム"),
}
APP_PROCESSES = {
    "calculator": "gnome-calculator",
    "texteditor": "gnome-text-editor",
    "nautilus": "nautilus",
    "software": "gnome-software",
    "sysmon": "gnome-system-monitor",
    "maps": "gnome-maps",
    "snapshot": "snapshot",
    "ptyxis": "ptyxis",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_CALC = "org.gnome.calculator"
_EDIT = "org.gnome.TextEditor"
_NAUT = "org.gnome.nautilus.preferences"
_SOFT = "org.gnome.software"
_SYSM = "org.gnome.gnome-system-monitor"
_MAPS = "org.gnome.Maps"
_SNAP = "org.gnome.Snapshot"
_PTYX = "org.gnome.Ptyxis"

TASKS = [
    _task("calculator-show-thousands-on", "calculator",
          "Turn on show thousands separator in the Calculator "
          "preferences.",
          (f"gsettings set {_CALC} show-thousands false",),
          ("gnome-calculator",),
          _gs(_CALC, "show-thousands", "true"),
          "Calculator", labels=("電卓", "Preferences"),
          toggle=("thousands", "桁区切り", "桁")),
    _task("texteditor-line-numbers-on", "texteditor",
          "Turn on show line numbers in the Text Editor "
          "preferences.",
          (f"mkdir -p {_Q} && printf 'ab\\n' > {_Q}/note-ab.txt",
           f"gsettings set {_EDIT} show-line-numbers false"),
          ("gnome-text-editor", f"{TESTDIR}/note-ab.txt"),
          _gs(_EDIT, "show-line-numbers", "true"),
          "Text Editor", labels=("テキストエディター",),
          toggle=("line numbers", "行番号")),
    _task("nautilus-show-hidden-on", "nautilus",
          "Turn on show hidden files in Files.",
          (f"mkdir -p {_Q}",
           f"gsettings set {_NAUT} show-hidden-files false"),
          ("nautilus", TESTDIR),
          _gs(_NAUT, "show-hidden-files", "true"),
          "Files", labels=("ファイル",),
          toggle=("hidden", "隠しファイル")),
    _task("software-download-notify-off", "software",
          "Turn off download updates notifications in the "
          "Software preferences.",
          (f"gsettings set {_SOFT} download-updates-notify true",),
          ("gnome-software",),
          _gs(_SOFT, "download-updates-notify", "false"),
          "Software", labels=("ソフトウェア", "Preferences"),
          toggle=("download", "通知")),
    _task("sysmon-network-bits-on", "sysmon",
          "Turn on show network speed in bits in the System "
          "Monitor preferences.",
          (f"gsettings set {_SYSM} network-in-bits false",),
          ("gnome-system-monitor",),
          _gs(_SYSM, "network-in-bits", "true"),
          "System Monitor", labels=("システムモニター",),
          toggle=("bits", "ビット")),
    _task("maps-measurement-metric", "maps",
          "Set the measurement system to metric in the Maps "
          "preferences.",
          (f"gsettings set {_MAPS} measurement-system 'system'",),
          ("gnome-maps",),
          _gs(_MAPS, "measurement-system", "'metric'"),
          "Maps", labels=("マップ", "地図"),
          toggle=("metric", "メートル", "単位")),
    _task("snapshot-shutter-sound-off", "snapshot",
          "Turn off the shutter sound in the Camera preferences.",
          (f"gsettings set {_SNAP} play-shutter-sound true",),
          ("snapshot",),
          _gs(_SNAP, "play-shutter-sound", "false"),
          "Camera", labels=("カメラ", "Snapshot"),
          toggle=("shutter", "シャッター", "サウンド")),
    _task("ptyxis-audible-bell-off", "ptyxis",
          "Turn off the audible bell in the Terminal preferences.",
          (f"gsettings set {_PTYX} audible-bell true",),
          ("ptyxis",),
          _gs(_PTYX, "audible-bell", "false"),
          "Terminal", labels=("ターミナル", "Ptyxis"),
          toggle=("bell", "ベル")),
]
GSETTINGS_KEYS = sorted({
    (_CALC, "show-thousands"),
    (_EDIT, "show-line-numbers"),
    (_NAUT, "show-hidden-files"),
    (_SOFT, "download-updates-notify"),
    (_SYSM, "network-in-bits"),
    (_MAPS, "measurement-system"),
    (_SNAP, "play-shutter-sound"),
    (_PTYX, "audible-bell"),
})
FILES = []
