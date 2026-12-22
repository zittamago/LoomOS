"""Unknown-app set AC definitions (frozen 2026-12-18).

Twenty-ninth unknown set, post-AB preferences-arrival shapes
on fresh literals: 8 tasks across 8 desktop apps (Calculator,
Text Editor, Files, Software, System Monitor, Papers, Loupe,
Ptyxis), chosen from .desktop names and `gsettings list-keys`
key names only; no UI label of these preference surfaces was
inspected before freezing (AB trajectory labels were read for
the arrival diagnosis, so AB keys/labels are excluded here).
All 8 keys probe-verified present (type b) on dynabook
2026-12-18.  Backend scoring (gsettings), deterministic
reset, max 20 steps.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-ac")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "calculator": ("gnome-calculator", "電卓", "Calculator"),
    "texteditor": ("gnome-text-editor", "テキストエディター",
                   "Text Editor"),
    "nautilus": ("nautilus", "ファイル", "Files"),
    "software": ("gnome-software", "ソフトウェア", "Software"),
    "sysmon": ("gnome-system-monitor", "システムモニター",
               "System Monitor"),
    "papers": ("papers", "ドキュメントビューアー", "Papers",
               "Document Viewer"),
    "loupe": ("loupe", "画像ビューアー", "Loupe",
              "Image Viewer"),
    "ptyxis": ("ptyxis", "ターミナル", "Terminal"),
}
TITLE_PATTERNS = {
    "calculator": ("電卓", "Calculator"),
    "texteditor": ("テキストエディター", "Text Editor", "note-ac"),
    "nautilus": ("ファイル", "Files", "aios-unknown-ac"),
    "software": ("ソフトウェア", "Software"),
    "sysmon": ("システムモニター", "System Monitor"),
    "papers": ("ドキュメント", "Papers", "Document"),
    "loupe": ("画像", "Loupe", "Image"),
    "ptyxis": ("Ptyxis", "ターミナル", "Terminal", "ホーム"),
}
APP_PROCESSES = {
    "calculator": "gnome-calculator",
    "texteditor": "gnome-text-editor",
    "nautilus": "nautilus",
    "software": "gnome-software",
    "sysmon": "gnome-system-monitor",
    "papers": "papers",
    "loupe": "loupe",
    "ptyxis": "ptyxis",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_CALC = "org.gnome.calculator"
_EDIT = "org.gnome.TextEditor"
_NAUT = "org.gnome.nautilus.preferences"
_SOFT = "org.gnome.software"
_SYSM = "org.gnome.gnome-system-monitor"
_PAPE = "org.gnome.Papers"
_LOUP = "org.gnome.Loupe"
_PTYX = "org.gnome.Ptyxis"

TASKS = [
    _task("calculator-show-zeroes-on", "calculator",
          "Turn on show zeroes in the Calculator preferences.",
          (f"gsettings set {_CALC} show-zeroes false",),
          ("gnome-calculator",),
          _gs(_CALC, "show-zeroes", "true"),
          "Calculator", labels=("電卓", "Preferences"),
          toggle=("zeroes", "ゼロ")),
    _task("texteditor-snippets-on", "texteditor",
          "Turn on snippets in the Text Editor preferences.",
          (f"mkdir -p {_Q} && printf 'ac\\n' > {_Q}/note-ac.txt",
           f"gsettings set {_EDIT} enable-snippets false"),
          ("gnome-text-editor", f"{TESTDIR}/note-ac.txt"),
          _gs(_EDIT, "enable-snippets", "true"),
          "Text Editor", labels=("テキストエディター",),
          toggle=("snippets", "スニペット")),
    _task("nautilus-create-link-on", "nautilus",
          "Turn on show create link in the Files preferences.",
          (f"mkdir -p {_Q}",
           f"gsettings set {_NAUT} show-create-link false"),
          ("nautilus", TESTDIR),
          _gs(_NAUT, "show-create-link", "true"),
          "Files", labels=("ファイル",),
          toggle=("create link", "リンク")),
    _task("software-only-free-apps-on", "software",
          "Turn on show only free apps in the Software "
          "preferences.",
          (f"gsettings set {_SOFT} show-only-free-apps false",),
          ("gnome-software",),
          _gs(_SOFT, "show-only-free-apps", "true"),
          "Software", labels=("ソフトウェア", "Preferences"),
          toggle=("free", "フリー")),
    _task("sysmon-solaris-mode-off", "sysmon",
          "Turn off solaris mode in the System Monitor "
          "preferences.",
          (f"gsettings set {_SYSM} solaris-mode true",),
          ("gnome-system-monitor",),
          _gs(_SYSM, "solaris-mode", "false"),
          "System Monitor", labels=("システムモニター",),
          toggle=("solaris", "Solaris")),
    _task("papers-night-mode-on", "papers",
          "Turn on night mode in the Document Viewer "
          "preferences.",
          (f"gsettings set {_PAPE} night-mode false",),
          ("papers",),
          _gs(_PAPE, "night-mode", "true"),
          "Papers", labels=("ドキュメント", "Papers"),
          toggle=("night mode", "夜間モード")),
    _task("loupe-show-properties-on", "loupe",
          "Turn on show properties in the Image Viewer "
          "preferences.",
          (f"gsettings set {_LOUP} show-properties false",),
          ("loupe",),
          _gs(_LOUP, "show-properties", "true"),
          "Loupe", labels=("画像", "Loupe"),
          toggle=("properties", "プロパティ")),
    _task("ptyxis-visual-bell-off", "ptyxis",
          "Turn off the visual bell in the Terminal "
          "preferences.",
          (f"gsettings set {_PTYX} visual-bell true",),
          ("ptyxis",),
          _gs(_PTYX, "visual-bell", "false"),
          "Terminal", labels=("ターミナル", "Ptyxis"),
          toggle=("visual bell", "視覚ベル")),
]
GSETTINGS_KEYS = sorted({
    (_CALC, "show-zeroes"),
    (_EDIT, "enable-snippets"),
    (_NAUT, "show-create-link"),
    (_SOFT, "show-only-free-apps"),
    (_SYSM, "solaris-mode"),
    (_PAPE, "night-mode"),
    (_LOUP, "show-properties"),
    (_PTYX, "visual-bell"),
})
FILES = []
