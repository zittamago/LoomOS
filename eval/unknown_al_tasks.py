"""Unknown-app set AL definitions (frozen 2026-12-18).

Thirty-eighth unknown set, post-AK modal/readiness shapes on
fresh literals: 8 tasks across 3 desktop apps (Web x3,
System Monitor x3, Papers x2), chosen from .desktop names
and gsettings schema key names only (all prior unknown-set
keys excluded).  All 8 keys probe-verified present (type b)
on dynabook 2026-12-18.  Epiphany.web relocatable schema
path included.
Backend scoring (gsettings),
deterministic reset, max 20 steps.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-al")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "sysmon": ("gnome-system-monitor", "システムモニター",
               "System Monitor"),
    "epiphany": ("epiphany", "ウェブ", "Web", "Epiphany"),
    "papers": ("papers", "ドキュメントビューアー", "Papers",
               "Document Viewer"),
}
TITLE_PATTERNS = {
    "sysmon": ("システムモニター", "System Monitor"),
    "epiphany": ("ウェブ", "Web", "Epiphany", "about"),
    "papers": ("ドキュメント", "Papers", "Document"),
}
APP_PROCESSES = {
    "sysmon": "gnome-system-monitor",
    "epiphany": "epiphany",
    "papers": "papers",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_SYSM = "org.gnome.gnome-system-monitor"
_SYSMD = "org.gnome.gnome-system-monitor.disksview"
_EPIPW = "org.gnome.Epiphany.web:/org/gnome/epiphany/web/"
_PAPD = "org.gnome.Papers.Default"


TASKS = [
    _task("epiphany-spell-checking-off", "epiphany",
          "Turn off spell checking in the Web preferences.",
          (f"gsettings set {_EPIPW} enable-spell-checking true",),
          ("epiphany", "about:blank"),
          _gs(_EPIPW, "enable-spell-checking", "false"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("spell", "checking", "スペル")),
    _task("sysmon-resources-cpu-expanded-off", "sysmon",
          "Turn off resources cpu expanded in the System Monitor preferences.",
          (f"gsettings set {_SYSM} resources-cpu-expanded true",),
          ("gnome-system-monitor",),
          _gs(_SYSM, "resources-cpu-expanded", "false"),
          "System Monitor", labels=("システムモニター",),
          toggle=("cpu", "expanded", "リソース")),
    _task("papers-show-sidebar-off", "papers",
          "Turn off show sidebar in the Papers preferences.",
          (f"gsettings set {_PAPD} show-sidebar true",),
          ("papers",),
          _gs(_PAPD, "show-sidebar", "false"),
          "Papers", labels=("ドキュメント", "Papers"),
          toggle=("sidebar", "サイドバー")),
    _task("epiphany-mouse-gestures-on", "epiphany",
          "Turn on mouse gestures in the Web preferences.",
          (f"gsettings set {_EPIPW} enable-mouse-gestures false",),
          ("epiphany", "about:blank"),
          _gs(_EPIPW, "enable-mouse-gestures", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("mouse", "gestures", "ジェスチャー")),
    _task("sysmon-resources-mem-expanded-off", "sysmon",
          "Turn off resources mem expanded in the System Monitor preferences.",
          (f"gsettings set {_SYSM} resources-mem-expanded true",),
          ("gnome-system-monitor",),
          _gs(_SYSM, "resources-mem-expanded", "false"),
          "System Monitor", labels=("システムモニター",),
          toggle=("mem", "memory", "メモリ")),
    _task("papers-dual-page-on", "papers",
          "Turn on dual page in the Papers preferences.",
          (f"gsettings set {_PAPD} dual-page false",),
          ("papers",),
          _gs(_PAPD, "dual-page", "true"),
          "Papers", labels=("ドキュメント", "Papers"),
          toggle=("dual", "page", "見開き")),
    _task("sysmon-col-free-visible-off", "sysmon",
          "Turn off col free visible in the System Monitor preferences.",
          (f"gsettings set {_SYSMD} col-free-visible true",),
          ("gnome-system-monitor",),
          _gs(_SYSMD, "col-free-visible", "false"),
          "System Monitor", labels=("システムモニター",),
          toggle=("free", "空き")),
    _task("epiphany-developer-actions-on", "epiphany",
          "Turn on show developer actions in the Web preferences.",
          (f"gsettings set {_EPIPW} show-developer-actions false",),
          ("epiphany", "about:blank"),
          _gs(_EPIPW, "show-developer-actions", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("developer", "actions", "開発")),
]
GSETTINGS_KEYS = sorted({
    (_EPIPW, "enable-spell-checking"),
    (_SYSM, "resources-cpu-expanded"),
    (_PAPD, "show-sidebar"),
    (_EPIPW, "enable-mouse-gestures"),
    (_SYSM, "resources-mem-expanded"),
    (_PAPD, "dual-page"),
    (_SYSMD, "col-free-visible"),
    (_EPIPW, "show-developer-actions"),
})
FILES = []
