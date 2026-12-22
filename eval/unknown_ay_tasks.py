"""Unknown-app set AY definitions (frozen 2026-12-18).

App-seen / Task-unseen, row-map generalization beyond
System Monitor col rows + negative-map tasks (post-AX:
dialog-row key matching drops generic verbs, label
containment fallback, structured negative_rows in pack,
native app-setting driver for keys with no preferences
row).  Apps seen in prior sets; the 8 task keys are fresh
literals never used in any prior set, chosen from
.desktop names and gsettings schema key names only, all
8 type-b probe-verified on dynabook 2026-12-18.
Row tasks: System Monitor col-24/25, Ptyxis profile
scroll-on-output / bold-is-bright.  Negative tasks:
Boxes first-run, Contacts did-initial-setup, Software
first-run, Web sync-passwords-initial (state/internal
keys, no preferences row expected).
Backend scoring (gsettings), deterministic reset, max 20
steps.  Conditions: no-pack vs explore-pack.
Ptyxis profile schema is relocatable; {uuid} in the
schema string is resolved by the runner wiring to the
default profile uuid.
"""
from __future__ import annotations
import os
from tier1_tasks import Tier1Task, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-ay")
APP_PATTERNS = {
    "sysmon": ("gnome-system-monitor", "システムモニター",
               "System Monitor"),
    "ptyxis": ("ptyxis", "ターミナル", "Terminal"),
    "boxes": ("gnome-boxes", "ボックス", "Boxes"),
    "contacts": ("gnome-contacts", "連絡先", "Contacts"),
    "software": ("gnome-software", "ソフトウェア", "Software"),
    "epiphany": ("epiphany", "ウェブ", "Web", "Epiphany"),
}
TITLE_PATTERNS = {
    "sysmon": ("システムモニター", "System Monitor"),
    "ptyxis": ("Ptyxis", "ターミナル", "Terminal", "ホーム"),
    "boxes": ("ボックス", "Boxes"),
    "contacts": ("連絡先", "Contacts"),
    "software": ("ソフトウェア", "Software"),
    "epiphany": ("ウェブ", "Web", "Epiphany", "about",
                 "Blank page"),
}
APP_PROCESSES = {
    "sysmon": "gnome-system-monitor",
    "ptyxis": "ptyxis",
    "boxes": "gnome-boxes",
    "contacts": "gnome-contacts",
    "software": "gnome-software",
    "epiphany": "epiphany",
}

def _task(name, app, prompt, reset, launch, check, target,
          labels=(), toggle=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     toggle_labels=toggle,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_PROC = "org.gnome.gnome-system-monitor.proctree"
_PROF = "org.gnome.Ptyxis.Profile:/org/gnome/Ptyxis/Profiles/{uuid}/"
_PROF_RESET = ("U=$(gsettings get org.gnome.Ptyxis "
               "default-profile-uuid | tr -d \"'\"); "
               "gsettings set org.gnome.Ptyxis.Profile:"
               "/org/gnome/Ptyxis/Profiles/$U/ ")
_BOXES = "org.gnome.boxes"
_CONTACTS = "org.gnome.Contacts"
_SOFTWARE = "org.gnome.software"
_SYNC = "org.gnome.Epiphany.sync"

TASKS = [
    _task("sysmon-col-24-visible-off", "sysmon",
          "Turn off col 24 visible in the System Monitor "
          "preferences.",
          (f"gsettings set {_PROC} col-24-visible true",),
          ("gnome-system-monitor",),
          _gs(_PROC, "col-24-visible", "false"),
          "System Monitor", labels=("システムモニター",),
          toggle=("col", "列", "visible", "表示")),
    _task("sysmon-col-25-visible-off", "sysmon",
          "Turn off col 25 visible in the System Monitor "
          "preferences.",
          (f"gsettings set {_PROC} col-25-visible true",),
          ("gnome-system-monitor",),
          _gs(_PROC, "col-25-visible", "false"),
          "System Monitor", labels=("システムモニター",),
          toggle=("col", "列", "visible", "表示")),
    _task("ptyxis-scroll-on-output-on", "ptyxis",
          "Turn on scroll on output in the Terminal "
          "preferences.",
          (_PROF_RESET + "scroll-on-output false",),
          ("ptyxis",),
          _gs(_PROF, "scroll-on-output", "true"),
          "Terminal", labels=("ターミナル", "Ptyxis"),
          toggle=("scroll", "output", "スクロール")),
    _task("ptyxis-bold-is-bright-off", "ptyxis",
          "Turn off bold is bright in the Terminal "
          "preferences.",
          (_PROF_RESET + "bold-is-bright true",),
          ("ptyxis",),
          _gs(_PROF, "bold-is-bright", "false"),
          "Terminal", labels=("ターミナル", "Ptyxis"),
          toggle=("bold", "bright", "太字")),
    _task("boxes-first-run-off", "boxes",
          "Turn off first run in the Boxes preferences.",
          (f"gsettings set {_BOXES} first-run true",),
          ("gnome-boxes",),
          _gs(_BOXES, "first-run", "false"),
          "Boxes", labels=("ボックス", "Boxes"),
          toggle=("first", "run")),
    _task("contacts-did-initial-setup-on", "contacts",
          "Turn on did initial setup in the Contacts "
          "preferences.",
          (f"gsettings set {_CONTACTS} did-initial-setup false",),
          ("gnome-contacts",),
          _gs(_CONTACTS, "did-initial-setup", "true"),
          "Contacts", labels=("連絡先", "Contacts"),
          toggle=("initial", "setup")),
    _task("software-first-run-off", "software",
          "Turn off first run in the Software preferences.",
          (f"gsettings set {_SOFTWARE} first-run true",),
          ("gnome-software",),
          _gs(_SOFTWARE, "first-run", "false"),
          "Software", labels=("ソフトウェア", "Software"),
          toggle=("first", "run")),
    _task("epiphany-sync-passwords-initial-off", "epiphany",
          "Turn off sync passwords initial in the Web "
          "preferences.",
          (f"gsettings set {_SYNC} sync-passwords-initial true",),
          ("epiphany", "about:blank"),
          _gs(_SYNC, "sync-passwords-initial", "false"),
          "Web", labels=("ウェブ", "Web"),
          toggle=("sync", "passwords", "initial")),
]
GSETTINGS_KEYS = sorted({
    (_PROC, "col-24-visible"),
    (_PROC, "col-25-visible"),
    (_PROF, "scroll-on-output"),
    (_PROF, "bold-is-bright"),
    (_BOXES, "first-run"),
    (_CONTACTS, "did-initial-setup"),
    (_SOFTWARE, "first-run"),
    (_SYNC, "sync-passwords-initial"),
})
FILES = []
