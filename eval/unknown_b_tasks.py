"""Unknown-app set B definitions (frozen 2026-12-17).

Second unknown set, after shape generalisation from set A
(0/8: generic menu-open, search-select, focusable keyboard
walk, terminal observation).  Apps/tasks chosen from dynabook
.desktop inventory names + gsettings schema/key names only;
no AT-SPI tree / UI label / screenshot of these apps was
inspected before freezing (Maps/Contacts/Logs/Snapshot/
Simple Scan/System Monitor never tuned; Ptyxis is the
terminal-shape retest with a new command).  English prompts,
ja_JP UI, backend scoring, deterministic reset, max 20 steps.
Freeze: SHA-256 in eval/unknown_b_tasks.sha256.  Runner
wiring only (eval/run_unknown_b.py).  Fixes motivated by the
result need a NEW unknown set to re-measure.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-b")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "maps": ("gnome-maps", "マップ", "Maps", "地図"),
    "contacts": ("gnome-contacts", "連絡先", "Contacts"),
    "logs": ("gnome-logs", "ログ", "Logs"),
    "snapshot": ("snapshot", "カメラ", "Snapshot", "Camera"),
    "scan": ("simple-scan", "スキャン", "Scan", "ドキュメントスキャナー"),
    "sysmon": ("gnome-system-monitor", "システムモニター", "System Monitor"),
    "ptyxis": ("ptyxis", "ターミナル", "Terminal"),
}
TITLE_PATTERNS = {
    "maps": ("マップ", "Maps", "地図"),
    "contacts": ("連絡先", "Contacts"),
    "logs": ("ログ", "Logs"),
    "snapshot": ("カメラ", "Snapshot", "Camera"),
    "scan": ("スキャン", "Scan"),
    "sysmon": ("システムモニター", "System Monitor"),
    "ptyxis": ("Ptyxis", "ターミナル", "Terminal", "ホーム"),
}
APP_PROCESSES = {
    "maps": "gnome-maps", "contacts": "gnome-contacts",
    "logs": "gnome-logs", "snapshot": "snapshot",
    "scan": "simple-scan", "sysmon": "gnome-system-monitor",
    "ptyxis": "ptyxis",
}

def _contains(schema, key, *needles):
    def check(s):
        got = s.get("gsettings", {}).get((schema, key)) or ""
        return any(n in got for n in needles)
    return check

def _task(name, app, prompt, reset, launch, check, target, labels=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

TASKS = [
    _task("maps-show-scale", "maps",
          "Show the map scale.",
          ("gsettings set org.gnome.Maps show-scale false",),
          ("gnome-maps",),
          _gs("org.gnome.Maps", "show-scale", "true"),
          "縮尺", labels=("Scale", "スケール")),
    _task("contacts-sort-surname", "contacts",
          "Sort contacts by surname.",
          ("gsettings set org.gnome.Contacts sort-on-surname false",),
          ("gnome-contacts",),
          _gs("org.gnome.Contacts", "sort-on-surname", "true"),
          "姓", labels=("Surname", "並び替え")),
    _task("logs-ignore-warnings", "logs",
          "Turn on ignore warnings in the Logs preferences.",
          ("gsettings set org.gnome.Logs ignore-warning false",),
          ("gnome-logs",),
          _gs("org.gnome.Logs", "ignore-warning", "true"),
          "警告", labels=("Warning", "設定", "Preferences")),
    _task("snapshot-composition-guidelines", "snapshot",
          "Turn on composition guidelines in the camera preferences.",
          ("gsettings set org.gnome.Snapshot show-composition-guidelines false",),
          ("snapshot",),
          _gs("org.gnome.Snapshot", "show-composition-guidelines", "true"),
          "ガイドライン", labels=("Guidelines", "構図", "設定")),
    _task("scan-post-processing-on", "scan",
          "Turn on post-processing in the scan preferences.",
          ("gsettings set org.gnome.SimpleScan postproc-enabled false",),
          ("simple-scan",),
          _gs("org.gnome.SimpleScan", "postproc-enabled", "true"),
          "後処理", labels=("Post", "設定", "Preferences")),
    _task("sysmon-show-dependencies", "sysmon",
          "Show process dependencies in the System Monitor preferences.",
          ("gsettings set org.gnome.gnome-system-monitor show-dependencies false",),
          ("gnome-system-monitor",),
          _gs("org.gnome.gnome-system-monitor", "show-dependencies", "true"),
          "依存", labels=("Dependencies", "設定", "Preferences")),
    _task("maps-search-kyoto", "maps",
          "Search for Kyoto on the map and select it.",
          ("gsettings reset org.gnome.Maps last-viewed-location",),
          ("gnome-maps",),
          _contains("org.gnome.Maps", "last-viewed-location",
                    "Kyoto", "京都"),
          "京都", labels=("Kyoto", "検索", "Search")),
    _task("ptyxis-run-echo-b", "ptyxis",
          "In this terminal, run the command: "
          "echo unknown-b-ok > ~/aios-unknown-b/ptyxis-b.txt",
          (f"mkdir -p {_Q} && rm -f {_Q}/ptyxis-b.txt",),
          ("ptyxis",),
          _file("ptyxis-b.txt", contains="unknown-b-ok"),
          "ptyxis", labels=("Terminal", "ターミナル")),
]
GSETTINGS_KEYS = sorted({
    ("org.gnome.Maps", "show-scale"),
    ("org.gnome.Maps", "last-viewed-location"),
    ("org.gnome.Contacts", "sort-on-surname"),
    ("org.gnome.Logs", "ignore-warning"),
    ("org.gnome.Snapshot", "show-composition-guidelines"),
    ("org.gnome.SimpleScan", "postproc-enabled"),
    ("org.gnome.gnome-system-monitor", "show-dependencies"),
})
FILES = ["ptyxis-b.txt"]
