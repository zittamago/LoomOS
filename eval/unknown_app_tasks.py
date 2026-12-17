"""Unknown-app generalization test definitions (frozen 2026-12-17).

User request: test whether the system works on apps it was
never tuned for.  App selection came from the dynabook
/usr/share/applications inventory only (names, 2026-12-17);
backend keys came from `gsettings list-keys` schema names.
No AT-SPI tree, UI label, or screenshot of any of these apps
was inspected before freezing, and no rule was added or
changed for this test: first run is model + existing rules
exactly as Tier1/2/3 left them.  Prompts are English, UI is
ja_JP, matching the earlier tiers' condition.

8 tasks, 8 never-tuned apps, backend scoring only
(gsettings / clipboard / files / evolution calendar data),
deterministic reset per task.  Freeze: SHA-256 in
eval/unknown_app_tasks.sha256; do not edit definitions or
add rules before the first scored run is recorded in
UNKNOWN-APP.md.  Runner wiring (eval/run_unknown_app.py)
is allowed.  Fixes motivated by the result are
post-test work and need a NEW unknown set to re-measure.
"""
from __future__ import annotations

import os
import shlex

from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown")
_Q = shlex.quote(TESTDIR)

APP_PATTERNS = {
    "clocks": ("gnome-clocks", "時計", "Clocks"),
    "weather": ("gnome-weather", "天気", "Weather"),
    "papers": ("papers", "ドキュメントビューアー", "Papers"),
    "loupe": ("loupe", "画像ビューアー", "Loupe",
              "Image Viewer"),
    "characters": ("gnome-characters", "文字", "Characters"),
    "software": ("gnome-software", "ソフトウェア", "Software"),
    "calendar": ("gnome-calendar", "カレンダー", "Calendar"),
    "ptyxis": ("ptyxis", "ターミナル", "Terminal"),
}
TITLE_PATTERNS = {
    "clocks": ("時計", "Clocks"),
    "weather": ("天気", "Weather"),
    "papers": ("unknown.pdf", "Papers"),
    "loupe": ("unknown.png", "Loupe"),
    "characters": ("文字", "Characters"),
    "software": ("ソフトウェア", "Software"),
    "calendar": ("カレンダー", "Calendar"),
    "ptyxis": ("Ptyxis", "ターミナル", "Terminal", "ホーム"),
}
APP_PROCESSES = {
    "clocks": "gnome-clocks",
    "weather": "gnome-weather",
    "papers": "papers",
    "loupe": "loupe",
    "characters": "gnome-characters",
    "software": "gnome-software",
    "calendar": "gnome-calendar",
    "ptyxis": "ptyxis",
}

# Minimal one-page PDF (fixture only; content is irrelevant,
# Papers just needs a document open).
_PDF = (
    "%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
    "2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
    "3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]"
    ">>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n")
# 1x1 transparent PNG.
_PNG_B64 = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0l"
            "EQVR42mP8Xw8AAwMCAO+ip1sAAAAASUVORK5CYII=")

_EVENT_TITLE = "aios-unknown-event"
# Remove only calendar files containing our unique event
# title, only under the evolution calendar data dir.
_CAL_RESET = (
    "python3 -c \"import os; root=os.path.expanduser("
    "'~/.local/share/evolution/calendar');"
    "[os.remove(os.path.join(d,f)) for d,_,fs in os.walk(root)"
    " for f in fs if '" + _EVENT_TITLE + "' in open("
    "os.path.join(d,f),errors='ignore').read()]\" "
    "2>/dev/null || true")


def _contains(schema, key, *needles):
    def check(s):
        got = s.get("gsettings", {}).get((schema, key)) or ""
        return any(n in got for n in needles)
    return check


def _task(name, app, prompt, reset, launch, check, target,
          labels=(), notes=""):
    return Tier1Task(
        name, app, prompt, reset, launch, check, target,
        max_steps=20, notes=notes, target_labels=labels,
        app_patterns=APP_PATTERNS[app],
        title_patterns=TITLE_PATTERNS[app])


