"""Unknown-app set AN definitions (frozen 2026-12-18).

Fortieth unknown set, post-AM on fresh literals: 8 tasks
across 5 desktop apps (Web x3, System Monitor x2, Papers,
Files, Software), chosen from .desktop names and gsettings
schema key names only (all prior unknown-set keys excluded).
All 8 keys probe-verified present (type b) on dynabook
2026-12-18.  Epiphany.web relocatable schema path included.
Backend scoring (gsettings),
deterministic reset, max 20 steps.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-an")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "epiphany": ("epiphany", "ウェブ", "Web", "Epiphany"),
    "sysmon": ("gnome-system-monitor", "システムモニター",
               "System Monitor"),
    "papers": ("papers", "ドキュメントビューアー", "Papers",
               "Document Viewer"),
    "nautilus": ("nautilus", "ファイル", "Files"),
    "software": ("gnome-software", "ソフトウェア", "Software"),
}
TITLE_PATTERNS = {
    "epiphany": ("ウェブ", "Web", "Epiphany", "about"),
    "sysmon": ("システムモニター", "System Monitor"),
    "papers": ("ドキュメント", "Papers", "Document"),
    "nautilus": ("ファイル", "Files", "aios-unknown-an"),
    "software": ("ソフトウェア", "Software"),
}
APP_PROCESSES = {
    "epiphany": "epiphany",
    "sysmon": "gnome-system-monitor",
    "papers": "papers",
    "nautilus": "nautilus",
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
_SYSM = "org.gnome.gnome-system-monitor"
_SYSMD = "org.gnome.gnome-system-monitor.disksview"
_PAPD = "org.gnome.Papers.Default"
_NAUTP = "org.gnome.nautilus.preferences"
_SOFT = "org.gnome.software"

TASKS = [
    _task("epiphany-ask-for-default-on", "epiphany",
          "Turn on ask for default in the Web preferences.",
          (f"gsettings set {_EPIP} ask-for-default false",),
          ("epiphany", "about:blank"),
          _gs(_EPIP, "ask-for-default", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("default", "既定", "デフォルト")),
    _task("sysmon-resources-net-expanded-off", "sysmon",
          "Turn off resources net expanded in the System Monitor preferences.",
          (f"gsettings set {_SYSM} resources-net-expanded true",),
          ("gnome-system-monitor",),
          _gs(_SYSM, "resources-net-expanded", "false"),
          "System Monitor", labels=("システムモニター",),
          toggle=("net", "network", "ネットワーク")),
    _task("papers-dual-page-odd-left-on", "papers",
          "Turn on dual page odd left in the Papers preferences.",
          (f"gsettings set {_PAPD} dual-page-odd-left false",),
          ("papers",),
          _gs(_PAPD, "dual-page-odd-left", "true"),
          "Papers", labels=("ドキュメント", "Papers"),
          toggle=("dual", "odd", "left", "左")),
    _task("epiphany-enable-itp-off", "epiphany",
          "Turn off enable itp in the Web preferences.",
          (f"gsettings set {_EPIPW} enable-itp true",),
          ("epiphany", "about:blank"),
          _gs(_EPIPW, "enable-itp", "false"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("itp", "tracking", "トラッキング")),
    _task("nautilus-open-folder-on-dnd-hover-off", "nautilus",
          "Turn off open folder on dnd hover in the Files preferences.",
          (f"gsettings set {_NAUTP} open-folder-on-dnd-hover true",),
          ("nautilus", TESTDIR),
          _gs(_NAUTP, "open-folder-on-dnd-hover", "false"),
          "Files", labels=("ファイル", "Files"),
          toggle=("folder", "hover", "フォルダー")),
    _task("sysmon-col-total-visible-off", "sysmon",
          "Turn off col total visible in the System Monitor preferences.",
          (f"gsettings set {_SYSMD} col-total-visible true",),
          ("gnome-system-monitor",),
          _gs(_SYSMD, "col-total-visible", "false"),
          "System Monitor", labels=("システムモニター",),
          toggle=("total", "合計")),
    _task("epiphany-start-in-incognito-mode-on", "epiphany",
          "Turn on start in incognito mode in the Web preferences.",
          (f"gsettings set {_EPIP} start-in-incognito-mode false",),
          ("epiphany", "about:blank"),
          _gs(_EPIP, "start-in-incognito-mode", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("incognito", "private", "プライベート")),
    _task("software-filter-default-branch-off", "software",
          "Turn off filter default branch in the Software preferences.",
          (f"gsettings set {_SOFT} filter-default-branch true",),
          ("gnome-software",),
          _gs(_SOFT, "filter-default-branch", "false"),
          "Software", labels=("ソフトウェア", "Software"),
          toggle=("filter", "branch", "フィルター")),
]
GSETTINGS_KEYS = sorted({
    (_EPIP, "ask-for-default"),
    (_SYSM, "resources-net-expanded"),
    (_PAPD, "dual-page-odd-left"),
    (_EPIPW, "enable-itp"),
    (_NAUTP, "open-folder-on-dnd-hover"),
    (_SYSMD, "col-total-visible"),
    (_EPIP, "start-in-incognito-mode"),
    (_SOFT, "filter-default-branch"),
})
FILES = []
