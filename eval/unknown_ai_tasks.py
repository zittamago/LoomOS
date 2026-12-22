"""Unknown-app set AI definitions (frozen 2026-12-18).

Thirty-fifth unknown set, post-AH lexicon/explore fixes on
fresh literals: 8 tasks across 6 desktop apps (Text Editor
x2, Files, Software, System Monitor, Terminal x2, Web),
chosen from .desktop names and gsettings schema key names
only (all prior unknown-set keys excluded).  All 8 keys
probe-verified present (type b) on dynabook 2026-12-18.
Backend scoring (gsettings), deterministic reset, max 20
steps.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-ai")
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
    "texteditor": ("テキストエディター", "Text Editor", "note-ai"),
    "nautilus": ("ファイル", "Files", "aios-unknown-ai"),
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
_EPIP = "org.gnome.Epiphany.web"

TASKS = [
    _task("texteditor-matching-brackets-off", "texteditor",
          "Turn off highlight matching brackets in the Text Editor preferences.",
          (f"mkdir -p {_Q} && printf 'ai\\n' > {_Q}/note-ai.txt",
           f"gsettings set {_EDIT} highlight-matching-brackets true"),
          ("gnome-text-editor", f"{TESTDIR}/note-ai.txt"),
          _gs(_EDIT, "highlight-matching-brackets", "false"),
          "Text Editor", labels=("テキストエディター",),
          toggle=("brackets", "括弧", "matching")),
    _task("nautilus-extra-buttons-off", "nautilus",
          "Turn off mouse use extra buttons in the Files preferences.",
          (f"mkdir -p {_Q}",
           f"gsettings set {_NAUT} mouse-use-extra-buttons true"),
          ("nautilus", TESTDIR),
          _gs(_NAUT, "mouse-use-extra-buttons", "false"),
          "Files", labels=("ファイル",),
          toggle=("extra buttons", "ボタン", "mouse")),
    _task("software-refresh-metered-on", "software",
          "Turn on refresh when metered in the Software preferences.",
          (f"gsettings set {_SOFT} refresh-when-metered false",),
          ("gnome-software",),
          _gs(_SOFT, "refresh-when-metered", "true"),
          "Software", labels=("ソフトウェア", "Preferences"),
          toggle=("metered", "従量", "refresh")),
    _task("sysmon-process-memory-iec-on", "sysmon",
          "Turn on process memory in IEC in the System Monitor preferences.",
          (f"gsettings set {_SYSM} process-memory-in-iec false",),
          ("gnome-system-monitor",),
          _gs(_SYSM, "process-memory-in-iec", "true"),
          "System Monitor", labels=("システムモニター",),
          toggle=("iec", "memory", "メモリ")),
    _task("ptyxis-disable-padding-on", "ptyxis",
          "Turn on disable padding in the Terminal preferences.",
          (f"gsettings set {_PTYX} disable-padding false",),
          ("ptyxis",),
          _gs(_PTYX, "disable-padding", "true"),
          "Terminal", labels=("ターミナル", "Ptyxis"),
          toggle=("padding", "余白", "disable")),
    _task("epiphany-new-windows-in-tabs-off", "epiphany",
          "Turn off new windows in tabs in the Web preferences.",
          ("gsettings set org.gnome.Epiphany new-windows-in-tabs true",),
          ("epiphany", "about:blank"),
          _gs("org.gnome.Epiphany", "new-windows-in-tabs", "false"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("tabs", "タブ", "windows")),
    _task("texteditor-recolor-window-off", "texteditor",
          "Turn off recolor window in the Text Editor preferences.",
          (f"mkdir -p {_Q} && printf 'ai\\n' > {_Q}/note-ai.txt",
           f"gsettings set {_EDIT} recolor-window true"),
          ("gnome-text-editor", f"{TESTDIR}/note-ai.txt"),
          _gs(_EDIT, "recolor-window", "false"),
          "Text Editor", labels=("テキストエディター",),
          toggle=("recolor", "色", "window")),
    _task("ptyxis-ignore-osc-title-on", "ptyxis",
          "Turn on ignore osc title in the Terminal preferences.",
          (f"gsettings set {_PTYX} ignore-osc-title false",),
          ("ptyxis",),
          _gs(_PTYX, "ignore-osc-title", "true"),
          "Terminal", labels=("ターミナル", "Ptyxis"),
          toggle=("osc", "title", "タイトル")),
]
GSETTINGS_KEYS = sorted({
    (_EDIT, "highlight-matching-brackets"),
    (_NAUT, "mouse-use-extra-buttons"),
    (_SOFT, "refresh-when-metered"),
    (_SYSM, "process-memory-in-iec"),
    (_PTYX, "disable-padding"),
    ("org.gnome.Epiphany", "new-windows-in-tabs"),
    (_EDIT, "recolor-window"),
    (_PTYX, "ignore-osc-title"),
})
FILES = []
