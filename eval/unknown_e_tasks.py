"""Unknown-app set E definitions (frozen 2026-12-17).

Fifth unknown set, after post-D shape generalisation
(terminal ctrl+shift+v paste, targetless rev rebind,
clipboard-set copy-visible-label, label-after-control
adoption) and the D 7B-operator rerun (1/8 nominal, same
as 3B -- policy failures are not model size).  Apps chosen
from dynabook .desktop inventory names + gsettings
schema/key names only; no AT-SPI tree / UI label /
screenshot of these apps was inspected before freezing
(IBus Preferences / Color Profile Viewer / Tecla /
LibreOffice StartCenter / Disk Image Writer / Emoji Choice
never tuned; Ptyxis is the terminal-shape retest with a
new command).  Remaining unknown GUI surface on this
machine is thin -- that is part of the finding.  English
prompts, ja_JP UI, backend scoring, deterministic reset,
max 20 steps.  Freeze: SHA-256 in
eval/unknown_e_tasks.sha256.  Runner wiring only
(eval/run_unknown_e.py).
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-e")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "ibus": ("ibus-setup", "IBus", "入力メソッド"),
    "colorprofile": ("gcm-viewer", "カラープロファイル",
                     "Color Profile"),
    "tecla": ("tecla", "Tecla", "キーボード"),
    "startcenter": ("soffice", "LibreOffice"),
    "diskimage": ("gnome-disks", "ディスク", "Disks",
                  "Disk Image"),
    "emoji": ("ibus", "絵文字", "Emoji"),
    "ptyxis": ("ptyxis", "ターミナル", "Terminal"),
}
TITLE_PATTERNS = APP_PATTERNS
APP_PROCESSES = {
    "ibus": "ibus-setup", "colorprofile": "gcm-viewer",
    "tecla": "tecla", "startcenter": "soffice.bin",
    "diskimage": "gnome-disks", "emoji": "ibus-ui-gtk3",
    "ptyxis": "ptyxis",
}

def _clip_contains(*needles):
    return lambda s: any(
        n in (s.get("files", {}).get("clipboard") or "")
        for n in needles)

def _task(name, app, prompt, reset, launch, check, target,
          labels=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

TASKS = [
    _task("ibus-show-im-name-on", "ibus",
          "Turn on showing the input method name in the "
          "IBus preferences.",
          ("gsettings set org.freedesktop.ibus.panel "
           "show-im-name false",),
          ("ibus-setup",),
          _gs("org.freedesktop.ibus.panel", "show-im-name",
              "true"),
          "入力メソッド", labels=("Input Method", "名前",
                                  "表示")),
    _task("ibus-systray-icon-off", "ibus",
          "Turn off the system tray icon in the IBus "
          "preferences.",
          ("gsettings set org.freedesktop.ibus.panel "
           "show-icon-on-systray true",),
          ("ibus-setup",),
          _gs("org.freedesktop.ibus.panel",
              "show-icon-on-systray", "false"),
          "トレイ", labels=("Tray", "アイコン", "Icon")),
    _task("colorprofile-copy-name", "colorprofile",
          "Copy the color profile name to the clipboard in "
          "the color profile viewer.",
          ("printf '' | wl-copy",),
          ("gcm-viewer",),
          _clip_contains("sRGB", "カラー", "Color", "profile",
                         "プロファイル"),
          "プロファイル", labels=("Profile", "sRGB")),
    _task("tecla-copy-layout", "tecla",
          "Copy the keyboard layout name to the clipboard "
          "in the keyboard layout viewer.",
          ("printf '' | wl-copy",),
          ("tecla",),
          _clip_contains("日本語", "Japanese", "レイアウト",
                         "layout", "キーボード"),
          "レイアウト", labels=("Layout", "日本語")),
    _task("startcenter-copy-writer", "startcenter",
          "Copy the name Writer to the clipboard in the "
          "LibreOffice start center.",
          ("printf '' | wl-copy",),
          ("libreoffice",),
          _clip_contains("Writer"),
          "Writer", labels=("文書", "Writer")),
    _task("diskimage-copy-name", "diskimage",
          "Copy the disk image name image-e to the "
          "clipboard in the disk image writer.",
          (f"mkdir -p {_Q} && dd if=/dev/zero "
           f"of={_Q}/image-e.iso bs=1024 count=64 2>/dev/null"
           " && printf '' | wl-copy",),
          ("gnome-disks", "--restore-disk-image",
           f"{TESTDIR}/image-e.iso"),
          _clip_contains("image-e"),
          "image-e", labels=("イメージ", "Image")),
    _task("emoji-copy-star", "emoji",
          "Copy the character ★ to the clipboard from "
          "the emoji chooser.",
          ("printf '' | wl-copy",),
          ("ibus", "emoji"),
          _clip_contains("★"),
          "★", labels=("絵文字", "Emoji")),
    _task("ptyxis-run-echo-e", "ptyxis",
          "In this terminal, run the command: "
          "echo unknown-e-ok > ~/aios-unknown-e/ptyxis-e.txt",
          (f"mkdir -p {_Q} && rm -f {_Q}/ptyxis-e.txt",),
          ("ptyxis",),
          _file("ptyxis-e.txt", contains="unknown-e-ok"),
          "ptyxis", labels=("Terminal", "ターミナル")),
]
GSETTINGS_KEYS = sorted({
    ("org.freedesktop.ibus.panel", "show-im-name"),
    ("org.freedesktop.ibus.panel", "show-icon-on-systray"),
})
FILES = ["ptyxis-e.txt"]
