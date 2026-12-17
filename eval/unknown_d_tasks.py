"""Unknown-app set D definitions (frozen 2026-12-17).

Fourth unknown set, after post-C shape generalisation
(history @rev guard, x-zerosize clipboard, search-copy,
empty-snapshot wait, save-as dialog).  Apps chosen from
dynabook .desktop inventory names + gsettings schema/key
names only; no AT-SPI tree / UI label / screenshot of these
apps was inspected before freezing (Connections/Disks/
Rygel/Decibels/MediaWriter/Malcontent/Tour never tuned;
Ptyxis is the terminal-shape retest with a new command).
English prompts, ja_JP UI, backend scoring, deterministic
reset, max 20 steps.  Freeze: SHA-256 in
eval/unknown_d_tasks.sha256.  Runner wiring only
(eval/run_unknown_d.py).
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-d")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "connections": ("gnome-connections", "接続", "Connections"),
    "disks": ("gnome-disks", "ディスク", "Disks"),
    "rygel": ("rygel", "メディア共有", "Media Sharing", "Rygel"),
    "decibels": ("decibels", "オーディオ", "Audio", "Decibels"),
    "mediawriter": ("mediawriter", "メディアライター", "Media Writer", "Fedora"),
    "malcontent": ("malcontent", "ペアレンタル", "Parental", "Malcontent"),
    "tour": ("gnome-tour", "ツアー", "Tour", "ようこそ"),
    "ptyxis": ("ptyxis", "ターミナル", "Terminal"),
}
TITLE_PATTERNS = APP_PATTERNS
APP_PROCESSES = {
    "connections": "gnome-connections", "disks": "gnome-disks",
    "rygel": "rygel-preferences", "decibels": "org.gnome.Decibels",
    "mediawriter": "mediawriter", "malcontent": "malcontent-control",
    "tour": "gnome-tour", "ptyxis": "ptyxis",
}

def _contains(schema, key, *needles):
    def check(s):
        got = s.get("gsettings", {}).get((schema, key)) or ""
        return any(n in got for n in needles)
    return check

def _clip_contains(needle):
    return lambda s: needle in (s.get("files", {}).get("clipboard") or "")

def _config_contains(rel, *needles):
    def check(s):
        got = s.get("files", {}).get(rel) or ""
        return any(n in got for n in needles)
    return check

def _task(name, app, prompt, reset, launch, check, target, labels=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

TASKS = [
    _task("connections-first-run", "connections",
          "Finish the first-run setup in Connections.",
          ("gsettings set org.gnome.Connections first-run true",),
          ("gnome-connections",),
          _gs("org.gnome.Connections", "first-run", "false"),
          "ようこそ", labels=("Welcome", "完了", "Done", "始める")),
    _task("disks-image-folder", "disks",
          "Set the disk image folder to your Downloads folder "
          "in the Disks preferences.",
          ("gsettings set org.gnome.Disks image-dir-uri ''",),
          ("gnome-disks",),
          _contains("org.gnome.Disks", "image-dir-uri",
                    "ダウンロード", "Downloads"),
          "イメージ", labels=("Image", "設定", "Preferences")),
    _task("rygel-sharing-on", "rygel",
          "Turn on media sharing in the sharing preferences.",
          ("rm -f ~/.config/rygel.conf",),
          ("rygel-preferences",),
          _config_contains("rygel.conf", "enabled=true",
                           "enabled = true"),
          "共有", labels=("Sharing", "有効", "Enable")),
    _task("decibels-copy-name", "decibels",
          "Copy the name tone-d to the clipboard from the "
          "audio player.",
          (f"mkdir -p {_Q} && python3 -c \"import wave;"
           f"w=wave.open('{TESTDIR}/tone-d.wav','wb');"
           "w.setnchannels(1);w.setsampwidth(2);"
           "w.setframerate(8000);w.writeframes(b'\\\\x00\\\\x00'*800);"
           "w.close()\" && printf '' | wl-copy",),
          ("org.gnome.Decibels", f"{TESTDIR}/tone-d.wav"),
          _clip_contains("tone-d"),
          "tone-d", labels=("コピー", "Copy")),
    _task("mediawriter-workstation", "mediawriter",
          "Search for Fedora Workstation and copy its name "
          "to the clipboard in the media writer.",
          ("printf '' | wl-copy",),
          ("mediawriter",),
          _clip_contains("Workstation"),
          "Workstation", labels=("Fedora", "ワークステーション")),
    _task("malcontent-web-off", "malcontent",
          "Turn off printing in the parental controls "
          "preferences.",
          ("gsettings set org.gnome.desktop.lockdown "
           "disable-printing false",),
          ("malcontent-control",),
          _gs("org.gnome.desktop.lockdown",
              "disable-printing", "true"),
          "印刷", labels=("Printing", "プリンター", "設定")),
    _task("tour-finish", "tour",
          "Copy the welcome heading to the clipboard in "
          "the welcome tour.",
          ("printf '' | wl-copy",),
          ("gnome-tour",),
          _clip_contains("ようこそ"),
          "ようこそ", labels=("Welcome", "完了", "Done", "次へ")),
    _task("ptyxis-run-echo-d", "ptyxis",
          "In this terminal, run the command: "
          "echo unknown-d-ok > ~/aios-unknown-d/ptyxis-d.txt",
          (f"mkdir -p {_Q} && rm -f {_Q}/ptyxis-d.txt",),
          ("ptyxis",),
          _file("ptyxis-d.txt", contains="unknown-d-ok"),
          "ptyxis", labels=("Terminal", "ターミナル")),
]
GSETTINGS_KEYS = sorted({
    ("org.gnome.Connections", "first-run"),
    ("org.gnome.Disks", "image-dir-uri"),
    ("org.gnome.desktop.lockdown", "disable-printing"),
})
FILES = ["ptyxis-d.txt"]
