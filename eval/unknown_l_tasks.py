"""Unknown-app set L definitions (frozen 2026-12-17).

Twelfth unknown set, post-K shapes with new literals
(checklist epsilon, file-selection pick-l, screensaver
idle-activation on) plus fresh Zenity surfaces never tuned
in A-K/Tier1-3: password, warning, error, text-info and
file-save dialogs.  Chosen from .desktop + gsettings key
names only; no UI inspection before freeze.  Two conditions,
same definitions: no-pack / with-pack (probe_unknown_f).
Backend scoring, deterministic reset, max 20.
Freeze SHA in .sha256 file.
"""
from __future__ import annotations
import os, shlex
from tier1_tasks import Tier1Task, _file, _gs

TESTDIR = os.path.expanduser("~/aios-unknown-l")
_Q = shlex.quote(TESTDIR)
APP_PATTERNS = {
    "privacy": ("gnome-control-center", "設定", "Settings",
                "プライバシー", "Privacy", "画面ロック",
                "Screen Lock"),
    "zenity": ("zenity", "ファイル", "File", "パスワード",
               "Password", "警告", "Warning", "エラー", "Error"),
}
TITLE_PATTERNS = APP_PATTERNS
APP_PROCESSES = {
    "privacy": "gnome-control-center",
    "zenity": "zenity",
}

def _nonempty(rel):
    return lambda s: bool(
        (s.get("files", {}).get(rel) or "").strip())

def _task(name, app, prompt, reset, launch, check, target,
          labels=()):
    return Tier1Task(name, app, prompt, reset, launch, check,
                     target, max_steps=20, target_labels=labels,
                     app_patterns=APP_PATTERNS[app],
                     title_patterns=TITLE_PATTERNS[app])

_SAV = "org.gnome.desktop.screensaver"

TASKS = [
    _task("zenity-checklist-epsilon", "zenity",
          "Check epsilon in the list and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-check.txt",),
          ("sh", "-c",
           "zenity --list --checklist --column=Pick "
           "--column=Choice FALSE alpha FALSE epsilon FALSE omega "
           f"> {TESTDIR}/zenity-check.txt"),
          _file("zenity-check.txt", contains="epsilon"),
          "epsilon", labels=("OK", "alpha", "omega")),
    _task("zenity-file-pick-l", "zenity",
          "Press OK in the file dialog.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-file.txt "
           f"&& touch {_Q}/pick-l.txt",),
          ("sh", "-c",
           f"zenity --file-selection --filename={TESTDIR}/pick-l.txt "
           f"> {TESTDIR}/zenity-file.txt"),
          _file("zenity-file.txt", contains="pick-l.txt"),
          "OK", labels=("ファイル", "File")),
    _task("privacy-idle-activation-on", "privacy",
          "Turn on idle activation for screensaver in the "
          "privacy settings.",
          (f"gsettings set {_SAV} idle-activation-enabled false",),
          ("gnome-control-center", "privacy"),
          _gs(_SAV, "idle-activation-enabled", "true"),
          "プライバシー", labels=("Privacy", "画面ロック")),
    _task("zenity-password-entry", "zenity",
          "Type 'unknown-l' in the password field and press OK.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-password.txt",),
          ("sh", "-c",
           "zenity --password "
           f"> {TESTDIR}/zenity-password.txt"),
          _file("zenity-password.txt", contains="unknown-l"),
          "unknown-l", labels=("OK", "パスワード", "Password")),
    _task("zenity-warning-ok", "zenity",
          "Press OK in the warning dialog.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-warning.txt; "
           f"echo pending > {_Q}/zenity-warning.txt",),
          ("sh", "-c",
           "zenity --warning --text=unknown-l-warning; "
           f"echo done > {TESTDIR}/zenity-warning.txt"),
          _file("zenity-warning.txt", contains="done"),
          "OK", labels=("警告", "Warning")),
    _task("zenity-error-ok", "zenity",
          "Press OK in the error dialog.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-error.txt; "
           f"echo pending > {_Q}/zenity-error.txt",),
          ("sh", "-c",
           "zenity --error --text=unknown-l-error; "
           f"echo done > {TESTDIR}/zenity-error.txt"),
          _file("zenity-error.txt", contains="done"),
          "OK", labels=("エラー", "Error")),
    _task("zenity-text-info-ok", "zenity",
          "Press OK in the text dialog.",
          (f"mkdir -p {_Q} && printf 'unknown-l text\\n' "
           f"> {_Q}/info.txt && echo pending > {_Q}/zenity-info.txt",),
          ("sh", "-c",
           f"zenity --text-info --filename={TESTDIR}/info.txt; "
           f"echo done > {TESTDIR}/zenity-info.txt"),
          _file("zenity-info.txt", contains="done"),
          "OK", labels=("OK",)),
    _task("zenity-file-save-l", "zenity",
          "Press Save in the file dialog.",
          (f"mkdir -p {_Q} && rm -f {_Q}/zenity-save.txt "
           f"&& touch {_Q}/out-l.txt",),
          ("sh", "-c",
           "zenity --file-selection --save --confirm-overwrite "
           f"--filename={TESTDIR}/out-l.txt "
           f"> {TESTDIR}/zenity-save.txt"),
          _file("zenity-save.txt", contains="out-l.txt"),
          "Save", labels=("保存", "Save", "ファイル", "File")),
]
GSETTINGS_KEYS = sorted({
    (_SAV, "idle-activation-enabled"),
})
FILES = ["zenity-check.txt", "zenity-file.txt",
         "zenity-password.txt", "zenity-warning.txt",
         "zenity-error.txt", "zenity-info.txt",
         "zenity-save.txt"]
