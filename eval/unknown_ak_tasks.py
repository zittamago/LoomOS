"""Unknown-app set AK definitions (frozen 2026-12-18).

Thirty-seventh unknown set, post-AJ on fresh literals: 8 tasks
across 5 desktop apps (Text Editor, Software x2, System
Monitor x2, Terminal, Web x2), chosen from .desktop names and
gsettings schema key names only (all prior unknown-set keys
excluded).  All 8 keys probe-verified present (type b) on
dynabook 2026-12-18.  Epiphany.web relocatable schema
path included.
Backend scoring (gsettings),
deterministic reset, max 20 steps.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-ak")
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
    "texteditor": ("テキストエディター", "Text Editor", "note-ak"),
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
    _task("texteditor-discover-settings-off", "texteditor",
          "Turn off discover settings in the Text Editor preferences.",
          (f"mkdir -p {_Q} && printf 'ak\\n' > {_Q}/note-ak.txt",
           f"gsettings set {_EDIT} discover-settings true"),
          ("gnome-text-editor", f"{TESTDIR}/note-ak.txt"),
          _gs(_EDIT, "discover-settings", "false"),
          "Text Editor", labels=("テキストエディター",),
          toggle=("discover", "settings", "設定")),
    _task("software-show-upgrade-prerelease-on", "software",
          "Turn on show upgrade prerelease in the Software preferences.",
          (f"gsettings set {_SOFT} show-upgrade-prerelease false",),
          ("gnome-software",),
          _gs(_SOFT, "show-upgrade-prerelease", "true"),
          "Software", labels=("ソフトウェア", "Preferences"),
          toggle=("prerelease", "upgrade", "アップグレード")),
    _task("sysmon-network-total-in-bits-on", "sysmon",
          "Turn on network total in bits in the System Monitor preferences.",
          (f"gsettings set {_SYSM} network-total-in-bits false",),
          ("gnome-system-monitor",),
          _gs(_SYSM, "network-total-in-bits", "true"),
          "System Monitor", labels=("システムモニター",),
          toggle=("network", "bits", "ネットワーク")),
    _task("ptyxis-enable-a11y-off", "ptyxis",
          "Turn off enable a11y in the Terminal preferences.",
          (f"gsettings set {_PTYX} enable-a11y true",),
          ("ptyxis",),
          _gs(_PTYX, "enable-a11y", "false"),
          "Terminal", labels=("ターミナル", "Ptyxis"),
          toggle=("a11y", "accessibility", "アクセシビリティ")),
    _task("epiphany-always-show-full-url-on", "epiphany",
          "Turn on always show full url in the Web preferences.",
          (f"gsettings set {_EPIPW} always-show-full-url false",),
          ("epiphany", "about:blank"),
          _gs(_EPIPW, "always-show-full-url", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("full url", "url", "URL")),
    _task("software-enable-repos-dialog-off", "software",
          "Turn off enable repos dialog in the Software preferences.",
          (f"gsettings set {_SOFT} enable-repos-dialog true",),
          ("gnome-software",),
          _gs(_SOFT, "enable-repos-dialog", "false"),
          "Software", labels=("ソフトウェア", "Preferences"),
          toggle=("repos", "dialog", "リポジトリ")),
    _task("sysmon-show-all-fs-on", "sysmon",
          "Turn on show all fs in the System Monitor preferences.",
          (f"gsettings set {_SYSM} show-all-fs false",),
          ("gnome-system-monitor",),
          _gs(_SYSM, "show-all-fs", "true"),
          "System Monitor", labels=("システムモニター",),
          toggle=("all fs", "filesystem", "ファイルシステム")),
    _task("epiphany-ask-on-download-on", "epiphany",
          "Turn on ask on download in the Web preferences.",
          (f"gsettings set {_EPIPW} ask-on-download false",),
          ("epiphany", "about:blank"),
          _gs(_EPIPW, "ask-on-download", "true"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("download", "ask", "ダウンロード")),
]
GSETTINGS_KEYS = sorted({
    (_EDIT, "discover-settings"),
    (_SOFT, "show-upgrade-prerelease"),
    (_SYSM, "network-total-in-bits"),
    (_PTYX, "enable-a11y"),
    (_EPIPW, "always-show-full-url"),
    (_SOFT, "enable-repos-dialog"),
    (_SYSM, "show-all-fs"),
    (_EPIPW, "ask-on-download"),
})
FILES = []
