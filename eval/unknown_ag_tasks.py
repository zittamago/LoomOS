"""Unknown-app set AG definitions (frozen 2026-12-18).

Thirty-third unknown set, post-AF arrival/menu reopen
loop + same-name chk twin fixes on fresh literals: 8 tasks
across 8 desktop apps (Text Editor, Files, Software, System
Monitor, Terminal, Camera, Simple Scan, Web), chosen from
.desktop names and `gsettings list-keys` key names only; no
UI label of these preference surfaces was inspected before
freezing (AB-AF keys excluded).  All 8 keys probe-verified
present (type b) on dynabook 2026-12-18.  Backend scoring
(gsettings), deterministic reset, max 20 steps.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-ag")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "texteditor": ("gnome-text-editor", "テキストエディター",
                   "Text Editor"),
    "nautilus": ("nautilus", "ファイル", "Files"),
    "software": ("gnome-software", "ソフトウェア", "Software"),
    "sysmon": ("gnome-system-monitor", "システムモニター",
               "System Monitor"),
    "ptyxis": ("ptyxis", "ターミナル", "Terminal"),
    "snapshot": ("snapshot", "カメラ", "Snapshot", "Camera"),
    "simplescan": ("simple-scan", "ドキュメントスキャナー",
                   "Simple Scan", "Document Scanner"),
    "epiphany": ("epiphany", "ウェブ", "Web", "Epiphany"),
}
TITLE_PATTERNS = {
    "texteditor": ("テキストエディター", "Text Editor", "note-ag"),
    "nautilus": ("ファイル", "Files", "aios-unknown-ag"),
    "software": ("ソフトウェア", "Software"),
    "sysmon": ("システムモニター", "System Monitor"),
    "ptyxis": ("Ptyxis", "ターミナル", "Terminal", "ホーム"),
    "snapshot": ("カメラ", "Snapshot", "Camera"),
    "simplescan": ("スキャン", "Simple Scan", "Document Scanner"),
    "epiphany": ("ウェブ", "Web", "Epiphany", "about"),
}
APP_PROCESSES = {
    "texteditor": "gnome-text-editor",
    "nautilus": "nautilus",
    "software": "gnome-software",
    "sysmon": "gnome-system-monitor",
    "ptyxis": "ptyxis",
    "snapshot": "snapshot",
    "simplescan": "simple-scan",
    "epiphany": "epiphany",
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
_PTYX = "org.gnome.Ptyxis"
_SNAP = "org.gnome.Snapshot"
_SCAN = "org.gnome.SimpleScan"
_EPIP = "org.gnome.Epiphany"

TASKS = [
    _task("texteditor-show-right-margin-on", "texteditor",
          "Turn on show right margin in the Text Editor preferences.",
          (f"mkdir -p {_Q} && printf 'ag\\n' > {_Q}/note-ag.txt",
           f"gsettings set {_EDIT} show-right-margin false"),
          ("gnome-text-editor", f"{TESTDIR}/note-ag.txt"),
          _gs(_EDIT, "show-right-margin", "true"),
          "Text Editor", labels=("テキストエディター",),
          toggle=("right margin", "右マージン", "マージン")),
    _task("nautilus-open-folder-on-dnd-hover-on", "nautilus",
          "Turn on open folder on drag and drop hover in the Files preferences.",
          (f"mkdir -p {_Q}",
           f"gsettings set {_NAUT} open-folder-on-dnd-hover false"),
          ("nautilus", TESTDIR),
          _gs(_NAUT, "open-folder-on-dnd-hover", "true"),
          "Files", labels=("ファイル",),
          toggle=("drag and drop", "ドラッグ", "hover", "ホバー")),
    _task("software-download-updates-off", "software",
          "Turn off download updates in the Software preferences.",
          (f"gsettings set {_SOFT} download-updates true",),
          ("gnome-software",),
          _gs(_SOFT, "download-updates", "false"),
          "Software", labels=("ソフトウェア", "Preferences"),
          toggle=("download updates", "アップデートをダウンロード", "ダウンロード")),
    _task("sysmon-smooth-refresh-on", "sysmon",
          "Turn on smooth refresh in the System Monitor preferences.",
          (f"gsettings set {_SYSM} smooth-refresh false",),
          ("gnome-system-monitor",),
          _gs(_SYSM, "smooth-refresh", "true"),
          "System Monitor", labels=("システムモニター",),
          toggle=("smooth refresh", "スムーズ", "更新")),
    _task("ptyxis-enable-zoom-scroll-ctrl-on", "ptyxis",
          "Turn on zoom scroll with ctrl in the Terminal preferences.",
          (f"gsettings set {_PTYX} enable-zoom-scroll-ctrl false",),
          ("ptyxis",),
          _gs(_PTYX, "enable-zoom-scroll-ctrl", "true"),
          "Terminal", labels=("ターミナル", "Ptyxis"),
          toggle=("zoom", "ズーム", "ctrl", "スクロール")),
    _task("snapshot-show-composition-guidelines-on", "snapshot",
          "Turn on show composition guidelines in the Camera preferences.",
          (f"gsettings set {_SNAP} show-composition-guidelines false",),
          ("snapshot",),
          _gs(_SNAP, "show-composition-guidelines", "true"),
          "Camera", labels=("カメラ", "Snapshot"),
          toggle=("composition guidelines", "ガイドライン", "構図")),
    _task("simplescan-postproc-enabled-off", "simplescan",
          "Turn off postprocessing in the Document Scanner preferences.",
          (f"gsettings set {_SCAN} postproc-enabled true",),
          ("simple-scan",),
          _gs(_SCAN, "postproc-enabled", "false"),
          "Document Scanner", labels=("スキャン", "Scanner"),
          toggle=("postprocessing", "後処理", "postproc")),
    _task("epiphany-use-search-suggestions-off", "epiphany",
          "Turn off search suggestions in the Web preferences.",
          (f"gsettings set {_EPIP} use-search-suggestions true",),
          ("epiphany", "about:blank"),
          _gs(_EPIP, "use-search-suggestions", "false"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("search suggestions", "検索候補", "候補")),
]
GSETTINGS_KEYS = sorted({
    (_EDIT, "show-right-margin"),
    (_NAUT, "open-folder-on-dnd-hover"),
    (_SOFT, "download-updates"),
    (_SYSM, "smooth-refresh"),
    (_PTYX, "enable-zoom-scroll-ctrl"),
    (_SNAP, "show-composition-guidelines"),
    (_SCAN, "postproc-enabled"),
    (_EPIP, "use-search-suggestions"),
})
FILES = []