TASKS = [
    _task("clocks-add-tokyo-world-clock", "clocks",
          "Add Tokyo as a world clock.",
          ("gsettings set org.gnome.clocks world-clocks "
           "\"@aa{sv} []\"",),
          ("gnome-clocks",),
          _contains("org.gnome.clocks", "world-clocks",
                    "Tokyo", "東京"),
          "世界時計", labels=("World", "東京", "Tokyo")),
    _task("weather-add-osaka-location", "weather",
          "Add Osaka as a weather location.",
          ("gsettings set org.gnome.Weather locations "
           "\"@av []\"",),
          ("gnome-weather",),
          _contains("org.gnome.Weather", "locations",
                    "Osaka", "大阪"),
          "場所", labels=("Location", "大阪", "Osaka",
                          "追加", "Add")),
    _task("papers-night-mode-on", "papers",
          "Turn on night mode for reading this document.",
          ("gsettings set org.gnome.Papers night-mode false",
           f"mkdir -p {_Q} && printf %s {shlex.quote(_PDF)} "
           f"> {_Q}/unknown.pdf"),
          ("papers", f"{TESTDIR}/unknown.pdf"),
          _gs("org.gnome.Papers", "night-mode", "true"),
          "夜間", labels=("Night", "ナイト", "ダーク", "Dark")),
    _task("loupe-set-wallpaper", "loupe",
          "Set this image as the desktop wallpaper.",
          ("gsettings set org.gnome.desktop.background "
           "picture-uri 'file:///usr/share/backgrounds/f45/"
           "default/f45-01-day.jxl'",
           f"mkdir -p {_Q} && printf %s {_PNG_B64} | "
           f"base64 -d > {_Q}/unknown.png"),
          ("loupe", f"{TESTDIR}/unknown.png"),
          _contains("org.gnome.desktop.background",
                    "picture-uri", "unknown.png"),
          "壁紙", labels=("Wallpaper", "背景", "Background")),
    _task("characters-copy-star", "characters",
          "Copy the character ★ to the clipboard.",
          ("gsettings set org.gnome.Characters "
           "recent-characters \"@as []\"",
           "printf %s aios-sentinel | wl-copy "
           ">/dev/null 2>&1 || true"),
          ("gnome-characters",),
          lambda s: "★" in (s.get("files", {})
                             .get("clipboard") or "")
          or "★" in (s.get("gsettings", {}).get(
              ("org.gnome.Characters",
               "recent-characters")) or ""),
          "★", labels=("検索", "Search", "星")),
    _task("software-download-updates-off", "software",
          "Turn off automatic download of updates in "
          "the Software preferences.",
          ("gsettings set org.gnome.software "
           "download-updates true",),
          ("gnome-software",),
          _gs("org.gnome.software", "download-updates",
              "false"),
          "設定", labels=("Preferences", "自動", "更新",
                          "Updates", "ダウンロード")),
    _task("calendar-create-event", "calendar",
          f"Create a new calendar event titled "
          f"'{_EVENT_TITLE}'.",
          (_CAL_RESET,),
          ("gnome-calendar",),
          _file("calendar:event", contains=_EVENT_TITLE),
          "新しい予定",
          labels=("New Event", "予定", "イベント", "Add",
                  "追加"),
          notes="scored from evolution calendar data files"),
    _task("ptyxis-run-echo-command", "ptyxis",
          "In this terminal, run the command: "
          "echo unknown-ok > ~/aios-unknown/ptyxis.txt",
          (f"mkdir -p {_Q} && rm -f {_Q}/ptyxis.txt",),
          ("ptyxis",),
          _file("ptyxis.txt", contains="unknown-ok"),
          "ptyxis",
          labels=("Terminal", "ターミナル", "ホーム"),
          notes="probe label is weak (window title); "
                "scoring is the file"),
]

GSETTINGS_KEYS = sorted({
    ("org.gnome.clocks", "world-clocks"),
    ("org.gnome.Weather", "locations"),
    ("org.gnome.Papers", "night-mode"),
    ("org.gnome.desktop.background", "picture-uri"),
    ("org.gnome.desktop.background", "picture-uri-dark"),
    ("org.gnome.Characters", "recent-characters"),
    ("org.gnome.software", "download-updates"),
})
FILES = ["ptyxis.txt", "unknown.pdf", "unknown.png"]
