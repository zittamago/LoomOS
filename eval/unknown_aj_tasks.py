"""Unknown-app set AJ definitions (frozen 2026-12-18).

Thirty-sixth unknown set, post-AI on fresh literals: 8 tasks
across 5 desktop apps (Text Editor x2, Software, System
Monitor, Terminal x2, Web x2), chosen from .desktop names and
gsettings schema key names only (all prior unknown-set keys
excluded).  All 8 keys probe-verified present (type b) on
dynabook 2026-12-18.  Refrozen after first run was
invalidated: org.gnome.Epiphany.web is a relocatable schema
and needs its path, otherwise reset/check silently fail.
Backend scoring (gsettings),
deterministic reset, max 20 steps.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-aj")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "texteditor": ("gnome-text-editor", "テキストエディター",
                   "Text Editor"),
    "software": ("gnome-software", "ソフトウェア", "Software"),
    "sysmon": ("gnome-system-monitor", "システムモニター",
               "System Monitor"),
    "ptyxis": ("ptyxis", "ターミナル", "Terminal"),
    "epiphany": ("epiphany", "ウェブ", "Web", "Epiphany"),
}
TITLE_PATTERNS = {
    "texteditor": ("テキストエディター", "Text Editor", "note-aj"),
    "software": ("ソフトウェア", "Software"),
    "sysmon": ("システムモニター", "System Monitor"),
    "ptyxis": ("Ptyxis", "ターミナル", "Terminal", "ホーム"),
    "epiphany": ("ウェブ", "Web", "Epiphany", "about"),
}
APP_PROCESSES = {
    "texteditor": "gnome-text-editor",
    "software": "gnome-software",
    "sysmon": "gnome-system-monitor",
    "ptyxis": "ptyxis",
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
_SOFT = "org.gnome.software"
_SYSM = "org.gnome.gnome-system-monitor"
_PTYX = "org.gnome.Ptyxis"
_EPIPW = "org.gnome.Epiphany.web:/org/gnome/epiphany/web/"

TASKS = [
    _task("texteditor-auto-indent-on", "texteditor",
          "Turn on auto indent in the Text Editor preferences.",
          (f"mkdir -p {_Q} && printf 'aj\\n' > {_Q}/note-aj.txt",
           f"gsettings set {_EDIT} auto-indent false"),
          ("gnome-text-editor", f"{TESTDIR}/note-aj.txt"),
          _gs(_EDIT, "auto-indent", "true"),
          "Text Editor", labels=("テキストエディター",),
          toggle=("indent", "インデント", "auto")),
    _task("software-prompt-nonfree-off", "software",
          "Turn off prompt for nonfree in the Software preferences.",
          (f"gsettings set {_SOFT} prompt-for-nonfree true",),
          ("gnome-software",),
          _gs(_SOFT, "prompt-for-nonfree", "false"),
          "Software", labels=("ソフトウェア", "Preferences"),
          toggle=("nonfree", "prompt", "プロンプト")),
    _task("sysmon-cpu-smooth-graph-off", "sysmon",
          "Turn off cpu smooth graph in the System Monitor preferences.",
          (f"gsettings set {_SYSM} cpu-smooth-graph true",),
          ("gnome-system-monitor",),
          _gs(_SYSM, "cpu-smooth-graph", "false"),
          "System Monitor", labels=("システムモニター",),
          toggle=("smooth", "graph", "グラフ")),
    _task("ptyxis-restore-window-size-on", "ptyxis",
          "Turn on restore window size in the Terminal preferences.",
          (f"gsettings set {_PTYX} restore-window-size false",),
          ("ptyxis",),
          _gs(_PTYX, "restore-window-size", "true"),
          "Terminal", labels=("ターミナル", "Ptyxis"),
          toggle=("restore", "window size", "サイズ")),
    _task("epiphany-enable-popups-on", "epiphany",
          "Turn on enable popups in the Web preferences.",
          (f"gsettings set {_EPIPW} enable-popups false",),
          ("epiphany", "about:blank"),
          _gs(_EPIPW, "enable-popups", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("popups", "ポップアップ", "popup")),
    _task("texteditor-use-system-font-off", "texteditor",
          "Turn off use system font in the Text Editor preferences.",
          (f"mkdir -p {_Q} && printf 'aj\\n' > {_Q}/note-aj.txt",
           f"gsettings set {_EDIT} use-system-font true"),
          ("gnome-text-editor", f"{TESTDIR}/note-aj.txt"),
          _gs(_EDIT, "use-system-font", "false"),
          "Text Editor", labels=("テキストエディター",),
          toggle=("system font", "フォント", "font")),
    _task("epiphany-remember-passwords-off", "epiphany",
          "Turn off remember passwords in the Web preferences.",
          (f"gsettings set {_EPIPW} remember-passwords true",),
          ("epiphany", "about:blank"),
          _gs(_EPIPW, "remember-passwords", "false"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("passwords", "パスワード", "remember")),
    _task("ptyxis-visual-process-leader-on", "ptyxis",
          "Turn on visual process leader in the Terminal preferences.",
          (f"gsettings set {_PTYX} visual-process-leader false",),
          ("ptyxis",),
          _gs(_PTYX, "visual-process-leader", "true"),
          "Terminal", labels=("ターミナル", "Ptyxis"),
          toggle=("process leader", "visual", "プロセス")),
]
GSETTINGS_KEYS = sorted({
    (_EDIT, "auto-indent"),
    (_SOFT, "prompt-for-nonfree"),
    (_SYSM, "cpu-smooth-graph"),
    (_PTYX, "restore-window-size"),
    (_EPIPW, "enable-popups"),
    (_EDIT, "use-system-font"),
    (_EPIPW, "remember-passwords"),
    (_PTYX, "visual-process-leader"),
})
FILES = []
