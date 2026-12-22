"""Unknown-app set AE definitions (frozen 2026-12-18).

Thirty-first unknown set, post-AD prefs-explore history-total
bound on fresh literals: 8 tasks across 8 desktop apps (Text
Editor, Files, Software, System Monitor, Maps, Terminal,
Camera, Papers), chosen from .desktop names and
`gsettings list-keys` key names only; no UI label of these
preference surfaces was inspected before freezing (AB/AC/AD
keys excluded).  All 8 keys probe-verified present (type b)
on dynabook 2026-12-18.  Backend scoring (gsettings),
deterministic reset, max 20 steps.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-ae")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "texteditor": ("gnome-text-editor", "テキストエディター",
                   "Text Editor"),
    "nautilus": ("nautilus", "ファイル", "Files"),
    "software": ("gnome-software", "ソフトウェア", "Software"),
    "sysmon": ("gnome-system-monitor", "システムモニター",
               "System Monitor"),
    "maps": ("gnome-maps", "地図", "Maps"),
    "ptyxis": ("ptyxis", "ターミナル", "Terminal"),
    "snapshot": ("snapshot", "カメラ", "Snapshot", "Camera"),
    "papers": ("papers", "ドキュメントビューアー", "Papers",
               "Document Viewer"),
}
TITLE_PATTERNS = {
    "texteditor": ("テキストエディター", "Text Editor", "note-ae"),
    "nautilus": ("ファイル", "Files", "aios-unknown-ae"),
    "software": ("ソフトウェア", "Software"),
    "sysmon": ("システムモニター", "System Monitor"),
    "maps": ("地図", "Maps"),
    "ptyxis": ("Ptyxis", "ターミナル", "Terminal", "ホーム"),
    "snapshot": ("カメラ", "Snapshot", "Camera"),
    "papers": ("ドキュメント", "Papers", "Document"),
}
APP_PROCESSES = {
    "texteditor": "gnome-text-editor",
    "nautilus": "nautilus",
    "software": "gnome-software",
    "sysmon": "gnome-system-monitor",
    "maps": "gnome-maps",
    "ptyxis": "ptyxis",
    "snapshot": "snapshot",
    "papers": "papers",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_EDIT = "org.gnome.TextEditor"
_NAUT = "org.gnome.nautilus.preferences"
_SOFT = "org.gnome.software"
_SYSM = "org.gnome.gnome-system-monitor"
_MAPS = "org.gnome.Maps"
_PTYX = "org.gnome.Ptyxis"
_SNAP = "org.gnome.Snapshot"
_PAPE = "org.gnome.Papers"

TASKS = [
    _task("texteditor-show-map-on", "texteditor",
          "Turn on show map in the Text Editor preferences.",
          (f"mkdir -p {_Q} && printf 'ae\\n' > {_Q}/note-ae.txt",
           f"gsettings set {_EDIT} show-map false"),
          ("gnome-text-editor", f"{TESTDIR}/note-ae.txt"),
          _gs(_EDIT, "show-map", "true"),
          "Text Editor", labels=("テキストエディター",),
          toggle=("map", "マップ", "ミニマップ")),
    _task("nautilus-delete-permanently-on", "nautilus",
          "Turn on show delete permanently in the Files "
          "preferences.",
          (f"mkdir -p {_Q}",
           f"gsettings set {_NAUT} show-delete-permanently false"),
          ("nautilus", TESTDIR),
          _gs(_NAUT, "show-delete-permanently", "true"),
          "Files", labels=("ファイル",),
          toggle=("delete permanently", "完全に削除")),
    _task("software-only-verified-apps-on", "software",
          "Turn on show only verified apps in the Software "
          "preferences.",
          (f"gsettings set {_SOFT} show-only-verified-apps false",),
          ("gnome-software",),
          _gs(_SOFT, "show-only-verified-apps", "true"),
          "Software", labels=("ソフトウェア", "Preferences"),
          toggle=("verified", "検証済み")),
    _task("sysmon-cpu-stacked-chart-on", "sysmon",
          "Turn on CPU stacked area chart in the System Monitor "
          "preferences.",
          (f"gsettings set {_SYSM} cpu-stacked-area-chart false",),
          ("gnome-system-monitor",),
          _gs(_SYSM, "cpu-stacked-area-chart", "true"),
          "System Monitor", labels=("システムモニター",),
          toggle=("stacked", "積み上げ", "エリアチャート")),
    _task("maps-location-marker-off", "maps",
          "Turn off show location marker in the Maps "
          "preferences.",
          (f"gsettings set {_MAPS} show-location-marker true",),
          ("gnome-maps",),
          _gs(_MAPS, "show-location-marker", "false"),
          "Maps", labels=("地図", "Maps"),
          toggle=("location marker", "位置マーカー", "現在地")),
    _task("ptyxis-prompt-on-close-off", "ptyxis",
          "Turn off prompt on close in the Terminal "
          "preferences.",
          (f"gsettings set {_PTYX} prompt-on-close true",),
          ("ptyxis",),
          _gs(_PTYX, "prompt-on-close", "false"),
          "Terminal", labels=("ターミナル", "Ptyxis"),
          toggle=("prompt on close", "閉じる", "確認")),
    _task("snapshot-audio-recording-off", "snapshot",
          "Turn off audio recording in the Camera preferences.",
          (f"gsettings set {_SNAP} enable-audio-recording true",),
          ("snapshot",),
          _gs(_SNAP, "enable-audio-recording", "false"),
          "Camera", labels=("カメラ", "Snapshot"),
          toggle=("audio", "音声", "録音")),
    _task("papers-override-restrictions-off", "papers",
          "Turn off override restrictions in the Document "
          "Viewer preferences.",
          (f"gsettings set {_PAPE} override-restrictions true",),
          ("papers",),
          _gs(_PAPE, "override-restrictions", "false"),
          "Papers", labels=("ドキュメント", "Papers"),
          toggle=("override", "制限", "上書き")),
]
GSETTINGS_KEYS = sorted({
    (_EDIT, "show-map"),
    (_NAUT, "show-delete-permanently"),
    (_SOFT, "show-only-verified-apps"),
    (_SYSM, "cpu-stacked-area-chart"),
    (_MAPS, "show-location-marker"),
    (_PTYX, "prompt-on-close"),
    (_SNAP, "enable-audio-recording"),
    (_PAPE, "override-restrictions"),
})
FILES = []
