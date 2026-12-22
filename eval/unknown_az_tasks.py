"""Unknown-app set AZ definitions (frozen 2026-12-18).

App-seen / Task-unseen, Ptyxis arrival seed + profile page
exploration (post-AY: profile rows failed both conditions
because the pack had no gtk-action seed and arrival hunted
a 設定 item; probe 2026-12-18 verified Ptyxis
app.preferences exists parameterless and opens the 設定
dialog, menu entry is プロファイルを編集, pages
外観/振る舞い/ショートカット/プロファイル).
5 fresh Ptyxis Profile bool keys (all remaining profile
bool keys) + 1 fresh System Monitor proctree col key +
2 fresh Web bool keys as row-map control (proctree cols
end at 26, type-b probe).  Chosen from .desktop names and gsettings
schema key names only, type-b probe-verified on dynabook.
Backend scoring (gsettings), deterministic reset, max 20
steps.  Conditions: no-pack vs explore-pack.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-az")
APP_PATTERNS = {
    "ptyxis": ("ptyxis", "ターミナル", "Terminal"),
    "sysmon": ("gnome-system-monitor", "システムモニター",
               "System Monitor"),
    "epiphany": ("epiphany", "ウェブ", "Web", "Epiphany"),
}
TITLE_PATTERNS = {
    "ptyxis": ("Ptyxis", "ターミナル", "Terminal", "ホーム",
               "akua@fedora"),
    "sysmon": ("システムモニター", "System Monitor"),
    "epiphany": ("ウェブ", "Web", "Epiphany", "about",
                 "Blank page"),
}
APP_PROCESSES = {"ptyxis": "ptyxis",
                 "sysmon": "gnome-system-monitor",
                 "epiphany": "epiphany"}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_PROC = "org.gnome.gnome-system-monitor.proctree"
_WEB = "org.gnome.Epiphany.web:/org/gnome/epiphany/web/"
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

def _col(n):
    return _task(f"sysmon-col-{n}-visible-off", "sysmon",
        f"Turn off col {n} visible in the System Monitor "
        "preferences.",
        (f"gsettings set {_PROC} col-{n}-visible true",),
        ("gnome-system-monitor",),
        _gs(_PROC, f"col-{n}-visible", "false"),
        "System Monitor", labels=("システムモニター",),
        toggle=("col", "列", "visible", "表示"))

TASKS = [
    _prof("ptyxis-login-shell-on", "login-shell", "true",
          ("login", "shell", "ログイン")),
    _prof("ptyxis-limit-scrollback-on", "limit-scrollback",
          "true", ("limit", "scrollback")),
    _prof("ptyxis-scroll-on-keystroke-on",
          "scroll-on-keystroke", "true",
          ("scroll", "keystroke")),
    _prof("ptyxis-use-custom-command-on",
          "use-custom-command", "true",
          ("custom", "command")),
    _prof("ptyxis-use-proxy-on", "use-proxy", "true",
          ("proxy", "プロキシ")),
    _col(26),
    _task("epiphany-enable-popups-on", "epiphany",
          "Turn on enable popups in the Web preferences.",
          (f"gsettings set {_WEB} enable-popups false",),
          ("epiphany", "about:blank"),
          _gs(_WEB, "enable-popups", "true"), "Web",
          labels=("ウェブ", "Web"),
          toggle=("popups", "ポップアップ")),
    _task("epiphany-enable-cookie-banner-on", "epiphany",
          "Turn on enable cookie banner in the Web "
          "preferences.",
          (f"gsettings set {_WEB} enable-cookie-banner false",),
          ("epiphany", "about:blank"),
          _gs(_WEB, "enable-cookie-banner", "true"), "Web",
          labels=("ウェブ", "Web"),
          toggle=("cookie", "banner")),
]
GSETTINGS_KEYS = sorted({
    (_PROF, "login-shell"), (_PROF, "limit-scrollback"),
    (_PROF, "scroll-on-keystroke"),
    (_PROF, "use-custom-command"), (_PROF, "use-proxy"),
    (_PROC, "col-26-visible"),
    (_WEB, "enable-popups"), (_WEB, "enable-cookie-banner"),
})
FILES = []
