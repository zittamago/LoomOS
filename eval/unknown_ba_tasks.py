"""Unknown-app set BA definitions (frozen 2026-12-18).

App-seen / Task-unseen shape-coverage measurement, NOT a
fresh-key set: post-AZ fix retains 設定/Preferences-titled
target-app windows in atspi convert (AZ seed fired 5/5 but
the frame-role Ptyxis dialog was dropped by the title
filter, so profile-page explore was never measured with
the dialog observed).  BA flips polarity on all 7 Ptyxis
Profile bool keys (AZ/AY used the opposite polarity; the
profile bool key space is exhausted) + 1 fresh System
Monitor negative key (maximized, window-state, no GUI
row).  Chosen from .desktop names and gsettings schema
key names only, type-b probe-verified on dynabook.
Backend scoring (gsettings), deterministic reset, max 20
steps.  Conditions: no-pack vs explore-pack.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-ba")
APP_PATTERNS = {
    "ptyxis": ("ptyxis", "ターミナル", "Terminal"),
    "sysmon": ("gnome-system-monitor", "システムモニター",
               "System Monitor"),
}
TITLE_PATTERNS = {
    "ptyxis": ("Ptyxis", "ターミナル", "Terminal", "ホーム",
               "akua@fedora"),
    "sysmon": ("システムモニター", "System Monitor"),
}
APP_PROCESSES = {"ptyxis": "ptyxis",
                 "sysmon": "gnome-system-monitor"}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_SYSMON = "org.gnome.gnome-system-monitor"
_PROF = "org.gnome.Ptyxis.Profile:/org/gnome/Ptyxis/Profiles/{uuid}/"
_PROF_RESET = ("U=$(gsettings get org.gnome.Ptyxis "
               "default-profile-uuid | tr -d \"'\"); "
               "gsettings set org.gnome.Ptyxis.Profile:"
               "/org/gnome/Ptyxis/Profiles/$U/ ")

def _prof(name, key, want, toggle):
    return _task(name, "ptyxis",
        f"Turn {'on' if want=='true' else 'off'} "
        f"{key.replace('-', ' ')} in the Terminal preferences.",
        (_PROF_RESET + f"{key} "
         f"{'false' if want=='true' else 'true'}",),
        ("ptyxis",), _gs(_PROF, key, want), "Terminal",
        labels=("ターミナル", "Ptyxis"), toggle=toggle)

TASKS = [
    _prof("ptyxis-bold-is-bright-on", "bold-is-bright",
          "true", ("bold", "bright", "太字")),
    _prof("ptyxis-scroll-on-output-off", "scroll-on-output",
          "false", ("scroll", "output")),
    _prof("ptyxis-login-shell-off", "login-shell", "false",
          ("login", "shell", "ログイン")),
    _prof("ptyxis-limit-scrollback-off", "limit-scrollback",
          "false", ("limit", "scrollback")),
    _prof("ptyxis-scroll-on-keystroke-off",
          "scroll-on-keystroke", "false",
          ("scroll", "keystroke")),
    _prof("ptyxis-use-custom-command-off",
          "use-custom-command", "false",
          ("custom", "command")),
    _prof("ptyxis-use-proxy-off", "use-proxy", "false",
          ("proxy", "プロキシ")),
    _task("sysmon-maximized-on", "sysmon",
          "Turn on maximized in the System Monitor "
          "preferences.",
          (f"gsettings set {_SYSMON} maximized false",),
          ("gnome-system-monitor",),
          _gs(_SYSMON, "maximized", "true"),
          "System Monitor", labels=("システムモニター",),
          toggle=("maximized", "最大化")),
]
GSETTINGS_KEYS = sorted({
    (_PROF, "bold-is-bright"), (_PROF, "scroll-on-output"),
    (_PROF, "login-shell"), (_PROF, "limit-scrollback"),
    (_PROF, "scroll-on-keystroke"),
    (_PROF, "use-custom-command"), (_PROF, "use-proxy"),
    (_SYSMON, "maximized"),
})
FILES = []
