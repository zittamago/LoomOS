"""Unknown-app set F definitions (frozen 2026-12-17).

Sixth unknown set, after post-E shape generalisation
(toggle-noun visible switch, copy-visible lexicon labels,
menu-item loop guard) and setup-pack consumption
(match_rule packs=, AIOS_PACKS).  Apps/surfaces chosen from
dynabook .desktop inventory names + gsettings schema/key
names only; no AT-SPI tree / UI label / screenshot of these
surfaces was inspected before freezing (Wellbeing/System/
Users settings panels, Zenity, gcm-picker, gcr-viewer,
btop never tuned).  Remaining unknown GUI surface is thin.

Two conditions on the SAME frozen definitions:
  no-pack   : model + existing rules (unknown score)
  with-pack : probe first (eval/probe_unknown_f.py walks
              gsettings + AT-SPI on the machine, emits
              declarative packs), then run with AIOS_PACKS.
Pack value = with-pack minus no-pack.  English prompts,
ja_JP UI, backend scoring, deterministic reset, max 20.
Freeze: SHA-256 in eval/unknown_f_tasks.sha256.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-f")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "wellbeing": ("gnome-control-center", "設定", "Settings",
                  "ウェルビーイング", "Wellbeing"),
    "system": ("gnome-control-center", "設定", "Settings",
               "システム", "System"),
    "users": ("gnome-control-center", "設定", "Settings",
              "ユーザー", "Users"),
    "zenity": ("zenity", "入力", "Entry"),
    "gcmpicker": ("gcm-picker", "カラー", "Color", "色"),
    "gcrviewer": ("gcr-viewer", "証明書", "Certificate"),
    "btop": ("ptyxis", "ターミナル", "Terminal", "btop"),
}
TITLE_PATTERNS = APP_PATTERNS
APP_PROCESSES = {
    "wellbeing": "gnome-control-center",
    "system": "gnome-control-center",
    "users": "gnome-control-center",
    "zenity": "zenity", "gcmpicker": "gcm-picker",
    "gcrviewer": "gcr-viewer", "btop": "ptyxis",
}
_EYES = "org.gnome.desktop.break-reminders.eyesight"
_MOVE = "org.gnome.desktop.break-reminders.movement"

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
    _task("wellbeing-eyesight-notify-on", "wellbeing",
          "Turn on notify for eye break reminders in the "
          "wellbeing settings.",
          (f"gsettings set {_EYES} notify false",),
          ("gnome-control-center", "wellbeing"),
          _gs(_EYES, "notify", "true"),
          "休憩", labels=("Notify", "通知", "目")),
    _task("wellbeing-movement-fade-screen-off", "wellbeing",
          "Turn off fade screen for movement break reminders "
          "in the wellbeing settings.",
          (f"gsettings set {_MOVE} fade-screen true",),
          ("gnome-control-center", "wellbeing"),
          _gs(_MOVE, "fade-screen", "false"),
          "休憩", labels=("Fade", "画面", "動き")),
    _task("system-always-show-log-out-on", "system",
          "Turn on always show log out in the system "
          "settings.",
          ("gsettings set org.gnome.shell "
           "always-show-log-out false",),
          ("gnome-control-center", "system"),
          _gs("org.gnome.shell", "always-show-log-out",
              "true"),
          "ログアウト", labels=("Log Out", "ログアウト")),
    _task("zenity-entry-unknown-f", "zenity",
          "Type 'unknown-f' in the entry field and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-f.txt",),
          ("sh", "-c",
           f"zenity --entry --text=Name > {TESTDIR}/zenity-f.txt"),
          _file("zenity-f.txt", contains="unknown-f"),
          "Name", labels=("OK", "入力")),
    _task("gcmpicker-copy-color", "gcmpicker",
          "Copy the color name to the clipboard in the color "
          "picker.",
          ("printf '' | wl-copy",),
          ("gcm-picker",),
          _clip_contains("#", "色", "Color", "color"),
          "色", labels=("Color", "カラー")),
    _task("gcrviewer-copy-cert", "gcrviewer",
          "Copy the certificate name unknown-f-cert to the "
          "clipboard in the certificate viewer.",
          (f"mkdir -p {_Q} && openssl req -x509 -newkey rsa:2048 "
           f"-keyout {_Q}/k.pem -out {_Q}/unknown-f-cert.pem "
           "-days 1 -nodes -subj /CN=unknown-f-cert "
           "2>/dev/null && printf '' | wl-copy",),
          ("gcr-viewer", f"{TESTDIR}/unknown-f-cert.pem"),
          _clip_contains("unknown-f-cert"),
          "unknown-f-cert", labels=("証明書", "Certificate")),
    _task("btop-copy-cpu", "btop",
          "Copy the name CPU to the clipboard from this "
          "terminal monitor.",
          ("printf '' | wl-copy",),
          ("ptyxis", "-e", "btop"),
          _clip_contains("CPU", "cpu"),
          "CPU", labels=("CPU", "mem")),
    _task("users-copy-username", "users",
          "Copy the name akua to the clipboard in the users "
          "settings.",
          ("printf '' | wl-copy",),
          ("gnome-control-center", "system", "users"),
          _clip_contains("akua"),
          "akua", labels=("ユーザー", "Users")),
]
GSETTINGS_KEYS = sorted({
    (_EYES, "notify"), (_MOVE, "fade-screen"),
    ("org.gnome.shell", "always-show-log-out"),
})
FILES = ["zenity-f.txt"]
