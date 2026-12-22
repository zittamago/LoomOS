"""Unknown-app set AH definitions (frozen 2026-12-18).

Thirty-fourth unknown set, post-AG arrival/twin fixes on fresh literals: 8 tasks
across 6 desktop apps (Text Editor x2, Files, Software x2,
System Monitor, Terminal, Web), chosen from .desktop names
and gsettings schema key names only; no UI label of these
preference surfaces was inspected before freezing (all
prior unknown-set keys excluded).  All 8 keys probe-verified
present (type b) on dynabook 2026-12-18.  Backend scoring
(gsettings), deterministic reset, max 20 steps.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-ah")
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
    "texteditor": ("テキストエディター", "Text Editor", "note-ah"),
    "nautilus": ("ファイル", "Files", "aios-unknown-ah"),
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
    _task("texteditor-show-grid-on", "texteditor",
          "Turn on show grid in the Text Editor preferences.",
          (f"mkdir -p {_Q} && printf 'ah\n' > {_Q}/note-ah.txt",
           f"gsettings set {_EDIT} show-grid false"),
          ("gnome-text-editor", f"{TESTDIR}/note-ah.txt"),
          _gs(_EDIT, "show-grid", "true"),
          "Text Editor", labels=("テキストエディター",),
          toggle=("grid", "グリッド")),
    _task("nautilus-sort-reverse-on", "nautilus",
          "Turn on sort in reverse order in the Files preferences.",
          (f"mkdir -p {_Q}",
           f"gsettings set {_NAUT} default-sort-in-reverse-order false"),
          ("nautilus", TESTDIR),
          _gs(_NAUT, "default-sort-in-reverse-order", "true"),
          "Files", labels=("ファイル",),
          toggle=("reverse order", "逆順", "sort", "並べ替え")),
    _task("software-allow-updates-off", "software",
          "Turn off allow updates in the Software preferences.",
          (f"gsettings set {_SOFT} allow-updates true",),
          ("gnome-software",),
          _gs(_SOFT, "allow-updates", "false"),
          "Software", labels=("ソフトウェア", "Preferences"),
          toggle=("allow updates", "アップデート", "更新")),
    _task("sysmon-kill-dialog-off", "sysmon",
          "Turn off the kill dialog in the System Monitor preferences.",
          (f"gsettings set {_SYSM} kill-dialog true",),
          ("gnome-system-monitor",),
          _gs(_SYSM, "kill-dialog", "false"),
          "System Monitor", labels=("システムモニター",),
          toggle=("kill", "終了", "dialog", "ダイアログ")),
    _task("ptyxis-inhibit-logout-on", "ptyxis",
          "Turn on inhibit logout in the Terminal preferences.",
          (f"gsettings set {_PTYX} inhibit-logout false",),
          ("ptyxis",),
          _gs(_PTYX, "inhibit-logout", "true"),
          "Terminal", labels=("ターミナル", "Ptyxis"),
          toggle=("inhibit logout", "ログアウト", "logout")),
    _task("epiphany-adblock-on", "epiphany",
          "Turn on adblock in the Web preferences.",
          (f"gsettings set {_EPIP} enable-adblock false",),
          ("epiphany", "about:blank"),
          _gs(_EPIP, "enable-adblock", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("adblock", "広告", "ブロック")),
    _task("texteditor-wrap-text-off", "texteditor",
          "Turn off wrap text in the Text Editor preferences.",
          (f"mkdir -p {_Q} && printf 'ah\n' > {_Q}/note-ah.txt",
           f"gsettings set {_EDIT} wrap-text true"),
          ("gnome-text-editor", f"{TESTDIR}/note-ah.txt"),
          _gs(_EDIT, "wrap-text", "false"),
          "Text Editor", labels=("テキストエディター",),
          toggle=("wrap text", "折り返し", "wrap")),
    _task("software-show-nonfree-ui-off", "software",
          "Turn off show nonfree in the Software preferences.",
          (f"gsettings set {_SOFT} show-nonfree-ui true",),
          ("gnome-software",),
          _gs(_SOFT, "show-nonfree-ui", "false"),
          "Software", labels=("ソフトウェア", "Preferences"),
          toggle=("nonfree", "非フリー", "proprietary")),
]
GSETTINGS_KEYS = sorted({
    (_EDIT, "show-grid"),
    (_NAUT, "default-sort-in-reverse-order"),
    (_SOFT, "allow-updates"),
    (_SYSM, "kill-dialog"),
    (_PTYX, "inhibit-logout"),
    (_EPIP, "enable-adblock"),
    (_EDIT, "wrap-text"),
    (_SOFT, "show-nonfree-ui"),
})
FILES = []
