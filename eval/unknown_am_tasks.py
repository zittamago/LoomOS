"""Unknown-app set AM definitions (frozen 2026-12-18).

Thirty-ninth unknown set, post-AL on fresh literals: 8 tasks
across 5 desktop apps (Web x3, System Monitor x2, Papers,
Text Editor, Files), chosen from .desktop names and gsettings
schema key names only (all prior unknown-set keys excluded).
All 8 keys probe-verified present (type b) on dynabook
2026-12-18.  Epiphany.web relocatable schema path included.
Backend scoring (gsettings),
deterministic reset, max 20 steps.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-am")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "epiphany": ("epiphany", "ウェブ", "Web", "Epiphany"),
    "sysmon": ("gnome-system-monitor", "システムモニター",
               "System Monitor"),
    "papers": ("papers", "ドキュメントビューアー", "Papers",
               "Document Viewer"),
    "texteditor": ("gnome-text-editor", "テキストエディター",
                   "Text Editor"),
    "nautilus": ("nautilus", "ファイル", "Files"),
}
TITLE_PATTERNS = {
    "epiphany": ("ウェブ", "Web", "Epiphany", "about"),
    "sysmon": ("システムモニター", "System Monitor"),
    "papers": ("ドキュメント", "Papers", "Document"),
    "texteditor": ("テキストエディター", "Text Editor", "note-am"),
    "nautilus": ("ファイル", "Files", "aios-unknown-am"),
}
APP_PROCESSES = {
    "epiphany": "epiphany",
    "sysmon": "gnome-system-monitor",
    "papers": "papers",
    "texteditor": "gnome-text-editor",
    "nautilus": "nautilus",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_EPIPW = "org.gnome.Epiphany.web:/org/gnome/epiphany/web/"
_SYSM = "org.gnome.gnome-system-monitor"
_SYSMD = "org.gnome.gnome-system-monitor.disksview"
_PAPD = "org.gnome.Papers.Default"
_EDIT = "org.gnome.TextEditor"
_NAUTL = "org.gnome.nautilus.list-view"

TASKS = [
    _task("epiphany-cookie-banner-off", "epiphany",
          "Turn off cookie banner in the Web preferences.",
          (f"gsettings set {_EPIPW} enable-cookie-banner true",),
          ("epiphany", "about:blank"),
          _gs(_EPIPW, "enable-cookie-banner", "false"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("cookie", "banner", "クッキー")),
    _task("sysmon-resources-disk-expanded-off", "sysmon",
          "Turn off resources disk expanded in the System Monitor preferences.",
          (f"gsettings set {_SYSM} resources-disk-expanded true",),
          ("gnome-system-monitor",),
          _gs(_SYSM, "resources-disk-expanded", "false"),
          "System Monitor", labels=("システムモニター",),
          toggle=("disk", "expanded", "ディスク")),
    _task("papers-continuous-off", "papers",
          "Turn off continuous in the Papers preferences.",
          (f"gsettings set {_PAPD} continuous true",),
          ("papers",),
          _gs(_PAPD, "continuous", "false"),
          "Papers", labels=("ドキュメント", "Papers"),
          toggle=("continuous", "連続")),
    _task("epiphany-switch-to-new-tab-on", "epiphany",
          "Turn on switch to new tab in the Web preferences.",
          (f"gsettings set {_EPIPW} switch-to-new-tab false",),
          ("epiphany", "about:blank"),
          _gs(_EPIPW, "switch-to-new-tab", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("switch", "new tab", "タブ")),
    _task("texteditor-spellcheck-off", "texteditor",
          "Turn off spellcheck in the Text Editor preferences.",
          (f"gsettings set {_EDIT} spellcheck true",),
          ("gnome-text-editor", f"{TESTDIR}/note-am.txt"),
          _gs(_EDIT, "spellcheck", "false"),
          "Text Editor", labels=("テキストエディター", "Text Editor"),
          toggle=("spellcheck", "spell", "スペル")),
    _task("sysmon-col-used-visible-off", "sysmon",
          "Turn off col used visible in the System Monitor preferences.",
          (f"gsettings set {_SYSMD} col-used-visible true",),
          ("gnome-system-monitor",),
          _gs(_SYSMD, "col-used-visible", "false"),
          "System Monitor", labels=("システムモニター",),
          toggle=("used", "使用")),
    _task("epiphany-autofill-data-off", "epiphany",
          "Turn off autofill data in the Web preferences.",
          (f"gsettings set {_EPIPW} autofill-data true",),
          ("epiphany", "about:blank"),
          _gs(_EPIPW, "autofill-data", "false"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("autofill", "自動入力")),
    _task("nautilus-use-tree-view-on", "nautilus",
          "Turn on use tree view in the Files preferences.",
          (f"gsettings set {_NAUTL} use-tree-view false",),
          ("nautilus", TESTDIR),
          _gs(_NAUTL, "use-tree-view", "true"),
          "Files", labels=("ファイル", "Files"),
          toggle=("tree", "view", "ツリー")),
]
GSETTINGS_KEYS = sorted({
    (_EPIPW, "enable-cookie-banner"),
    (_SYSM, "resources-disk-expanded"),
    (_PAPD, "continuous"),
    (_EPIPW, "switch-to-new-tab"),
    (_EDIT, "spellcheck"),
    (_SYSMD, "col-used-visible"),
    (_EPIPW, "autofill-data"),
    (_NAUTL, "use-tree-view"),
})
FILES = []
