"""Unknown-app set C definitions (frozen 2026-12-17).

Third unknown set, after post-B shape generalisation
(menu ranking, Ctrl+, preferences, welcome setup, focused
search candidate, duplicate resolution, wl-copy fix).
Apps/tasks chosen from dynabook .desktop inventory names +
gsettings schema/key names only; no AT-SPI tree / UI label /
screenshot of these apps was inspected before freezing
(Baobab/Showtime/Yelp/Boxes/Fonts/Orca/Impress never tuned;
Ptyxis is the terminal-shape retest with a new command).
English prompts, ja_JP UI, backend scoring, deterministic
reset, max 20 steps.  Freeze: SHA-256 in
eval/unknown_c_tasks.sha256.  Runner wiring only
(eval/run_unknown_c.py).
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-c")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "baobab": ("baobab", "ディスク使用量", "Disk Usage"),
    "showtime": ("showtime", "動画", "Video", "Showtime"),
    "yelp": ("yelp", "ヘルプ", "Help"),
    "boxes": ("gnome-boxes", "ボックス", "Boxes"),
    "fonts": ("gnome-font-viewer", "フォント", "Fonts"),
    "orca": ("orca", "スクリーンリーダー", "Screen Reader", "Orca"),
    "impress": ("soffice", "Impress", "プレゼンテーション"),
    "ptyxis": ("ptyxis", "ターミナル", "Terminal"),
}
TITLE_PATTERNS = {
    "baobab": ("ディスク使用量", "Disk Usage", "使用量"),
    "showtime": ("動画", "Video", "Showtime"),
    "yelp": ("ヘルプ", "Help"),
    "boxes": ("ボックス", "Boxes"),
    "fonts": ("フォント", "Fonts"),
    "orca": ("スクリーンリーダー", "Screen Reader", "Orca", "設定"),
    "impress": ("Impress", "プレゼンテーション", "無題"),
    "ptyxis": ("Ptyxis", "ターミナル", "Terminal", "ホーム"),
}
APP_PROCESSES = {
    "baobab": "baobab", "showtime": "showtime", "yelp": "yelp",
    "boxes": "gnome-boxes", "fonts": "gnome-font-viewer",
    "orca": "orca", "impress": "soffice", "ptyxis": "ptyxis",
}

def _contains(schema, key, *needles):
    def check(s):
        got = s.get("gsettings", {}).get((schema, key)) or ""
        return any(n in got for n in needles)
    return check

def _clip_contains(needle):
    return lambda s: needle in (s.get("files", {}).get("clipboard") or "")

def _task(name, app, prompt, reset, launch, check, target, labels=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

TASKS = [
    _task("baobab-treemap-chart", "baobab",
          "Show the treemap chart in Disk Usage Analyzer.",
          ("gsettings set org.gnome.baobab.ui active-chart 'rings'",),
          ("baobab",),
          _contains("org.gnome.baobab.ui", "active-chart", "treemap"),
          "ツリーマップ", labels=("Treemap", "グラフ", "チャート")),
    _task("showtime-looping-on", "showtime",
          "Turn on looping in the video player preferences.",
          ("gsettings set org.gnome.Showtime.State looping false",),
          ("showtime",),
          _gs("org.gnome.Showtime.State", "looping", "true"),
          "繰り返し", labels=("Loop", "ループ", "設定")),
    _task("yelp-show-cursor", "yelp",
          "Show the cursor in the Help preferences.",
          ("gsettings set org.gnome.yelp show-cursor false",),
          ("yelp",),
          _gs("org.gnome.yelp", "show-cursor", "true"),
          "カーソル", labels=("Cursor", "設定", "Preferences")),
    _task("boxes-list-view", "boxes",
          "Show virtual machines as a list in Boxes.",
          ("gsettings set org.gnome.boxes view 'icon-view'",),
          ("gnome-boxes",),
          _contains("org.gnome.boxes", "view", "list"),
          "一覧", labels=("List", "リスト", "表示")),
    _task("fonts-copy-dejavu", "fonts",
          "Search for the DejaVu font and copy its name to the clipboard.",
          ("printf '' | wl-copy",),
          ("gnome-font-viewer",),
          _clip_contains("DejaVu"),
          "DejaVu", labels=("検索", "Search", "コピー")),
    _task("orca-screen-reader-on", "orca",
          "Turn on the screen reader in the Orca preferences.",
          ("gsettings set org.gnome.desktop.a11y.applications screen-reader-enabled false",),
          ("orca",),
          _gs("org.gnome.desktop.a11y.applications",
              "screen-reader-enabled", "true"),
          "スクリーンリーダー", labels=("Screen Reader", "設定")),
    _task("impress-title-save", "impress",
          "Create a presentation with the title 'unknown-c' and "
          "save it as ~/aios-unknown-c/deck.odp",
          (f"mkdir -p {_Q} && rm -f {_Q}/deck.odp",),
          ("libreoffice", "--impress", "--norestore"),
          _file("deck.odp", contains="unknown-c"),
          "タイトル", labels=("Title", "保存", "Save")),
    _task("ptyxis-run-echo-c", "ptyxis",
          "In this terminal, run the command: "
          "echo unknown-c-ok > ~/aios-unknown-c/ptyxis-c.txt",
          (f"mkdir -p {_Q} && rm -f {_Q}/ptyxis-c.txt",),
          ("ptyxis",),
          _file("ptyxis-c.txt", contains="unknown-c-ok"),
          "ptyxis", labels=("Terminal", "ターミナル")),
]
GSETTINGS_KEYS = sorted({
    ("org.gnome.baobab.ui", "active-chart"),
    ("org.gnome.Showtime.State", "looping"),
    ("org.gnome.yelp", "show-cursor"),
    ("org.gnome.boxes", "view"),
    ("org.gnome.desktop.a11y.applications", "screen-reader-enabled"),
})
FILES = ["ptyxis-c.txt", "deck.odp"]
