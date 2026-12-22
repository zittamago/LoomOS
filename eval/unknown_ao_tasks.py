"""Unknown-app set AO definitions (frozen 2026-12-18).

Forty-first unknown set, post-AN on fresh literals: 8 tasks
across 6 desktop apps (Web x3, System Monitor, Papers,
Text Editor, Terminal, Software), chosen from .desktop names
and gsettings schema key names only (all prior unknown-set
keys excluded).  All 8 keys probe-verified present (type b)
on dynabook 2026-12-18.  Epiphany.web relocatable schema
path included.  Backend scoring (gsettings), deterministic
reset, max 20 steps.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-ao")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "epiphany": ("epiphany", "ウェブ", "Web", "Epiphany"),
    "sysmon": ("gnome-system-monitor", "システムモニター",
               "System Monitor"),
    "papers": ("papers", "ドキュメントビューアー", "Papers",
               "Document Viewer"),
    "texteditor": ("gnome-text-editor", "テキストエディター",
                   "Text Editor"),
    "ptyxis": ("ptyxis", "ターミナル", "Terminal"),
    "software": ("gnome-software", "ソフトウェア", "Software"),
}
TITLE_PATTERNS = {
    "epiphany": ("ウェブ", "Web", "Epiphany", "about"),
    "sysmon": ("システムモニター", "System Monitor"),
    "papers": ("ドキュメント", "Papers", "Document"),
    "texteditor": ("テキストエディター", "Text Editor", "note-ao"),
    "ptyxis": ("Ptyxis", "ターミナル", "Terminal", "ホーム"),
    "software": ("ソフトウェア", "Software"),
}
APP_PROCESSES = {
    "epiphany": "epiphany",
    "sysmon": "gnome-system-monitor",
    "papers": "papers",
    "texteditor": "gnome-text-editor",
    "ptyxis": "ptyxis",
    "software": "gnome-software",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_EPIP = "org.gnome.Epiphany"
_EPIPW = "org.gnome.Epiphany.web:/org/gnome/epiphany/web/"
_SYSMD = "org.gnome.gnome-system-monitor.disksview"
_PAPD = "org.gnome.Papers.Default"
_TEXT = "org.gnome.TextEditor"
_PTYX = "org.gnome.Ptyxis"
_SOFT = "org.gnome.software"

TASKS = [
    _task("epiphany-warn-on-close-unsubmitted-data-off", "epiphany",
          "Turn off warn on close unsubmitted data in the Web preferences.",
          (f"gsettings set {_EPIP} warn-on-close-unsubmitted-data true",),
          ("epiphany", "about:blank"),
          _gs(_EPIP, "warn-on-close-unsubmitted-data", "false"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("warn", "unsubmitted", "警告")),
    _task("sysmon-col-available-visible-off", "sysmon",
          "Turn off col available visible in the System Monitor preferences.",
          (f"gsettings set {_SYSMD} col-available-visible true",),
          ("gnome-system-monitor",),
          _gs(_SYSMD, "col-available-visible", "false"),
          "System Monitor", labels=("システムモニター",),
          toggle=("available", "利用可能")),
    _task("papers-enable-spellchecking-off", "papers",
          "Turn off enable spellchecking in the Papers preferences.",
          (f"gsettings set {_PAPD} enable-spellchecking true",),
          ("papers",),
          _gs(_PAPD, "enable-spellchecking", "false"),
          "Papers", labels=("ドキュメント", "Papers"),
          toggle=("spellchecking", "spell", "スペル")),
    _task("texteditor-restore-session-off", "texteditor",
          "Turn off restore session in the Text Editor preferences.",
          (f"mkdir -p {_Q} && printf 'ao\\n' > {_Q}/note-ao.txt",
           f"gsettings set {_TEXT} restore-session true"),
          ("gnome-text-editor", f"{TESTDIR}/note-ao.txt"),
          _gs(_TEXT, "restore-session", "false"),
          "Text Editor", labels=("テキストエディター", "Text Editor"),
          toggle=("restore", "session", "セッション", "復元")),
    _task("epiphany-enable-autosearch-off", "epiphany",
          "Turn off enable autosearch in the Web preferences.",
          (f"gsettings set {_EPIPW} enable-autosearch true",),
          ("epiphany", "about:blank"),
          _gs(_EPIPW, "enable-autosearch", "false"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("autosearch", "search", "検索")),
    _task("ptyxis-use-system-font-on", "ptyxis",
          "Turn on use system font in the Terminal preferences.",
          (f"gsettings set {_PTYX} use-system-font false",),
          ("ptyxis",),
          _gs(_PTYX, "use-system-font", "true"),
          "Terminal", labels=("ターミナル", "Ptyxis"),
          toggle=("system font", "font", "フォント")),
    _task("software-install-bundles-system-wide-off", "software",
          "Turn off install bundles system wide in the Software preferences.",
          (f"gsettings set {_SOFT} install-bundles-system-wide true",),
          ("gnome-software",),
          _gs(_SOFT, "install-bundles-system-wide", "false"),
          "Software", labels=("ソフトウェア", "Software"),
          toggle=("bundles", "install", "インストール")),
    _task("epiphany-enable-navigation-gestures-off", "epiphany",
          "Turn off enable navigation gestures in the Web preferences.",
          (f"gsettings set {_EPIPW} enable-navigation-gestures true",),
          ("epiphany", "about:blank"),
          _gs(_EPIPW, "enable-navigation-gestures", "false"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("navigation", "gestures", "ジェスチャー")),
]
GSETTINGS_KEYS = sorted({
    (_EPIP, "warn-on-close-unsubmitted-data"),
    (_SYSMD, "col-available-visible"),
    (_PAPD, "enable-spellchecking"),
    (_TEXT, "restore-session"),
    (_EPIPW, "enable-autosearch"),
    (_PTYX, "use-system-font"),
    (_SOFT, "install-bundles-system-wide"),
    (_EPIPW, "enable-navigation-gestures"),
})
FILES = []
