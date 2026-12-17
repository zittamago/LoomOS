"""Unknown-app set H definitions (frozen 2026-12-17).

Eighth unknown set: brand-new untouched surfaces only.
Chosen from dynabook .desktop inventory names + gsettings
schema/key names only; no UI/AT-SPI inspection before freeze,
no rule additions. Surfaces never tuned in sets A-G or
Tier1-3: Settings sound/search/privacy/multitasking/about
panels, Zenity list/question dialogs (entry was F/G),
GNOME Extensions app.

Two conditions on the SAME frozen definitions:
  no-pack   : model + existing rules (unknown score)
  with-pack : probe first (eval/probe_unknown_f.py generic
              probe walks gsettings, emits declarative
              packs), then run with AIOS_PACKS.
Pack value = with-pack minus no-pack. English prompts,
ja_JP UI, backend scoring, deterministic reset, max 20.
Freeze: SHA-256 in eval/unknown_h_tasks.sha256.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-h")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "sound": ("gnome-control-center", "設定", "Settings",
              "サウンド", "Sound"),
    "search": ("gnome-control-center", "設定", "Settings",
               "検索", "Search"),
    "privacy": ("gnome-control-center", "設定", "Settings",
                "プライバシー", "Privacy"),
    "multitasking": ("gnome-control-center", "設定",
                     "Settings", "マルチタスク",
                     "Multitasking"),
    "about": ("gnome-control-center", "設定", "Settings",
              "このシステムについて", "About"),
    "zenity": ("zenity", "選択", "Choice", "質問",
               "Question"),
    "extensions": ("gnome-extensions", "拡張機能",
                   "Extensions"),
}
TITLE_PATTERNS = APP_PATTERNS
APP_PROCESSES = {
    "sound": "gnome-control-center",
    "search": "gnome-control-center",
    "privacy": "gnome-control-center",
    "multitasking": "gnome-control-center",
    "about": "gnome-control-center",
    "zenity": "zenity",
    "extensions": "gnome-extensions",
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
    _task("sound-input-feedback-on", "sound",
          "Turn on input feedback sounds for sound in the "
          "sound settings.",
          ("gsettings set org.gnome.desktop.sound "
           "input-feedback-sounds false",),
          ("gnome-control-center", "sound"),
          _gs("org.gnome.desktop.sound",
              "input-feedback-sounds", "true"),
          "サウンド", labels=("Sound", "入力", "フィードバック")),
    _task("search-external-off", "search",
          "Turn off external search providers in the search "
          "settings.",
          ("gsettings set org.gnome.desktop.search-providers "
           "disable-external false",),
          ("gnome-control-center", "search"),
          _gs("org.gnome.desktop.search-providers",
              "disable-external", "true"),
          "検索", labels=("Search", "外部", "検索プロバイダー")),
    _task("privacy-screen-lock-off", "privacy",
          "Turn off automatic screen lock in the privacy "
          "settings.",
          ("gsettings set org.gnome.desktop.screensaver "
           "lock-enabled true",),
          ("gnome-control-center", "privacy"),
          _gs("org.gnome.desktop.screensaver",
              "lock-enabled", "false"),
          "プライバシー", labels=("Privacy", "画面ロック",
                                  "ロック")),
    _task("multitasking-edge-tiling-on", "multitasking",
          "Turn on edge tiling in the multitasking settings.",
          ("gsettings set org.gnome.mutter edge-tiling "
           "false",),
          ("gnome-control-center", "multitasking"),
          _gs("org.gnome.mutter", "edge-tiling", "true"),
          "マルチタスク", labels=("Multitasking", "タイル",
                                  "画面端")),
    _task("zenity-list-beta", "zenity",
          "Choose beta in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-list.txt",),
          ("sh", "-c",
           "zenity --list --column=Choice alpha beta gamma "
           f"> {TESTDIR}/zenity-list.txt"),
          _file("zenity-list.txt", contains="beta"),
          "beta", labels=("OK", "alpha", "gamma")),
    _task("zenity-question-yes", "zenity",
          "Press Yes in the question dialog.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-q.txt",),
          ("sh", "-c",
           "zenity --question --text=Continue?; "
           f"echo $? > {TESTDIR}/zenity-q.txt"),
          _file("zenity-q.txt", contains="0"),
          "はい", labels=("Yes", "いいえ", "No")),
    _task("extensions-copy-name", "extensions",
          "Copy the name Extensions to the clipboard in the "
          "extensions app.",
          ("printf '' | wl-copy",),
          ("gnome-extensions",),
          _clip_contains("Extensions", "拡張機能"),
          "拡張機能", labels=("Extensions",)),
    _task("about-copy-fedora", "about",
          "Copy the name Fedora to the clipboard in the "
          "about settings.",
          ("printf '' | wl-copy",),
          ("gnome-control-center", "about"),
          _clip_contains("Fedora"),
          "Fedora", labels=("About", "このシステムについて")),
]
GSETTINGS_KEYS = sorted({
    ("org.gnome.desktop.sound", "input-feedback-sounds"),
    ("org.gnome.desktop.search-providers",
     "disable-external"),
    ("org.gnome.desktop.screensaver", "lock-enabled"),
    ("org.gnome.mutter", "edge-tiling"),
})
FILES = ["zenity-list.txt", "zenity-q.txt"]
