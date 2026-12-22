"""Unknown-app set AF definitions (frozen 2026-12-18).

Thirty-second unknown set, post-AE prefs-explore total-step
cap (8) on fresh literals: 8 tasks across 8 desktop apps
(Text Editor, Files, Software, System Monitor, Terminal,
Camera, Simple Scan, Web), chosen from .desktop names and
`gsettings list-keys` key names only; no UI label of these
preference surfaces was inspected before freezing (AB-AE
keys excluded).  All 8 keys probe-verified present (type b)
on dynabook 2026-12-18.  Backend scoring (gsettings),
deterministic reset, max 20 steps.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-af")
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
    "texteditor": ("テキストエディター", "Text Editor", "note-af"),
    "nautilus": ("ファイル", "Files", "aios-unknown-af"),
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
    _task("texteditor-spellcheck-on", "texteditor",
          "Turn on spellcheck in the Text Editor preferences.",
          (f"mkdir -p {_Q} && printf 'af\\n' > {_Q}/note-af.txt",
           f"gsettings set {_EDIT} spellcheck false"),
          ("gnome-text-editor", f"{TESTDIR}/note-af.txt"),
          _gs(_EDIT, "spellcheck", "true"),
          "Text Editor", labels=("テキストエディター",),
          toggle=("spellcheck", "スペルチェック")),
    _task("nautilus-fts-enabled-on", "nautilus",
          "Turn on full text search in the Files preferences.",
          (f"mkdir -p {_Q}",
           f"gsettings set {_NAUT} fts-enabled false"),
          ("nautilus", TESTDIR),
          _gs(_NAUT, "fts-enabled", "true"),
          "Files", labels=("ファイル",),
          toggle=("full text search", "全文検索", "検索")),
    _task("software-installed-page-show-size-on", "software",
          "Turn on show size on the installed page in the "
          "Software preferences.",
          (f"gsettings set {_SOFT} installed-page-show-size false",),
          ("gnome-software",),
          _gs(_SOFT, "installed-page-show-size", "true"),
          "Software", labels=("ソフトウェア", "Preferences"),
          toggle=("show size", "サイズ", "installed")),
    _task("sysmon-logarithmic-scale-on", "sysmon",
          "Turn on logarithmic scale in the System Monitor "
          "preferences.",
          (f"gsettings set {_SYSM} logarithmic-scale false",),
          ("gnome-system-monitor",),
          _gs(_SYSM, "logarithmic-scale", "true"),
          "System Monitor", labels=("システムモニター",),
          toggle=("logarithmic", "対数")),
    _task("ptyxis-toast-on-copy-clipboard-off", "ptyxis",
          "Turn off toast on copy clipboard in the Terminal "
          "preferences.",
          (f"gsettings set {_PTYX} toast-on-copy-clipboard true",),
          ("ptyxis",),
          _gs(_PTYX, "toast-on-copy-clipboard", "false"),
          "Terminal", labels=("ターミナル", "Ptyxis"),
          toggle=("toast", "copy", "コピー", "クリップボード")),
    _task("snapshot-hardware-encoding-on", "snapshot",
          "Turn on hardware encoding in the Camera preferences.",
          (f"gsettings set {_SNAP} enable-hardware-encoding false",),
          ("snapshot",),
          _gs(_SNAP, "enable-hardware-encoding", "true"),
          "Camera", labels=("カメラ", "Snapshot"),
          toggle=("hardware encoding", "ハードウェア", "エンコード")),
    _task("simplescan-postproc-keep-original-on", "simplescan",
          "Turn on keep original after postprocessing in the "
          "Document Scanner preferences.",
          (f"gsettings set {_SCAN} postproc-keep-original false",),
          ("simple-scan",),
          _gs(_SCAN, "postproc-keep-original", "true"),
          "Document Scanner", labels=("スキャン", "Scanner"),
          toggle=("keep original", "オリジナル", "元の")),
    _task("epiphany-caret-browsing-on", "epiphany",
          "Turn on caret browsing in the Web preferences.",
          (f"gsettings set {_EPIP} enable-caret-browsing false",),
          ("epiphany", "about:blank"),
          _gs(_EPIP, "enable-caret-browsing", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("caret browsing", "キャレット")),
]
GSETTINGS_KEYS = sorted({
    (_EDIT, "spellcheck"),
    (_NAUT, "fts-enabled"),
    (_SOFT, "installed-page-show-size"),
    (_SYSM, "logarithmic-scale"),
    (_PTYX, "toast-on-copy-clipboard"),
    (_SNAP, "enable-hardware-encoding"),
    (_SCAN, "postproc-keep-original"),
    (_EPIP, "enable-caret-browsing"),
})
FILES = []
