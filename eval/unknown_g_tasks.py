"""Unknown-app set G definitions (frozen 2026-12-17).

Seventh unknown set, after post-F shape generalisation
(dialog-entry single-txt+OK, picker/viewer copy from txt
value + named-token needles, terminal-monitor copy).
Same surfaces as F with new literals/keys -- this measures
the post-F shapes, it is NOT a fresh unknown-app score.
Pack tasks use break-reminder keys not in the built-in
registry (play-sound / countdown / lock-screen), so pack
value is measured again on the same frozen definitions.

Two conditions on the SAME frozen definitions:
  no-pack   : model + existing rules (unknown score)
  with-pack : probe first (eval/probe_unknown_f.py (generic probe) walks
              gsettings + AT-SPI on the machine, emits
              declarative packs), then run with AIOS_PACKS.
Pack value = with-pack minus no-pack.  English prompts,
ja_JP UI, backend scoring, deterministic reset, max 20.
Freeze: SHA-256 in eval/unknown_g_tasks.sha256.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-g")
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
    _task("wellbeing-eyesight-play-sound-on", "wellbeing",
          "Turn on play sound for eye break reminders in the "
          "wellbeing settings.",
          (f"gsettings set {_EYES} play-sound false",),
          ("gnome-control-center", "wellbeing"),
          _gs(_EYES, "play-sound", "true"),
          "休憩", labels=("Play", "サウンド", "目")),
    _task("wellbeing-movement-countdown-off", "wellbeing",
          "Turn off countdown for movement break reminders "
          "in the wellbeing settings.",
          (f"gsettings set {_MOVE} countdown true",),
          ("gnome-control-center", "wellbeing"),
          _gs(_MOVE, "countdown", "false"),
          "休憩", labels=("Countdown", "カウントダウン", "動き")),
    _task("wellbeing-eyesight-lock-screen-on", "wellbeing",
          "Turn on lock screen for eye break reminders in "
          "the wellbeing settings.",
          (f"gsettings set {_EYES} lock-screen false",),
          ("gnome-control-center", "wellbeing"),
          _gs(_EYES, "lock-screen", "true"),
          "休憩", labels=("Lock", "ロック", "目")),
    _task("zenity-entry-unknown-g", "zenity",
          "Type 'unknown-g' in the entry field and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-g.txt",),
          ("sh", "-c",
           f"zenity --entry --text=Name > {TESTDIR}/zenity-g.txt"),
          _file("zenity-g.txt", contains="unknown-g"),
          "Name", labels=("OK", "入力")),
    _task("gcmpicker-copy-color-g", "gcmpicker",
          "Copy the color name to the clipboard in the color "
          "picker.",
          ("printf '' | wl-copy",),
          ("gcm-picker",),
          _clip_contains("#", "色", "Color", "color"),
          "色", labels=("Color", "カラー")),
    _task("gcrviewer-copy-cert-g", "gcrviewer",
          "Copy the certificate name unknown-g-cert to the "
          "clipboard in the certificate viewer.",
          (f"mkdir -p {_Q} && openssl req -x509 -newkey rsa:2048 "
           f"-keyout {_Q}/k.pem -out {_Q}/unknown-g-cert.pem "
           "-days 1 -nodes -subj /CN=unknown-g-cert "
           "2>/dev/null && printf '' | wl-copy",),
          ("gcr-viewer", f"{TESTDIR}/unknown-g-cert.pem"),
          _clip_contains("unknown-g-cert"),
          "unknown-g-cert", labels=("証明書", "Certificate")),
    _task("btop-copy-mem", "btop",
          "Copy the name mem to the clipboard from this "
          "terminal monitor.",
          ("printf '' | wl-copy",),
          ("ptyxis", "-e", "btop"),
          _clip_contains("mem"),
          "mem", labels=("mem", "cpu")),
    _task("users-copy-username-g", "users",
          "Copy the name akua to the clipboard in the users "
          "settings.",
          ("printf '' | wl-copy",),
          ("gnome-control-center", "system", "users"),
          _clip_contains("akua"),
          "akua", labels=("ユーザー", "Users")),
]
GSETTINGS_KEYS = sorted({
    (_EYES, "play-sound"), (_MOVE, "countdown"),
    (_EYES, "lock-screen"),
})
FILES = ["zenity-g.txt"]
