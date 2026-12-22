"""Unknown-app set AD definitions (frozen 2026-12-18).

Thirtieth unknown set, post-AC prefs-dialog interior shapes
(page/subpage exploration + below-fold scroll) on fresh
literals: 8 tasks across 8 desktop apps (Maps, Text Editor,
Files, Software, System Monitor, Papers, Ptyxis, Clocks),
chosen from .desktop names and `gsettings list-keys` key
names only; no UI label of these preference surfaces was
inspected before freezing (AB/AC keys/labels excluded).
All 8 keys probe-verified present (type b) on dynabook
2026-12-18.  Backend scoring (gsettings), deterministic
reset, max 20 steps.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-ad")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "maps": ("gnome-maps", "地図", "Maps"),
    "texteditor": ("gnome-text-editor", "テキストエディター",
                   "Text Editor"),
    "nautilus": ("nautilus", "ファイル", "Files"),
    "software": ("gnome-software", "ソフトウェア", "Software"),
    "sysmon": ("gnome-system-monitor", "システムモニター",
               "System Monitor"),
    "papers": ("papers", "ドキュメントビューアー", "Papers",
               "Document Viewer"),
    "ptyxis": ("ptyxis", "ターミナル", "Terminal"),
    "clocks": ("gnome-clocks", "時計", "Clocks"),
}
TITLE_PATTERNS = {
    "maps": ("地図", "Maps"),
    "texteditor": ("テキストエディター", "Text Editor", "note-ad"),
    "nautilus": ("ファイル", "Files", "aios-unknown-ad"),
    "software": ("ソフトウェア", "Software"),
    "sysmon": ("システムモニター", "System Monitor"),
    "papers": ("ドキュメント", "Papers", "Document"),
    "ptyxis": ("Ptyxis", "ターミナル", "Terminal", "ホーム"),
    "clocks": ("時計", "Clocks"),
}
APP_PROCESSES = {
    "maps": "gnome-maps",
    "texteditor": "gnome-text-editor",
    "nautilus": "nautilus",
    "software": "gnome-software",
    "sysmon": "gnome-system-monitor",
    "papers": "papers",
    "ptyxis": "ptyxis",
    "clocks": "gnome-clocks",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_MAPS = "org.gnome.Maps"
_EDIT = "org.gnome.TextEditor"
_NAUT = "org.gnome.nautilus.preferences"
_SOFT = "org.gnome.software"
_SYSM = "org.gnome.gnome-system-monitor"
_PAPE = "org.gnome.Papers"
_PTYX = "org.gnome.Ptyxis"
_CLOC = "org.gnome.clocks"

TASKS = [
    _task("maps-show-scale-on", "maps",
          "Turn on show scale in the Maps preferences.",
          (f"gsettings set {_MAPS} show-scale false",),
          ("gnome-maps",),
          _gs(_MAPS, "show-scale", "true"),
          "Maps", labels=("地図", "Maps"),
          toggle=("scale", "縮尺")),
    _task("texteditor-highlight-current-line-on", "texteditor",
          "Turn on highlight current line in the Text Editor "
          "preferences.",
          (f"mkdir -p {_Q} && printf 'ad\\n' > {_Q}/note-ad.txt",
           f"gsettings set {_EDIT} highlight-current-line false"),
          ("gnome-text-editor", f"{TESTDIR}/note-ad.txt"),
          _gs(_EDIT, "highlight-current-line", "true"),
          "Text Editor", labels=("テキストエディター",),
          toggle=("highlight", "ハイライト")),
    _task("nautilus-location-entry-on", "nautilus",
          "Turn on always use location entry in the Files "
          "preferences.",
          (f"mkdir -p {_Q}",
           f"gsettings set {_NAUT} always-use-location-entry false"),
          ("nautilus", TESTDIR),
          _gs(_NAUT, "always-use-location-entry", "true"),
          "Files", labels=("ファイル",),
          toggle=("location", "場所")),
    _task("software-show-ratings-on", "software",
          "Turn on show ratings in the Software preferences.",
          (f"gsettings set {_SOFT} show-ratings false",),
          ("gnome-software",),
          _gs(_SOFT, "show-ratings", "true"),
          "Software", labels=("ソフトウェア", "Preferences"),
          toggle=("ratings", "評価")),
    _task("sysmon-show-dependencies-on", "sysmon",
          "Turn on show dependencies in the System Monitor "
          "preferences.",
          (f"gsettings set {_SYSM} show-dependencies false",),
          ("gnome-system-monitor",),
          _gs(_SYSM, "show-dependencies", "true"),
          "System Monitor", labels=("システムモニター",),
          toggle=("dependencies", "依存関係")),
    _task("papers-links-zoom-on", "papers",
          "Turn on allow links to change zoom in the Document "
          "Viewer preferences.",
          (f"gsettings set {_PAPE} allow-links-change-zoom false",),
          ("papers",),
          _gs(_PAPE, "allow-links-change-zoom", "true"),
          "Papers", labels=("ドキュメント", "Papers"),
          toggle=("zoom", "ズーム")),
    _task("ptyxis-restore-session-off", "ptyxis",
          "Turn off restore session in the Terminal "
          "preferences.",
          (f"gsettings set {_PTYX} restore-session true",),
          ("ptyxis",),
          _gs(_PTYX, "restore-session", "false"),
          "Terminal", labels=("ターミナル", "Ptyxis"),
          toggle=("restore session", "復元")),
    _task("clocks-geolocation-off", "clocks",
          "Turn off geolocation in the Clocks preferences.",
          (f"gsettings set {_CLOC} geolocation true",),
          ("gnome-clocks",),
          _gs(_CLOC, "geolocation", "false"),
          "Clocks", labels=("時計", "Clocks"),
          toggle=("geolocation", "位置情報")),
]
GSETTINGS_KEYS = sorted({
    (_MAPS, "show-scale"),
    (_EDIT, "highlight-current-line"),
    (_NAUT, "always-use-location-entry"),
    (_SOFT, "show-ratings"),
    (_SYSM, "show-dependencies"),
    (_PAPE, "allow-links-change-zoom"),
    (_PTYX, "restore-session"),
    (_CLOC, "geolocation"),
})
FILES = []
